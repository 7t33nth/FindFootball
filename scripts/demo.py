"""Вымышленные игры, чтобы показать бота: python -m scripts.demo.

Повторный запуск заменяет прежнее демо. Настоящим людям и чатам ничего не отправляется,
в статистику и метрики демо не попадает.
"""

import asyncio
import io
import re
import sys
from datetime import datetime, time, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncConnection, async_sessionmaker

from app import config
from app.config import DatabaseSettings
from app.db.models import Chat, Game, Notification, User
from app.db.session import Sessions, create_engine
from app.domain.clock import SystemClock
from app.domain.terms import Terms
from app.services.booking import BookedField
from app.services.container import Services, build_services
from app.services.people import ChatInfo, Person
from app.services.signups import Press
from app.services.views import build_view
from app.telegram.card import card_text

# Таких номеров у настоящих людей и групп не бывает
_CHATS = {-1: "Демо: Офис", -2: "Демо: Двор", -3: "Демо: Универ"}
_FIRST_PERSON = -101
_NAMES = (
    "Арман", "Данияр", "Тимур", "Олег", "Сергей", "Айгерим", "Ержан", "Максим", "Руслан",
    "Нурлан", "Игорь", "Алия", "Бауыржан", "Денис", "Санжар", "Виктор",
)  # fmt: skip


class DemoClock:
    """Часы, которые можно отвести назад, чтобы сыграть прошедшую игру."""

    def __init__(self, now: datetime) -> None:
        self.current = now

    def now(self) -> datetime:
        return self.current


async def fill(sessions: Sessions, now: datetime) -> list[str]:
    """Создаёт демо теми же действиями, что и живые люди. Возвращает тексты карточек."""
    await clear(sessions)
    clock = DemoClock(now)
    stage = _Stage(build_services(sessions, clock), sessions, clock)
    await stage.prepare()
    games = [
        await stage.short_of_people(),
        await stage.shared_squad(),
        await stage.gathering(),
        await stage.played(),
    ]
    async with sessions.begin() as session:
        await session.execute(update(Game).where(Game.id.in_(games)).values(is_demo=True))
        await session.execute(delete(Notification).where(Notification.game_id.in_(games)))
        # Бот не пишет в чаты, где его нет
        await session.execute(
            update(Chat).where(Chat.telegram_chat_id.in_(_CHATS)).values(is_active=False)
        )
    async with sessions() as session:
        return [
            card_text(await build_view(session, await session.get_one(Game, game_id)))
            for game_id in games
        ]


async def clear(sessions: Sessions) -> None:
    async with sessions.begin() as session:
        await session.execute(delete(Game).where(Game.is_demo))
        await session.execute(delete(User).where(User.telegram_id < 0))
        await session.execute(delete(Chat).where(Chat.telegram_chat_id.in_(_CHATS)))


