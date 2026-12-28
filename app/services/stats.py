"""Явка: в чате, своя и общая."""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import ColumnElement, func, select

from app import config
from app.db.models import Game, Signup, User
from app.db.session import Sessions


@dataclass(frozen=True, slots=True)
class StatsLine:
    name: str
    came: int
    total: int


class StatsService:
    """Считаются только игры, по которым явка уже закрыта."""

    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def of_chat(self, chat_id: int) -> Sequence[StatsLine]:
        """Только те, кто записывался через этот чат: людей из других чатов не раскрываем."""
        return await self._lines(Signup.source_chat_id == chat_id)

    async def of_person(self, user_id: int) -> StatsLine | None:
        lines = await self._lines(User.id == user_id)
        return lines[0] if lines else None

    async def everywhere(self) -> Sequence[StatsLine]:
        """Общий список по всем чатам. Кто скрылся, не виден никому."""
        return await self._lines(
            User.hidden_in_globalstats.is_(False), limit=config.GLOBAL_STATS_SIZE
        )

    async def switch_visibility(self, user_id: int) -> bool:
        """Скрывает человека из общего списка или возвращает его. True: теперь он виден."""
        async with self._sessions.begin() as session:
            user = await session.get_one(User, user_id, with_for_update=True)
            user.hidden_in_globalstats = not user.hidden_in_globalstats
            return not user.hidden_in_globalstats

    async def _lines(
        self, condition: ColumnElement[bool], limit: int | None = None
    ) -> Sequence[StatsLine]:
        came = func.count().filter(Signup.attended.is_(True))
        async with self._sessions() as session:
            rows = await session.execute(
                select(User.first_name, came, func.count())
                .join(Signup, Signup.user_id == User.id)
                .join(Game, Game.id == Signup.game_id)
                .where(
                    condition,
                    Signup.attended.is_not(None),
                    Game.attendance_closed_at.is_not(None),
                    ~Game.is_demo,
                    User.telegram_id.is_not(None),
                )
                .group_by(User.id)
                .order_by(came.desc(), func.count(), User.first_name, User.id)
                .limit(limit)
            )
            return [StatsLine(name, played, total) for name, played, total in rows]
