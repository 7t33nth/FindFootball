"""Общие шаги всех действий с игрой: блокировка, смена статуса, пересчёт состава.

Всё здесь работает внутри чужой транзакции. Строка игры блокируется первой, поэтому два
действия с одной игрой всегда выполняются по очереди.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Chat, Game, GameEvent, GamePost, InviteStatus, Signup, SignupStatus
from app.domain.status import (
    ACTIVE_STATUSES,
    Actor,
    GameStatus,
    ensure_transition,
    next_auto_status,
)
from app.services.errors import Reason, Refusal
from app.services.notices import Kind, notify, notify_chats
from app.services.planning import plan_reminders


class Roster:
    """Состав и лист ожидания игры."""

    def __init__(self, signups: list[Signup]) -> None:
        self._signups = signups

    @property
    def all(self) -> list[Signup]:
        """Все записи, включая отказы."""
        return list(self._signups)

    @property
    def going(self) -> list[Signup]:
        return [signup for signup in self._signups if signup.status is SignupStatus.GOING]

    @property
    def waiting(self) -> list[Signup]:
        queue = [signup for signup in self._signups if signup.status is SignupStatus.WAITING]
        return sorted(queue, key=lambda signup: signup.queue_position or 0)

    @property
    def people(self) -> int:
        return sum(1 + signup.guests for signup in self.going)

    def has_seats(self, game: Game, seats: int = 1) -> bool:
        return game.max_players is None or self.people + seats <= game.max_players

    def of(self, user_id: int) -> Signup | None:
        return next((signup for signup in self._signups if signup.user_id == user_id), None)

    def add(self, signup: Signup) -> None:
        self._signups.append(signup)


async def lock_game(session: AsyncSession, game_id: int) -> Game:
    """Пускает к игре по одному. `key_share` не мешает другим таблицам ссылаться на неё."""
    game = await session.scalar(
        select(Game)
        .where(Game.id == game_id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    if game is None:
        raise Refusal(Reason.GAME_NOT_FOUND)
    return game


async def load_roster(session: AsyncSession, game: Game) -> Roster:
    signups = await session.scalars(
        select(Signup).where(Signup.game_id == game.id).order_by(Signup.joined_at, Signup.id)
    )
    return Roster(list(signups.all()))


async def ensure_access(
    session: AsyncSession, game: Game, user_id: int, telegram_chat_id: int
) -> Chat | None:
    """Проверяет, что человек видит игру: нажал под её карточкой, записан или собирает её.

    Номер игры в кнопке легко подделать, поэтому одного номера недостаточно.
    Возвращает чат с карточкой, из которого пришло нажатие.
    """
    chat = await session.scalar(
        select(Chat)
        .join(GamePost, GamePost.chat_id == Chat.id)
        .where(
            GamePost.game_id == game.id,
            GamePost.invite_status == InviteStatus.APPROVED,
            Chat.telegram_chat_id == telegram_chat_id,
        )
    )
    if chat is None and game.author_id != user_id:
        signup = await session.scalar(
            select(Signup.id).where(Signup.game_id == game.id, Signup.user_id == user_id)
        )
        if signup is None:
            raise Refusal(Reason.NO_ACCESS)
    return chat


def ensure_active(game: Game) -> None:
    if game.status is GameStatus.CANCELLED:
        raise Refusal(Reason.GAME_CANCELLED)
    if game.status not in ACTIVE_STATUSES:
        raise Refusal(Reason.GAME_FINISHED)


def ensure_author(game: Game, user_id: int) -> None:
    if game.author_id != user_id:
        raise Refusal(Reason.NOT_AUTHOR)


def log_event(
    session: AsyncSession,
    game: Game,
    kind: str,
    now: datetime,
    actor_id: int | None = None,
    **payload: Any,
) -> None:
    session.add(
        GameEvent(game_id=game.id, kind=kind, actor_id=actor_id, payload=payload, created_at=now)
    )


def move(
    session: AsyncSession,
    game: Game,
    status: GameStatus,
    actor: Actor,
    now: datetime,
    actor_id: int | None = None,
) -> None:
    ensure_transition(game.status, status, actor)
    log_event(session, game, "status", now, actor_id, old=game.status, new=status)
    game.status = status


async def touch_cards(session: AsyncSession, game: Game) -> None:
    """Помечает все карточки игры устаревшими."""
    await session.execute(
        update(GamePost)
        .where(GamePost.game_id == game.id, GamePost.invite_status == InviteStatus.APPROVED)
        .values(needs_update=True, revision=GamePost.revision + 1)
    )


async def take_seat(session: AsyncSession, game: Game, signup: Signup, now: datetime) -> None:
    """Место в составе и напоминания к нему."""
    signup.status = SignupStatus.GOING
    signup.queue_position = None
    signup.joined_at = now
    signup.declined_at = None
    # В «Сборе» запись ни к чему не обязывает: согласие спросят, когда наберётся минимум
    signup.confirmed_version = 0 if game.status is GameStatus.GATHERING else game.version
    await plan_reminders(session, game, [signup.user_id], now)


def free_seat(signup: Signup, now: datetime, *, blameless: bool = False) -> None:
    """Освобождает место. `blameless`: уход, который никогда не портит явку."""
    signup.status = SignupStatus.DECLINED
    signup.queue_position = None
    signup.guests = 0
    signup.declined_at = now
    if blameless:
        signup.joined_at = None


def release_booking(game: Game) -> None:
    """Бронь не состоялась: «Бронирую я» снова может нажать любой из состава."""
    game.booker_id = None
    game.booking_expires_at = None


async def start_field_search(
    session: AsyncSession,
    game: Game,
    roster: Roster,
    actor: Actor,
    now: datetime,
    actor_id: int | None = None,
) -> None:
    """Людей достаточно: ищем поле и один раз спрашиваем каждого, точно ли он идёт."""
    move(session, game, GameStatus.FIELD_SEARCH, actor, now, actor_id)
    game.confirm_version = game.confirm_version or game.version
    for signup in roster.going:
        if signup.user_id == actor_id:
            signup.confirmed_version = game.version
        if signup.confirmed_version < game.confirm_version:
            assert signup.joined_at is not None
            await notify(
                session,
                game,
                Kind.CONFIRM_SQUAD,
                now,
                user_id=signup.user_id,
                event=signup.joined_at.timestamp(),
                once_per_game=True,
            )


async def settle(session: AsyncSession, game: Game, roster: Roster, now: datetime) -> None:
    """Приводит игру в порядок после любого изменения состава или условий.

    Поднимает людей из листа ожидания, переводит статус и помечает карточки.
    """
    for signup in roster.waiting:
        if not roster.has_seats(game):
            break
        await take_seat(session, game, signup, now)
        log_event(session, game, "promoted", now, signup.user_id)
        await notify(
            session, game, Kind.PROMOTED, now, user_id=signup.user_id, event=now.timestamp()
        )
    while (status := next_auto_status(game.status, roster.people, game.min_players)) is not None:
        if status is GameStatus.FIELD_SEARCH:
            await start_field_search(session, game, roster, Actor.BOT, now)
            continue
        move(session, game, status, Actor.BOT, now)
        if status is GameStatus.CONFIRMED and not _has_started(game, now):
            await notify_chats(session, game, Kind.GATHERED, now)
    if game.booking_expires_at is not None and not _is_booker_in(game, roster):
        release_booking(game)
    await session.flush()
    await touch_cards(session, game)


def _is_booker_in(game: Game, roster: Roster) -> bool:
    """Бронировать может только человек из состава и только пока поле ищут."""
    is_going = any(signup.user_id == game.booker_id for signup in roster.going)
    return game.status is GameStatus.FIELD_SEARCH and is_going


def _has_started(game: Game, now: datetime) -> bool:
    return game.starts_at is not None and game.starts_at <= now