class _Stage:
    def __init__(self, services: Services, sessions: Sessions, clock: DemoClock) -> None:
        self._services = services
        self._sessions = sessions
        self._clock = clock
        self._today = clock.now().astimezone(config.TIMEZONE).date()
        self._people: list[Person] = []
        self._chats: list[ChatInfo] = []

    async def prepare(self) -> None:
        for number, name in enumerate(_NAMES):
            person = await self._services.people.remember_user(_FIRST_PERSON - number, name, None)
            self._people.append(person)
        for chat_id, title in _CHATS.items():
            self._chats.append(await self._services.people.remember_chat(chat_id, title))

    async def short_of_people(self) -> int:
        """Завтра игра, а людей не хватает."""
        terms = Terms(
            has_field=True,
            starts_at=self._at(1, 19),
            ends_at=self._at(1, 20, 30),
            place="Демо-арена, поле 2",
            field_price=18_000,
            min_players=10,
            max_players=12,
        )
        game_id = await self._create(self._people[0], self._chats[0], terms)
        await self._join(game_id, self._people[:6], self._chats[0])
        return game_id

    async def shared_squad(self) -> int:
        """Один состав из двух чатов, с гостями и листом ожидания."""
        terms = Terms(
            has_field=True,
            starts_at=self._at(3, 20),
            ends_at=self._at(3, 21, 30),
            place="Демо-манеж",
            field_price=24_000,
            min_players=8,
            max_players=10,
            rules="Свитер тёмный и светлый с собой",
        )
        author = self._people[1]
        game_id = await self._create(author, self._chats[0], terms)
        yard = self._chats[1]
        await self._services.invites.invite(game_id, author.id, yard.id)
        await self._join(game_id, self._people[1:6], self._chats[0])
        await self._join(game_id, self._people[8:12], yard)
        await self._services.signups.add_guest(await self._press(game_id, self._people[8], yard))
        for person in self._people[12:14]:
            await self._services.signups.join_queue(await self._press(game_id, person, yard))
        return game_id

    async def gathering(self) -> int:
        """«Сбор»: людей набралось, поле ищут."""
        terms = Terms(
            has_field=False,
            window_start=self._at(5, 18),
            window_end=self._at(5, 22),
            district="Демо-район",
            approx_price=2_000,
            min_players=6,
        )
        game_id = await self._create(self._people[6], self._chats[2], terms)
        await self._join(game_id, self._people[6:13], self._chats[2])
        for person in self._people[6:10]:
            await self._services.signups.confirm(await self._press(game_id, person, self._chats[2]))
        await self._services.booking.reserve(
            await self._press(game_id, self._people[7], self._chats[2])
        )
        return game_id

    async def played(self) -> int:
        """Позавчера сыграли, один не пришёл."""
        now = self._clock.current
        self._clock.current = self._at(-6, 12)
        terms = Terms(
            has_field=False,
            window_start=self._at(-2, 18),
            window_end=self._at(-2, 22),
            min_players=8,
        )
        author, chat = self._people[3], self._chats[1]
        game_id = await self._create(author, chat, terms)
        await self._join(game_id, self._people[2:11], chat)
        await self._services.booking.reserve(await self._press(game_id, self._people[4], chat))
        booked = BookedField(
            place="Демо-стадион",
            starts_at=self._at(-2, 19),
            ends_at=self._at(-2, 21),
            field_price=20_000,
        )
        await self._services.booking.complete(game_id, self._people[4].id, booked)
        self._clock.current = self._at(-2, 21)
        await self._services.attendance.finish(game_id, author.id)
        async with self._sessions() as session:
            game = await session.get_one(Game, game_id)
            absent = (await build_view(session, game)).squad[-1]
        await self._services.attendance.toggle(absent.signup_id, author.id)
        await self._services.attendance.close(game_id, author.id)
        self._clock.current = now
        return game_id

    def _at(self, days: int, hour: int, minute: int = 0) -> datetime:
        day = self._today + timedelta(days=days)
        return datetime.combine(day, time(hour, minute), config.TIMEZONE)

    async def _create(self, author: Person, chat: ChatInfo, terms: Terms) -> int:
        return (await self._services.games.create(author.id, chat.code, None, terms)).id

    async def _join(self, game_id: int, people: list[Person], chat: ChatInfo) -> None:
        for person in people:
            await self._services.signups.join(await self._press(game_id, person, chat))

    async def _press(self, game_id: int, person: Person, chat: ChatInfo) -> Press:
        async with self._sessions() as session:
            version = await session.scalar(select(Game.version).where(Game.id == game_id))
        assert version is not None
        return Press(
            game_id=game_id,
            version=version,
            user_id=person.id,
            telegram_chat_id=chat.telegram_chat_id,
        )


def single_transaction(connection: AsyncConnection) -> Sessions:
    """Сессии, которые фиксируются все вместе: работающий бот не увидит демо наполовину."""
    return async_sessionmaker(
        connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
    )


async def run() -> list[str]:
    engine = create_engine(DatabaseSettings().database_url)
    try:
        async with engine.begin() as connection:
            return await fill(single_transaction(connection), SystemClock().now())
    finally:
        await engine.dispose()


def main() -> None:
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")  # при записи в файл Windows берёт свою кодировку
    for card in asyncio.run(run()):
        print(re.sub(r"</?\w+>", "", card), end="\n\n")


if __name__ == "__main__":
    main()
