"""Запись на игру: «Иду», гости, «Не смогу», лист ожидания, подтверждение."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Game, Signup, SignupStatus
from app.db.session import Sessions
from app.domain.clock import Clock
from app.services.errors import Reason, Refusal
from app.services.lifecycle import (
    Roster,
    ensure_access,
    ensure_active,
    free_seat,
    load_roster,
    lock_game,
    log_event,
    settle,
    take_seat,
    touch_cards,
)
from app.services.notices import SEAT_KINDS, Kind, withdraw


@dataclass(frozen=True, slots=True, kw_only=True)
class Press:
    """Нажатие кнопки под карточкой или уведомлением."""

    game_id: int
    version: int
    user_id: int
    telegram_chat_id: int


class Outcome(StrEnum):
    JOINED = "joined"
    ALREADY_IN = "already_in"
    QUEUED = "queued"
    ALREADY_QUEUED = "already_queued"
    GUEST_ADDED = "guest_added"
    GUEST_REMOVED = "guest_removed"
    DECLINED = "declined"
    ALREADY_DECLINED = "already_declined"
    CONFIRMED = "confirmed"


@dataclass(frozen=True, slots=True, kw_only=True)
class Reply:
    """Что ответить на нажатие."""

    outcome: Outcome
    people: int = 0
    max_players: int | None = None
    guests: int = 0
    position: int = 0


@dataclass(slots=True)
class _Opened:
    session: AsyncSession
    game: Game
    roster: Roster
    own: Signup | None
    source_chat_id: int | None
    now: datetime

    def reply(self, outcome: Outcome) -> Reply:
        return Reply(
            outcome=outcome,
            people=self.roster.people,
            max_players=self.game.max_players,
            guests=0 if self.own is None else self.own.guests,
            position=0 if self.own is None else self._position(self.own),
        )

    def _position(self, own: Signup) -> int:
        waiting = self.roster.waiting
        return waiting.index(own) + 1 if own in waiting else 0


class SignupService:
    def __init__(self, sessions: Sessions, clock: Clock) -> None:
        self._sessions = sessions
        self._clock = clock

    async def join(self, press: Press) -> Reply:
        async with self._open(press) as opened:
            _ensure_same_version(opened.game, press)
            own = opened.own
            if own is not None and own.status is SignupStatus.GOING:
                return opened.reply(Outcome.ALREADY_IN)
            if own is not None and own.status is SignupStatus.WAITING:
                return opened.reply(Outcome.ALREADY_QUEUED)
            if not opened.roster.has_seats(opened.game):
                raise Refusal(Reason.FULL)
            await _seat(opened, press.user_id)
            return opened.reply(Outcome.JOINED)

    async def join_queue(self, press: Press) -> Reply:
        """«В лист ожидания». Если место успело освободиться, человек сразу в составе."""
        async with self._open(press) as opened:
            _ensure_same_version(opened.game, press)
            return await _enter(opened, press.user_id)

    async def add_guest(self, press: Press) -> Reply:
        """«+1»: ещё один гость. Кто не записан, записывается вместе с гостем."""
        async with self._open(press) as opened:
            _ensure_same_version(opened.game, press)
            own = opened.own
            if own is not None and own.status is SignupStatus.WAITING:
                raise Refusal(Reason.QUEUE_WITHOUT_GUESTS)
            if own is not None and own.declined_at is not None:
                # Отказ снимает только «Иду», иначе непонятно, идёт человек или нет
                raise Refusal(Reason.NOT_IN_SQUAD)
            is_going = own is not None and own.status is SignupStatus.GOING
            if not opened.roster.has_seats(opened.game, seats=1 if is_going else 2):
                raise Refusal(Reason.FULL)
            if own is None or not is_going:
                own = await _seat(opened, press.user_id, guests=1)
            else:
                own.guests += 1
                await settle(opened.session, opened.game, opened.roster, opened.now)
            return opened.reply(Outcome.GUEST_ADDED)

    async def remove_guest(self, press: Press) -> Reply:
        async with self._open(press) as opened:
            _ensure_same_version(opened.game, press)
            own = opened.own
            if own is None or own.status is not SignupStatus.GOING or own.guests == 0:
                raise Refusal(Reason.NO_GUESTS)
            own.guests -= 1
            await settle(opened.session, opened.game, opened.roster, opened.now)
            return opened.reply(Outcome.GUEST_REMOVED)

    async def decline(self, press: Press) -> Reply:
        """«Не смогу». Работает и со старой карточки: отказ ничего не занимает."""
        async with self._open(press) as opened:
            if opened.own is not None and opened.own.status is SignupStatus.DECLINED:
                return opened.reply(Outcome.ALREADY_DECLINED)
            own = _own_signup(opened, press.user_id)
            await _leave(opened, own)
            log_event(opened.session, opened.game, "declined", opened.now, press.user_id)
            return opened.reply(Outcome.DECLINED)

    async def confirm(self, press: Press) -> Reply:
        """«Буду»: согласие с переносом, ответ на «Точно идёшь?» или на напоминание.

        Кто перед этим отказался или промолчал, возвращается: кнопки под вопросом остаются.
        """
        async with self._open(press) as opened:
            game, own = opened.game, opened.own
            if own is None:
                raise Refusal(Reason.NOT_IN_SQUAD)
            if own.status is not SignupStatus.GOING:
                _ensure_same_version(game, press)
                return await _enter(opened, press.user_id, confirmed=True)
            if press.version < (game.confirm_version or 0):
                raise Refusal(Reason.GAME_CHANGED)
            if own.confirmed_version < game.version:
                own.confirmed_version = game.version
                await withdraw(
                    opened.session, game.id, kinds=[Kind.CONFIRM_LAST_CALL], user_id=own.user_id
                )
                await opened.session.flush()
                await touch_cards(opened.session, game)
            return opened.reply(Outcome.CONFIRMED)

    @asynccontextmanager
    async def _open(self, press: Press) -> AsyncIterator[_Opened]:
        """Блокирует игру и проверяет, что человек вправе на неё нажимать."""
        async with self._sessions.begin() as session:
            game = await lock_game(session, press.game_id)
            roster = await load_roster(session, game)
            own = roster.of(press.user_id)
            chat = await ensure_access(session, game, press.user_id, press.telegram_chat_id)
            ensure_active(game)
            source = chat.id if chat is not None and chat.is_group else None
            yield _Opened(session, game, roster, own, source, self._clock.now())


def _ensure_same_version(game: Game, press: Press) -> None:
    if press.version != game.version:
        raise Refusal(Reason.GAME_CHANGED)


def _own_signup(opened: _Opened, user_id: int) -> Signup:
    """Строка записи этого человека. Одна на игру, новая создаётся только в первый раз."""
    if opened.own is None:
        opened.own = Signup(
            game_id=opened.game.id,
            user_id=user_id,
            status=SignupStatus.DECLINED,
            guests=0,
            confirmed_version=0,
            source_chat_id=opened.source_chat_id,
        )
        opened.session.add(opened.own)
        opened.roster.add(opened.own)
    elif opened.own.status is SignupStatus.DECLINED:
        # Своим считается чат, из которого человек записался в последний раз
        opened.own.source_chat_id = opened.source_chat_id
    return opened.own


async def _enter(opened: _Opened, user_id: int, *, confirmed: bool = False) -> Reply:
    """В состав, а если мест нет, то в лист ожидания."""
    own = opened.own
    if own is not None and own.status is SignupStatus.GOING:
        return opened.reply(Outcome.ALREADY_IN)
    if own is not None and own.status is SignupStatus.WAITING:
        return opened.reply(Outcome.ALREADY_QUEUED)
    if opened.roster.has_seats(opened.game):
        await _seat(opened, user_id, confirmed=confirmed)
        return opened.reply(Outcome.JOINED)
    own = _own_signup(opened, user_id)
    waiting = opened.roster.waiting
    own.status = SignupStatus.WAITING
    own.queue_position = (waiting[-1].queue_position or 0) + 1 if waiting else 1
    own.joined_at = None
    own.declined_at = None
    log_event(opened.session, opened.game, "queued", opened.now, user_id)
    await opened.session.flush()
    await touch_cards(opened.session, opened.game)
    return opened.reply(Outcome.QUEUED)


async def _seat(
    opened: _Opened, user_id: int, guests: int = 0, *, confirmed: bool = False
) -> Signup:
    own = _own_signup(opened, user_id)
    await take_seat(opened.session, opened.game, own, opened.now)
    own.guests = guests
    if confirmed:
        # Человек только что ответил «Буду»: второй раз спрашивать не нужно
        own.confirmed_version = opened.game.version
    log_event(opened.session, opened.game, "joined", opened.now, user_id)
    await opened.session.flush()
    await settle(opened.session, opened.game, opened.roster, opened.now)
    return own


async def _leave(opened: _Opened, own: Signup) -> None:
    free_seat(own, opened.now)
    await withdraw(opened.session, opened.game.id, kinds=SEAT_KINDS, user_id=own.user_id)
    await opened.session.flush()
    await settle(opened.session, opened.game, opened.roster, opened.now)
