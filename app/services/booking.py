"""«Сбор» без поля: поиск поля, бронь и отказ от неё."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import config
from app.db.models import Game, Notification, Signup, SignupStatus
from app.db.session import Sessions
from app.domain import schedule
from app.domain.clock import Clock
from app.domain.money import share
from app.domain.status import Actor, GameStatus
from app.services.errors import Reason, Refusal
from app.services.lifecycle import (
    Roster,
    ensure_access,
    ensure_active,
    ensure_author,
    free_seat,
    load_roster,
    lock_game,
    log_event,
    move,
    release_booking,
    settle,
    start_field_search,
    touch_cards,
)
from app.services.notices import SEAT_KINDS, Kind, notify_chats, notify_people, withdraw
from app.services.planning import plan_all
from app.services.signups import Press
from app.services.views import GameView, build_view


@dataclass(frozen=True, slots=True, kw_only=True)
class BookedField:
    place: str
    starts_at: datetime
    ends_at: datetime | None
    field_price: int
    map_point: str | None = None


@dataclass(slots=True)
class _Opened:
    session: AsyncSession
    game: Game
    roster: Roster
    now: datetime

    def going(self, user_id: int) -> Signup | None:
        signup = self.roster.of(user_id)
        return signup if signup is not None and signup.status is SignupStatus.GOING else None


class BookingService:
    def __init__(self, sessions: Sessions, clock: Clock) -> None:
        self._sessions = sessions
        self._clock = clock

    async def start_search(self, game_id: int, user_id: int) -> None:
        """«Пора искать поле»: автор решает сам, если минимум не важен."""
        async with self._open(game_id) as opened:
            game = opened.game
            ensure_author(game, user_id)
            if game.status is not GameStatus.GATHERING:
                raise Refusal(Reason.NOT_GATHERING)
            if game.min_players is not None:
                raise Refusal(Reason.MINIMUM_DECIDES)
            if not opened.roster.people:
                raise Refusal(Reason.NOBODY_SIGNED_UP)
            await start_field_search(
                opened.session, game, opened.roster, Actor.AUTHOR, opened.now, user_id
            )
            await settle(opened.session, game, opened.roster, opened.now)

    async def reserve(self, press: Press) -> GameView:
        """«Бронирую я»: поле ищет один человек, остальные ждут его полчаса."""
        async with self._open(press.game_id) as opened:
            session, game, now = opened.session, opened.game, opened.now
            await ensure_access(session, game, press.user_id, press.telegram_chat_id)
            if game.status is not GameStatus.FIELD_SEARCH:
                raise Refusal(Reason.NOT_SEARCHING)
            if opened.going(press.user_id) is None:
                raise Refusal(Reason.NOT_IN_SQUAD)
            if not _is_reserved(game, now):
                game.booker_id = press.user_id
                game.booking_expires_at = now + config.BOOKING_HOLD
                log_event(session, game, "booking_started", now, press.user_id)
                await session.flush()
                await touch_cards(session, game)
            elif game.booker_id != press.user_id:
                raise Refusal(Reason.BOOKING_TAKEN)
            return await build_view(session, game)

    async def reserved(self, code: str, user_id: int) -> GameView:
        """Игра, поле для которой сейчас бронирует этот человек."""
        async with self._sessions() as session:
            game = await session.scalar(select(Game).where(Game.public_code == code))
            if game is None:
                raise Refusal(Reason.GAME_NOT_FOUND)
            ensure_active(game)
            if game.booker_id != user_id or not _is_reserved(game, self._clock.now()):
                raise Refusal(Reason.BOOKING_EXPIRED)
            return await build_view(session, game)

    async def complete(self, game_id: int, user_id: int, booked: BookedField) -> GameView:
        """Поле найдено: игра собралась, недовольные ценой или временем могут уйти.

        Полчаса могли выйти, пока человек вводил поле. Если его место никто не занял,
        введённое принимается.
        """
        async with self._open(game_id) as opened:
            session, game, now = opened.session, opened.game, opened.now
            if game.status is GameStatus.GATHERING:
                raise Refusal(Reason.NOT_ENOUGH_PEOPLE)
            if game.status is not GameStatus.FIELD_SEARCH:
                raise Refusal(Reason.NOT_SEARCHING)
            if game.booker_id != user_id and _is_reserved(game, now):
                raise Refusal(Reason.BOOKING_TAKEN)
            if opened.going(user_id) is None:
                raise Refusal(Reason.NOT_IN_SQUAD)
            if booked.starts_at <= now:
                raise Refusal(Reason.START_IN_PAST)
            game.has_field = True
            game.place = booked.place
            game.map_point = booked.map_point
            game.starts_at = booked.starts_at
            game.ends_at = booked.ends_at
            game.field_price = booked.field_price
            game.booker_id = user_id
            game.booking_expires_at = None
            game.deadline_at = None
            game.deadline_asked_at = None
            game.previous = None
            game.version += 1
            move(session, game, GameStatus.CONFIRMED, Actor.BOOKER, now, user_id)
            await withdraw(session, game.id, kinds=[Kind.CONFIRM_SQUAD, Kind.DEADLINE])
            await notify_chats(session, game, Kind.FIELD_FOUND, now)
            await _ask_objections(opened, user_id)
            going = [signup.user_id for signup in opened.roster.going]
            await plan_all(session, game, going, now)
            await settle(session, game, opened.roster, now)
            return await build_view(session, game)

    async def give_up(self, game_id: int, user_id: int) -> None:
        """Отказ от брони: и до того, как поле введено, и после."""
        async with self._open(game_id) as opened:
            session, game, now = opened.session, opened.game, opened.now
            if game.booker_id != user_id:
                raise Refusal(Reason.NOT_BOOKER)
            if game.status is GameStatus.FIELD_SEARCH:
                release_booking(game)
                await session.flush()
                await touch_cards(session, game)
                return
            assert game.starts_at is not None and game.window_start is not None
            if game.starts_at <= now:
                raise Refusal(Reason.GAME_STARTED)
            await _lose_field(opened, user_id)

    async def object(self, press: Press) -> None:
        """«Не подходит»: цена или время брони не те. Уход никогда не портит явку."""
        async with self._open(press.game_id) as opened:
            session, game = opened.session, opened.game
            signup = opened.going(press.user_id)
            if signup is None:
                raise Refusal(Reason.NOT_IN_SQUAD)
            asked = await session.scalar(
                select(Notification.id).where(
                    Notification.game_id == game.id,
                    Notification.user_id == press.user_id,
                    Notification.kind == Kind.BOOKING_OBJECTION,
                    Notification.game_version == press.version,
                )
            )
            if asked is None or press.version != game.version:
                raise Refusal(Reason.GAME_CHANGED)
            free_seat(signup, opened.now, blameless=True)
            log_event(session, game, "objected", opened.now, press.user_id)
            await withdraw(session, game.id, kinds=SEAT_KINDS, user_id=press.user_id)
            await session.flush()
            await settle(session, game, opened.roster, opened.now)

    @asynccontextmanager
    async def _open(self, game_id: int) -> AsyncIterator[_Opened]:
        async with self._sessions.begin() as session:
            game = await lock_game(session, game_id)
            ensure_active(game)
            yield _Opened(session, game, await load_roster(session, game), self._clock.now())


def _is_reserved(game: Game, now: datetime) -> bool:
    return game.booking_expires_at is not None and now < game.booking_expires_at


async def _ask_objections(opened: _Opened, booker_id: int) -> None:
    """Поле вышло дороже, чем ждали, или время не из промежутка: спрашиваем каждого."""
    game = opened.game
    assert game.starts_at is not None
    assert game.window_start is not None and game.window_end is not None
    price = share(game.field_price, opened.roster.people)
    is_dearer = price is not None and game.approx_price is not None and price > game.approx_price
    is_other_time = not game.window_start <= game.starts_at < game.window_end
    if not (is_dearer or is_other_time):
        return
    others = [s.user_id for s in opened.roster.going if s.user_id != booker_id]
    await notify_people(
        opened.session,
        game,
        Kind.BOOKING_OBJECTION,
        opened.now,
        others,
        payload={"dearer": is_dearer, "other_time": is_other_time},
    )


async def _lose_field(opened: _Opened, user_id: int) -> None:
    session, game, now = opened.session, opened.game, opened.now
    assert game.window_start is not None
    game.has_field = False
    game.place = game.map_point = game.starts_at = game.ends_at = game.field_price = None
    game.booker_id = None
    game.previous = None
    game.confirm_deadline = None
    game.deadline_at = schedule.gathering_deadline(game.window_start, now)
    game.version += 1
    # Людей меньше минимума: сначала нужно собрать состав, и только потом искать другое поле
    is_short = game.status is GameStatus.RECRUITING
    status = GameStatus.GATHERING if is_short else GameStatus.FIELD_SEARCH
    move(session, game, status, Actor.BOOKER, now, user_id)
    await withdraw(session, game.id, kinds=[*SEAT_KINDS, Kind.FIELD_FOUND, Kind.BOOKING_OBJECTION])
    await notify_chats(session, game, Kind.FIELD_LOST, now)
    await plan_all(session, game, [], now)
    await settle(session, game, opened.roster, now)
