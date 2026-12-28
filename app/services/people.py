"""Люди и чаты: кто пишет боту и куда бот может ответить."""

import secrets
from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from app import config
from app.db.models import Chat, User
from app.db.session import Sessions


@dataclass(frozen=True, slots=True)
class Person:
    id: int
    telegram_id: int
    first_name: str
    can_dm: bool
    reminders_enabled: bool


@dataclass(frozen=True, slots=True)
class ChatInfo:
    id: int
    telegram_chat_id: int
    title: str
    code: str


def new_code() -> str:
    """Случайный код для ссылок: 128 бит, только символы, допустимые в параметре start."""
    return secrets.token_urlsafe(config.PUBLIC_CODE_BYTES)


def _person(user: User) -> Person:
    assert user.telegram_id is not None
    return Person(user.id, user.telegram_id, user.first_name, user.can_dm, user.reminders_enabled)


def _chat_info(chat: Chat) -> ChatInfo:
    return ChatInfo(chat.id, chat.telegram_chat_id, chat.title, chat.code)


class PeopleService:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def remember_user(
        self, telegram_id: int, first_name: str, username: str | None
    ) -> Person:
        """Находит или создаёт человека. Пишет в базу, только если что-то изменилось."""
        async with self._sessions.begin() as session:
            query = select(User).where(User.telegram_id == telegram_id)
            user = await session.scalar(query)
            if user is None:
                await session.execute(
                    insert(User)
                    .values(telegram_id=telegram_id, first_name=first_name, username=username)
                    .on_conflict_do_nothing(index_elements=[User.telegram_id])
                )
                user = (await session.execute(query)).scalar_one()
            if (user.first_name, user.username) != (first_name, username):
                user.first_name, user.username = first_name, username
            return _person(user)

    async def remember_chat(self, telegram_chat_id: int, title: str) -> ChatInfo:
        """Находит или создаёт чат, из которого пришло сообщение: значит, бот в нём работает."""
        async with self._sessions.begin() as session:
            query = select(Chat).where(Chat.telegram_chat_id == telegram_chat_id)
            chat = await session.scalar(query)
            if chat is None:
                await session.execute(
                    insert(Chat)
                    .values(telegram_chat_id=telegram_chat_id, title=title, code=new_code())
                    .on_conflict_do_nothing(index_elements=[Chat.telegram_chat_id])
                )
                chat = (await session.execute(query)).scalar_one()
            if (chat.title, chat.is_active) != (title, True):
                chat.title, chat.is_active = title, True
            return _chat_info(chat)

    async def find_chat(self, code: str) -> ChatInfo | None:
        async with self._sessions() as session:
            chat = await session.scalar(select(Chat).where(Chat.code == code, Chat.is_active))
            return None if chat is None else _chat_info(chat)

    async def set_can_dm(self, telegram_id: int, can_dm: bool) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                update(User).where(User.telegram_id == telegram_id).values(can_dm=can_dm)
            )
