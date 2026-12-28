"""Всё, что происходит само, когда наступает время."""

from collections.abc import Awaitable, Callable
from datetime import datetime

from sqlalchemy import ColumnElement, delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import config
from app.db.models import Dialog, Game
from app.db.session import Sessions
from app.domain.clock import Clock
from app.domain.schedule import auto_finish_at
from app.domain.status import (
    ACTIVE_STATUSES,
    WITH_FIELD_STATUSES,
    WITHOUT_FIELD_STATUSES,
    Actor,
    GameStatus,
)
from app.services.attendance import close_without_absences, finish_game
from app.services.games import cancel_game
from app.services.lifecycle import (
    free_seat,
    load_roster,
    lock_game,
    log_event,
    release_booking,
    settle,
    touch_cards,
)
from app.services.notices import SEAT_KINDS, Kind, notify, withdraw
from app.services.views import awaits_answer

type Step = Callable[[AsyncSession, Game, datetime], Awaitable[None]]


class Timekeeper:
    """Раз в тик проверяет сроки. Каждая игра обрабатывается в своей транзакции."""

    def __init__(self, sessions: Sessions, clock: Clock) -> None:
        self._sessions = sessions
        self._clock = clock

    async def run_due(self) -> None:
        """Сбой в одной игре не мешает остальным: все такие сбои поднимаются в конце разом."""
        now = self._clock.now()
        errors: list[Exception] = []
        for is_due, step in (
            (_consent_is_over(now), release_unanswered),
            (_booking_is_over(now), free_booking),
            (_deadline_has_come(now), ask_author),
            (_author_is_silent(now), cancel_gathering),
            (_game_has_started(now), finish_if_over),
            (_attendance_is_over(now), close_without_absences),
        ):
            errors += await self._run(is_due, step, now)
        async with self._sessions.begin() as session:
            await session.execute(
                delete(Dialog).where(Dialog.updated_at <= now - config.DIALOG_TTL)
            )
        if errors:
            raise ExceptionGroup("Не все сроки обработаны", errors)

    async def _run(self, is_due: ColumnElement[bool], step: Step, now: datetime) -> list[Exception]:
        async with self._sessions() as session:
            game_ids = await session.scalars(
                select(Game.id).where(is_due, ~Game.is_demo).order_by(Game.id)
            )
            due = list(game_ids)
        errors = []
        for game_id in due:
            try:
                async with self._sessions.begin() as session:
                    game = await lock_game(session, game_id)
                    # Пока ждали блокировку, игру могли изменить
                    if await session.scalar(select(is_due).where(Game.id == game_id)):
                        await step(session, game, now)
            except Exception as error:
                errors.append(error)
        return errors


def _consent_is_over(now: datetime) -> ColumnElement[bool]:
    return Game.status.in_(ACTIVE_STATUSES) & (Game.confirm_deadline <= now)


def _booking_is_over(now: datetime) -> ColumnElement[bool]:
    return (Game.status == GameStatus.FIELD_SEARCH) & (Game.booking_expires_at <= now)


def _deadline_has_come(now: datetime) -> ColumnElement[bool]:
    """Пока кто-то бронирует поле, его не торопим: полчаса ничего не решают."""
    return (
        Game.status.in_(WITHOUT_FIELD_STATUSES)
        & (Game.deadline_at <= now)
        & Game.deadline_asked_at.is_(None)
        & Game.booking_expires_at.is_(None)
    )


def _author_is_silent(now: datetime) -> ColumnElement[bool]:
    return (
        Game.status.in_(WITHOUT_FIELD_STATUSES)
        & (Game.deadline_asked_at <= now - config.GATHERING_ANSWER_WINDOW)
        & Game.booking_expires_at.is_(None)
    )


def _game_has_started(now: datetime) -> ColumnElement[bool]:
    return Game.status.in_(WITH_FIELD_STATUSES) & (Game.starts_at <= now)


def _attendance_is_over(now: datetime) -> ColumnElement[bool]:
    return (
        (Game.status == GameStatus.FINISHED)
        & Game.attendance_closed_at.is_(None)
        & (Game.finished_at <= now - config.ATTENDANCE_WINDOW)
    )


async def finish_if_over(session: AsyncSession, game: Game, now: datetime) -> None:
    assert game.starts_at is not None
    if auto_finish_at(game.starts_at, game.ends_at) <= now:
        await finish_game(session, game, Actor.BOT, now)


async def free_booking(session: AsyncSession, game: Game, now: datetime) -> None:
    """Полчаса вышли, а поле не введено."""
    log_event(session, game, "booking_expired", now, game.booker_id)
    release_booking(game)
    await session.flush()
    await touch_cards(session, game)


async def ask_author(session: AsyncSession, game: Game, now: datetime) -> None:
    """Крайний срок «Сбора»: перенести на другой день или отменить."""
    game.deadline_asked_at = now
    await notify(session, game, Kind.DEADLINE, now, user_id=game.author_id, event=now.timestamp())


async def cancel_gathering(session: AsyncSession, game: Game, now: datetime) -> None:
    await cancel_game(session, game, Actor.BOT, now)


async def release_unanswered(session: AsyncSession, game: Game, now: datetime) -> None:
    """Срок подтверждения вышел: места тех, кто не ответил, освобождаются. Явка не страдает."""
    roster = await load_roster(session, game)
    for signup in roster.going:
        if awaits_answer(game, signup):
            free_seat(signup, now, blameless=True)
            log_event(session, game, "seat_lost", now, signup.user_id)
            await withdraw(session, game.id, kinds=SEAT_KINDS, user_id=signup.user_id)
            await notify(session, game, Kind.SEAT_LOST, now, user_id=signup.user_id)
    game.confirm_deadline = None
    await session.flush()
    await settle(session, game, roster, now)
