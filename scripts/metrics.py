"""Цифры о работе бота: python -m scripts.metrics.

Демо не считается. Игра попадает в доли, когда уже ясно, чем она закончилась: прошла или
отменена.
"""

import asyncio
import io
import sys
from dataclasses import dataclass

from sqlalchemy import ColumnElement, Select, distinct, exists, func, select

from app.config import DatabaseSettings
from app.db.models import Game, GameEvent, Signup, SignupStatus, User
from app.db.session import Sessions, create_engine, create_sessions
from app.domain.status import GameStatus

NO_DATA = "данных пока нет"

_IS_OVER = Game.status.in_([GameStatus.FINISHED, GameStatus.CANCELLED])


@dataclass(frozen=True, slots=True)
class Part:
    """Сколько из скольких."""

    count: int
    total: int

    def __str__(self) -> str:
        if self.total == 0:
            return NO_DATA
        return f"{self.count / self.total:.0%} ({self.count} из {self.total})"


@dataclass(frozen=True, slots=True)
class Metrics:
    reached_minimum: Part
    several_chats: Part
    booked: Part
    attendance: Part
    promoted: int | None
    by_others: Part | None

    def lines(self) -> list[str]:
        promoted = NO_DATA if self.promoted is None else str(self.promoted)
        by_others = "не указан ADMIN_TELEGRAM_ID" if self.by_others is None else self.by_others
        return [
            f"Игры, набравшие минимум: {self.reached_minimum}",
            f"Игры с составом из нескольких чатов: {self.several_chats}",
            f"«Сборы», дошедшие до брони: {self.booked}",
            f"Явка: {self.attendance}",
            f"Замены из листа ожидания: {promoted}",
            f"Игры, созданные не владельцем: {by_others}",
        ]


async def collect(sessions: Sessions, owner_telegram_id: int | None) -> Metrics:
    async with sessions() as session:

        async def part(good: ColumnElement[bool], *among: ColumnElement[bool]) -> Part:
            query: Select[int, int] = (
                select(func.count().filter(good), func.count())
                .select_from(Game)
                .join(User, User.id == Game.author_id)
                .where(~Game.is_demo, *among)
            )
            count, total = (await session.execute(query)).one()
            return Part(count, total)

        came, expected = (
            await session.execute(
                select(func.count().filter(Signup.attended.is_(True)), func.count())
                .join(Game, Game.id == Signup.game_id)
                .where(
                    ~Game.is_demo,
                    Game.attendance_closed_at.is_not(None),
                    Signup.attended.is_not(None),
                )
            )
        ).one()
        any_games = await session.scalar(select(exists().where(~Game.is_demo)))
        promoted = await session.scalar(
            select(func.count())
            .select_from(GameEvent)
            .join(Game, Game.id == GameEvent.game_id)
            .where(~Game.is_demo, GameEvent.kind == "promoted")
        )
        return Metrics(
            # «Сбор» набирает минимум раньше, чем находится поле
            reached_minimum=await part(
                _has_been(GameStatus.CONFIRMED) | _has_been(GameStatus.FIELD_SEARCH),
                _IS_OVER,
                Game.min_players.is_not(None),
            ),
            several_chats=await part(_CHATS_IN_SQUAD > 1, Game.status == GameStatus.FINISHED),
            booked=await part(
                _has_been(GameStatus.CONFIRMED), _IS_OVER, Game.window_start.is_not(None)
            ),
            attendance=Part(came, expected),
            promoted=promoted if any_games else None,
            by_others=None
            if owner_telegram_id is None
            else await part(User.telegram_id.is_distinct_from(owner_telegram_id)),
        )


def _has_been(status: GameStatus) -> ColumnElement[bool]:
    """Побывала ли игра в этом статусе, даже если потом ушла из него."""
    return exists().where(
        GameEvent.game_id == Game.id,
        GameEvent.kind == "status",
        GameEvent.payload["new"].as_string() == status,
    )


_CHATS_IN_SQUAD = (
    select(func.count(distinct(Signup.source_chat_id)))
    .where(Signup.game_id == Game.id, Signup.status == SignupStatus.GOING)
    .scalar_subquery()
)


async def run() -> Metrics:
    settings = DatabaseSettings()
    engine = create_engine(settings.database_url)
    try:
        return await collect(create_sessions(engine), settings.admin_telegram_id)
    finally:
        await engine.dispose()


def main() -> None:
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    print("\n".join(asyncio.run(run()).lines()))


if __name__ == "__main__":
    main()
