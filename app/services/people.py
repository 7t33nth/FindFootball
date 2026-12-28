"""Люди и чаты: кто пишет боту и куда бот может ответить."""

import secrets
from dataclasses import dataclass, replace

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app import config
from app.db.models import Chat, Game, GamePost, InviteStatus, Notification, Signup, User
from app.db.session import Sessions
from app.domain.status import ACTIVE_STATUSES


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

    async def allow_messages(self, person: Person) -> Person:
        """Человек открыл личку с ботом: туда можно писать, в том числе обновлять карточки."""
        async with self._sessions.begin() as session:
            await session.execute(update(User).where(User.id == person.id).values(can_dm=True))
            await session.execute(
                update(Chat)
                .where(Chat.telegram_chat_id == person.telegram_id)
                .values(is_active=True)
            )
        return replace(person, can_dm=True)

    async def set_reminders(self, person: Person, *, enabled: bool) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                update(User).where(User.id == person.id).values(reminders_enabled=enabled)
            )

    async def lost_chat(self, telegram_chat_id: int) -> None:
        """Писать в этот чат больше нельзя: бота убрали или заблокировали."""
        async with self._sessions.begin() as session:
            await session.execute(
                update(Chat)
                .where(Chat.telegram_chat_id == telegram_chat_id)
                .values(is_active=False)
            )
            await session.execute(
                update(User).where(User.telegram_id == telegram_chat_id).values(can_dm=False)
            )

    async def migrate_chat(self, old_id: int, new_id: int) -> None:
        """Группа стала супергруппой, и её id поменялся.

        Старые сообщения из новой группы не поправить, поэтому карточки отправятся заново.
        """
        async with self._sessions.begin() as session:
            old = await session.scalar(select(Chat).where(Chat.telegram_chat_id == old_id))
            if old is None:
                return
            new = await session.scalar(select(Chat).where(Chat.telegram_chat_id == new_id))
            if new is not None:
                # Из новой группы уже успели написать: оставляем прежнюю запись с её играми
                await _merge_chats(session, keep=old, drop=new)
            old.telegram_chat_id = new_id
            old.is_active = True
            await session.execute(
                update(GamePost)
                .where(
                    GamePost.chat_id == old.id,
                    GamePost.invite_status == InviteStatus.APPROVED,
                    GamePost.game_id.in_(select(Game.id).where(Game.status.in_(ACTIVE_STATUSES))),
                )
                .values(message_id=None, needs_update=True, revision=GamePost.revision + 1)
            )


async def _merge_chats(session: AsyncSession, keep: Chat, drop: Chat) -> None:
    kept_games = select(GamePost.game_id).where(GamePost.chat_id == keep.id)
    await session.execute(
        delete(GamePost).where(GamePost.chat_id == drop.id, GamePost.game_id.in_(kept_games))
    )
    for column in (
        GamePost.chat_id,
        Signup.source_chat_id,
        Game.origin_chat_id,
        Notification.chat_id,
    ):
        await session.execute(
            update(column.class_).where(column == drop.id).values({column: keep.id})
        )
    await session.delete(drop)
    await session.flush()
