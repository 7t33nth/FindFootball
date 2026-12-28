"""Удобная обёртка для сценариев: люди пишут и нажимают, бот отвечает."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from itertools import count
from typing import Any
from urllib.parse import parse_qs, urlparse

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.types import CallbackQuery, Chat, Message, Update, User

from app.application import Application, build_application
from app.db.session import Sessions
from tests.conftest import FakeClock
from tests.e2e.fake_telegram import FakeSession, Screen


@dataclass(frozen=True, slots=True)
class Group:
    id: int
    title: str

    def as_chat(self) -> Chat:
        return Chat(id=self.id, type="supergroup", title=self.title)


class World:
    """Бот, поддельный Telegram и база вместе."""

    def __init__(self, sessions: Sessions, clock: FakeClock) -> None:
        self.sessions = sessions
        self.clock = clock
        self.telegram = FakeSession()
        self._updates = count(1)
        self._messages = count(1)
        self._people = count(501)
        self._groups = count(1)
        self.app: Application = self._build()

    def _build(self) -> Application:
        bot = Bot(
            "42:TEST",
            session=self.telegram,
            default=DefaultBotProperties(parse_mode="HTML"),
        )
        return build_application(bot, self.sessions, self.clock, bot_name="Тестбот")

    def restart(self) -> None:
        """Перезапуск процесса: в памяти ничего не остаётся, база та же."""
        self.app = self._build()

    def person(self, name: str, username: str | None = None) -> Player:
        return Player(self, next(self._people), name, username)

    def group(self, title: str) -> Group:
        return Group(-1_000_000_000_000 - next(self._groups), title)

    async def feed(self, **event: Any) -> None:
        update = Update(update_id=next(self._updates), **event)
        await self.app.dispatcher.feed_update(self.app.bot, update)

    def message(self, chat: Chat, user: User | None, **fields: Any) -> Message:
        return Message(
            message_id=next(self._messages),
            date=self.clock.now(),
            chat=chat,
            from_user=user,
            **fields,
        )


class Player:
    """Человек с телефоном."""

    def __init__(self, world: World, telegram_id: int, name: str, username: str | None) -> None:
        self.world = world
        self.id = telegram_id
        self.name = name
        self.username = username

    @property
    def user(self) -> User:
        return User(id=self.id, is_bot=False, first_name=self.name, username=self.username)

    @property
    def private(self) -> Chat:
        return Chat(id=self.id, type="private", first_name=self.name)

    @property
    def dm(self) -> Screen:
        """Последнее сообщение бота в личке."""
        return self.world.telegram.last(self.id)

    async def writes(self, text: str, group: Group | None = None, **fields: Any) -> None:
        chat = self.private if group is None else group.as_chat()
        await self.world.feed(message=self.world.message(chat, self.user, text=text, **fields))

    async def opens(self, link: str) -> None:
        """Переходит по ссылке t.me/<бот>?start=... и нажимает «Старт»."""
        payload = parse_qs(urlparse(link).query)["start"][0]
        assert len(payload) <= 64
        await self.writes(f"/start {payload}")

    async def presses(self, screen: Screen, label: str) -> str:
        """Нажимает кнопку под сообщением и возвращает всплывающий текст."""
        return await self.sends_callback(screen, screen.callback(label))

    async def sends_callback(self, screen: Screen, data: str) -> str:
        """Отправляет произвольные данные кнопки, в том числе поддельные."""
        assert 0 < len(data.encode()) <= 64
        chat = (
            Chat(id=screen.chat_id, type="private")
            if screen.chat_id > 0
            else Chat(id=screen.chat_id, type="supergroup", title="")
        )
        message = Message(
            message_id=screen.message_id,
            date=datetime.now(self.world.clock.now().tzinfo),
            chat=chat,
            text=screen.text,
        )
        await self.world.feed(
            callback_query=CallbackQuery(
                id=str(next(self.world._updates)),
                from_user=self.user,
                chat_instance="1",
                message=message,
                data=data,
            )
        )
        return self.world.telegram.last_popup
