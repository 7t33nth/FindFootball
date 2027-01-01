"""Удобная обёртка для сценариев: люди пишут и нажимают, бот отвечает."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from itertools import count
from typing import Any
from urllib.parse import parse_qs, urlparse

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.middlewares.manager import RequestMiddlewareManager
from aiogram.types import (
    CallbackQuery,
    Chat,
    ChatMemberBanned,
    ChatMemberLeft,
    ChatMemberMember,
    ChatMemberUpdated,
    ChatShared,
    Location,
    Message,
    Update,
    User,
)

from app.application import Application, build_application
from app.db.session import Sessions
from app.telegram.limits import Monotonic, Pause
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
        self.background = True  # выключить, чтобы проверить, что останется в очереди
        self.owner_id: int | None = None
        self.alive: Callable[[], None] = lambda: None
        self.monotonic: Monotonic = lambda: 0.0
        self.pause: Pause = self._skip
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
        self.telegram.middleware = RequestMiddlewareManager()
        return build_application(
            bot,
            self.sessions,
            self.clock,
            bot_name="Тестбот",
            owner_id=self.owner_id,
            alive=self.alive,
            monotonic=self.monotonic,
            pause=self.pause,
        )

    @staticmethod
    async def _skip(_: float) -> None:
        """Паузы между сообщениями в сценариях не ждём."""

    async def tick(self) -> None:
        """Срабатывание расписания: сроки, потом уведомления и карточки."""
        await self.app.services.timekeeper.run_due()
        await self.settle()

    async def wait(self, **delta: float) -> None:
        """Проходит время, и бот делает всё, что за это время наступило."""
        self.clock.advance(**delta)
        await self.tick()

    async def settle(self) -> None:
        """Фоновая работа, пока она не закончится: уведомления и карточки."""
        for _ in range(20):
            sent = await self.app.outbox.deliver_due()
            updated = await self.app.cards.update_all()
            if not sent and not updated:
                return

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
        if self.background:
            await self.settle()

    async def new_game(
        self,
        author: Player,
        group: Group,
        *,
        minimum: int | None = None,
        maximum: int | None = None,
        day: str = "2027-01-15",
        start: str = "19:00",
        thread_id: int | None = None,
        **details: str,
    ) -> Screen:
        """Автор создаёт игру с полем в обычном диалоге. Возвращает карточку в группе."""
        in_topic = {"message_thread_id": thread_id, "is_topic_message": True} if thread_id else {}
        await author.writes("/creategame", group, **in_topic)
        await author.opens(self.telegram.last(group.id).url("Создать игру"))
        await author.presses(author.dm, "Да, есть")
        await self._answer_main_questions(author, minimum, maximum, day, start)
        await self._publish(author, details)
        return self.telegram.last(group.id)

    async def new_gathering(
        self,
        author: Player,
        group: Group,
        *,
        minimum: int | None = None,
        maximum: int | None = None,
        day: str = "2027-01-15",
        window: str = "19-22",
        **details: str,
    ) -> Screen:
        """«Сбор»: поля ещё нет, известен только промежуток."""
        await author.writes("/creategame", group)
        await author.opens(self.telegram.last(group.id).url("Создать игру"))
        await author.presses(author.dm, "Нет, ещё ищем")
        await self._answer_main_questions(author, minimum, maximum, day, window)
        await self._publish(author, details)
        return self.telegram.last(group.id)

    async def _answer_main_questions(
        self, author: Player, minimum: int | None, maximum: int | None, day: str, start: str
    ) -> None:
        for number in (minimum, maximum):
            if number is None:
                await author.presses(author.dm, "Не имеет значения")
            else:
                await author.writes(str(number))
        await author.sends_callback(author.dm, f"a:day:{day}")
        await author.writes(start)

    async def _publish(self, author: Player, details: dict[str, str]) -> None:
        for term, value in details.items():
            await author.presses(author.dm, "Добавить детали")
            await author.sends_callback(author.dm, f"t:{term}")
            await author.writes(value)
            if term == "place":
                # Следом бот спрашивает точку на карте
                await author.presses(author.dm, "Не указывать")
        await author.presses(author.dm, "Опубликовать")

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

    async def sends_location(self, latitude: float, longitude: float) -> None:
        location = Location(latitude=latitude, longitude=longitude)
        await self.world.feed(
            message=self.world.message(self.private, self.user, location=location)
        )

    async def opens(self, link: str) -> None:
        """Переходит по ссылке t.me/<бот>?start=... и нажимает «Старт»."""
        payload = parse_qs(urlparse(link).query)["start"][0]
        assert len(payload) <= 64
        await self.writes(f"/start {payload}")

    async def manages_game(self) -> None:
        """Находит свою единственную игру через /activegames и открывает управление."""
        await self.writes("/activegames")
        await self.sends_callback(self.dm, self.dm.markup.inline_keyboard[0][0].callback_data)
        await self.presses(self.dm, "Управлять игрой")

    async def moves_bot(self, group: Group | None, *, present: bool) -> None:
        """Добавляет бота в группу или убирает его. Без группы: запускает или блокирует в личке."""
        bot = User(id=42, is_bot=True, first_name="Футбот", username="footbot")
        inside = ChatMemberMember(user=bot)
        outside = (
            ChatMemberLeft(user=bot)
            if group
            else ChatMemberBanned(user=bot, until_date=self.world.clock.now())
        )
        await self.world.feed(
            my_chat_member=ChatMemberUpdated(
                chat=self.private if group is None else group.as_chat(),
                from_user=self.user,
                date=self.world.clock.now(),
                old_chat_member=outside if present else inside,
                new_chat_member=inside if present else outside,
            )
        )

    async def shares_chat(self, request_id: int, group: Group) -> None:
        """Выбирает чат системной кнопкой."""
        shared = ChatShared(request_id=request_id, chat_id=group.id, title=group.title)
        await self.world.feed(
            message=self.world.message(self.private, self.user, chat_shared=shared)
        )

    async def presses(self, screen: Screen, label: str) -> str:
        """Нажимает кнопку под сообщением и возвращает всплывающий текст."""
        return await self.sends_callback(screen, screen.callback(label))

    async def presses_card(self, chat_id: int, data: str) -> None:
        """Нажимает кнопку сообщения, которое в чате уже есть."""
        await self.sends_callback(Screen(chat_id, 1, ""), data)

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
