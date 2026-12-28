"""Всё, что происходит само, когда наступает время."""

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime

from sqlalchemy import ColumnElement, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Game
from app.db.session import Sessions
from app.domain.clock import Clock
from app.domain.status import ACTIVE_STATUSES
from app.services.lifecycle import free_seat, load_roster, lock_game, log_event, settle
from app.services.notices import SEAT_KINDS, Kind, notify, withdraw
from app.services.views import awaits_answer

logger = logging.getLogger(__name__)

type Step = Callable[[AsyncSession, Game, datetime], Awaitable[None]]


class Timekeeper:
    """Раз в тик проверяет сроки. Каждая игра обрабатывается в своей транзакции."""

    def __init__(self, sessions: Sessions, clock: Clock) -> None:
        self._sessions = sessions
        self._clock = clock

    async def run_due(self) -> None:
        now = self._clock.now()
        for is_due, step in ((_consent_is_over, release_unanswered),):
            await self._run(is_due(now), step, now)

    async def _run(self, is_due: ColumnElement[bool], step: Step, now: datetime) -> None:
        async with self._sessions() as session:
            game_ids = await session.scalars(
                select(Game.id).where(is_due, ~Game.is_demo).order_by(Game.id)
            )
            due = list(game_ids)
        for game_id in due:
            try:
                async with self._sessions.begin() as session:
                    game = await lock_game(session, game_id)
                    # Пока ждали блокировку, игру могли изменить
                    if await session.scalar(select(is_due).where(Game.id == game_id)):
                        await step(session, game, now)
            except Exception:
                logger.exception("Игра %s: шаг %s не выполнен", game_id, step.__name__)


def _consent_is_over(now: datetime) -> ColumnElement[bool]:
    return Game.status.in_(ACTIVE_STATUSES) & (Game.confirm_deadline <= now)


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
