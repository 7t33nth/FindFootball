"""Сервисы с настоящей базой, без Telegram."""

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import count
from typing import Any

import pytest
from sqlalchemy import select

from app.db.models import Game, NoticeStatus, Notification, Signup, SignupStatus
from app.db.session import Sessions
from app.domain.terms import Terms
from app.services.container import Services, build_services
from app.services.people import ChatInfo, Person
from app.services.signups import Press
from tests.conftest import FakeClock


@dataclass
class Field:
    """Площадка для проверок: быстро создаёт людей, чаты и игры."""

    sessions: Sessions
    clock: FakeClock
    services: Services
    _ids: Iterator[int] = field(default_factory=lambda: count(1))

    async def person(self, *, can_dm: bool = True) -> Person:
        number = next(self._ids)
        person = await self.services.people.remember_user(1000 + number, f"Игрок {number}", None)
        return await self.services.people.allow_messages(person) if can_dm else person

    async def chat(self) -> ChatInfo:
        number = next(self._ids)
        return await self.services.people.remember_chat(-1000 - number, f"Чат {number}")

    async def game(
        self,
        author: Person,
        chat: ChatInfo,
        *,
        starts_in: timedelta = timedelta(days=5),
        **terms: Any,
    ) -> int:
        """Игра с полем."""
        starts_at = self.clock.now() + starts_in
        values = Terms(has_field=True, starts_at=starts_at, **terms)
        return (await self.services.games.create(author.id, chat.code, None, values)).id

    async def gathering(
        self,
        author: Person,
        chat: ChatInfo,
        *,
        starts_in: timedelta = timedelta(days=5),
        **terms: Any,
    ) -> int:
        """«Сбор» без поля с промежутком в три часа."""
        start = self.clock.now() + starts_in
        values = Terms(
            has_field=False, window_start=start, window_end=start + timedelta(hours=3), **terms
        )
        return (await self.services.games.create(author.id, chat.code, None, values)).id

    async def press(self, game_id: int, person: Person, chat: ChatInfo | None) -> Press:
        """Нажатие под свежей карточкой в чате или, без чата, в личке."""
        return Press(
            game_id=game_id,
            version=(await self.row(game_id)).version,
            user_id=person.id,
            telegram_chat_id=person.telegram_id if chat is None else chat.telegram_chat_id,
        )

    async def join(self, game_id: int, person: Person, chat: ChatInfo | None) -> None:
        await self.services.signups.join(await self.press(game_id, person, chat))

    async def fill(self, game_id: int, chat: ChatInfo, number: int) -> list[Person]:
        people = [await self.person() for _ in range(number)]
        for person in people:
            await self.join(game_id, person, chat)
        return people

    async def row(self, game_id: int) -> Game:
        async with self.sessions() as session:
            return await session.get_one(Game, game_id)

    async def signups(self, game_id: int, status: SignupStatus) -> list[Signup]:
        async with self.sessions() as session:
            rows = await session.scalars(
                select(Signup)
                .where(Signup.game_id == game_id, Signup.status == status)
                .order_by(Signup.queue_position, Signup.id)
            )
            return list(rows)

    async def notices(
        self, game_id: int, kind: str, status: NoticeStatus | None = NoticeStatus.PENDING
    ) -> list[Notification]:
        async with self.sessions() as session:
            query = select(Notification).where(
                Notification.game_id == game_id, Notification.kind == kind
            )
            if status is not None:
                query = query.where(Notification.status == status)
            return list(await session.scalars(query.order_by(Notification.id)))

    def at(self, **delta: float) -> datetime:
        return self.clock.now() + timedelta(**delta)


@pytest.fixture
def pitch(sessions: Sessions, clock: FakeClock) -> Field:
    return Field(sessions, clock, build_services(sessions, clock))
