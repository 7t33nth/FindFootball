"""Что запланировано на будущее: напоминания игрокам и предупреждения о недоборе автору.

Всё расписание лежит в `notifications`. Нужно ли сообщение, решается в момент отправки:
к этому времени минимум уже мог набраться, а игрок отказаться.
"""

from collections.abc import Iterable
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app import config
from app.db.models import Game
from app.services.notices import Kind, notify, withdraw

REMINDERS = {
    Kind.REMINDER_DAY: config.REMINDER_DAY,
    Kind.REMINDER_SOON: config.REMINDER_SOON,
}
SHORTAGE = (Kind.SHORTAGE_INVITE, Kind.SHORTAGE_NOTICE)


async def plan_reminders(
    session: AsyncSession, game: Game, user_ids: Iterable[int], now: datetime
) -> None:
    """Напоминания за день и за два часа. Прошедшие моменты пропускаются."""
    if game.starts_at is None:
        return
    for user_id in user_ids:
        for kind, lead in REMINDERS.items():
            await _plan(session, game, kind, user_id, game.starts_at - lead, now)


async def plan_all(
    session: AsyncSession, game: Game, players: Iterable[int], now: datetime
) -> None:
    """Составляет расписание заново: после создания игры, переноса и брони."""
    await withdraw(session, game.id, kinds=[*REMINDERS, *SHORTAGE])
    await plan_reminders(session, game, players, now)
    for kind, moment in _shortage_moments(game).items():
        await _plan(session, game, kind, game.author_id, moment, now)


def _shortage_moments(game: Game) -> dict[Kind, datetime]:
    if game.starts_at is not None:
        return {
            Kind.SHORTAGE_INVITE: game.starts_at - config.SHORTAGE_INVITE_FIELD,
            Kind.SHORTAGE_NOTICE: game.starts_at - config.SHORTAGE_NOTICE,
        }
    assert game.window_start is not None
    return {Kind.SHORTAGE_INVITE: game.window_start - config.SHORTAGE_INVITE_GATHERING}


async def _plan(
    session: AsyncSession, game: Game, kind: Kind, user_id: int, moment: datetime, now: datetime
) -> None:
    if moment > now:
        await notify(session, game, kind, now, user_id=user_id, send_at=moment)
