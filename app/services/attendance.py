"""Завершение игры и отметка явки."""

from collections.abc import Iterable
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Game, Signup, SignupStatus
from app.db.session import Sessions
from app.domain.attendance import Arrival, Refusal, unreplaced
from app.domain.clock import Clock
from app.domain.status import Actor, GameStatus
from app.services import errors
from app.services.errors import Reason
from app.services.lifecycle import (
    ensure_active,
    ensure_author,
    load_roster,
    lock_game,
    log_event,
    move,
    touch_cards,
)
from app.services.notices import Kind, notify, withdraw
from app.services.views import GameView, build_view


class AttendanceService:
    def __init__(self, sessions: Sessions, clock: Clock) -> None:
        self._sessions = sessions
        self._clock = clock

    async def finish(self, game_id: int, user_id: int) -> None:
        """«Закончили»: автор закрывает игру раньше, чем это сделает бот."""
        now = self._clock.now()
        async with self._sessions.begin() as session:
            game = await lock_game(session, game_id)
            ensure_author(game, user_id)
            ensure_active(game)
            if game.starts_at is None or game.starts_at > now:
                raise errors.Refusal(Reason.GAME_NOT_STARTED)
            await finish_game(session, game, Actor.AUTHOR, now, user_id)

    async def toggle(self, signup_id: int, user_id: int) -> GameView:
        """Автор снимает или возвращает отметку игрока."""
        async with self._sessions.begin() as session:
            signup = await session.get(Signup, signup_id)
            if signup is None:
                raise errors.Refusal(Reason.GAME_NOT_FOUND)
            game = await lock_game(session, signup.game_id)
            _ensure_open(game, user_id)
            await session.refresh(signup)
            if signup.status is SignupStatus.GOING:
                signup.attended = not signup.attended
                await session.flush()
            return await build_view(session, game)

    async def close(self, game_id: int, user_id: int) -> None:
        """«Готово»: отметки автора записаны."""
        async with self._sessions.begin() as session:
            game = await lock_game(session, game_id)
            _ensure_open(game, user_id)
            now = self._clock.now()
            game.attendance_closed_at = now
            log_event(session, game, "attendance", now, user_id)


def _ensure_open(game: Game, user_id: int) -> None:
    ensure_author(game, user_id)
    if game.status is not GameStatus.FINISHED or game.attendance_closed_at is not None:
        raise errors.Refusal(Reason.ATTENDANCE_CLOSED)


async def finish_game(
    session: AsyncSession, game: Game, actor: Actor, now: datetime, actor_id: int | None = None
) -> None:
    """Закрывает запись и спрашивает автора, кто пришёл. Сначала отмечены все."""
    assert game.starts_at is not None
    move(session, game, GameStatus.FINISHED, actor, now, actor_id)
    game.finished_at = now
    game.confirm_deadline = None
    await withdraw(session, game.id)
    roster = await load_roster(session, game)
    missing = _late_refusals(game.starts_at, roster.all)
    for signup in roster.all:
        if signup.status is SignupStatus.GOING:
            signup.attended = True
        elif signup.user_id in missing:
            signup.attended = False
    if roster.going:
        await notify(session, game, Kind.ATTENDANCE, now, user_id=game.author_id)
    else:
        game.attendance_closed_at = now
    await session.flush()
    await touch_cards(session, game)


async def close_without_absences(session: AsyncSession, game: Game, now: datetime) -> None:
    """Автор не ответил за сутки: прогулов нет ни у кого."""
    game.attendance_closed_at = now
    for signup in (await load_roster(session, game)).all:
        if signup.attended is not None:
            signup.attended = True if signup.status is SignupStatus.GOING else None


def _late_refusals(starts_at: datetime, signups: Iterable[Signup]) -> set[int]:
    refusals, arrivals = [], []
    for signup in signups:
        if signup.joined_at is None:
            continue
        if signup.status is SignupStatus.GOING:
            arrivals.append(Arrival(signup.joined_at, 1 + signup.guests))
        elif signup.status is SignupStatus.DECLINED and signup.declined_at is not None:
            refusals.append(Refusal(signup.user_id, signup.declined_at))
    return unreplaced(starts_at, refusals, arrivals)
