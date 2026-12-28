"""Общее для всех обработчиков: кто пишет и из какого чата."""

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Chat, Message, TelegramObject, User

from app.services.container import Services

type Handler = Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]]

GROUPS = {"group", "supergroup"}


class PeopleMiddleware(BaseMiddleware):
    """Передаёт обработчику `person` и `chat_info`. Срабатывает, только если обработчик нашёлся."""

    async def __call__(self, handler: Handler, event: TelegramObject, data: dict[str, Any]) -> Any:
        services: Services = data["services"]
        user: User | None = data.get("event_from_user")
        chat: Chat | None = data.get("event_chat")
        if user is not None and _is_person(event):
            person = await services.people.remember_user(user.id, user.first_name, user.username)
            if chat is not None and chat.type == "private" and not person.can_dm:
                # Человек пишет боту сам, значит, и бот может ему писать
                person = await services.people.allow_messages(person)
            data["person"] = person
        if chat is not None and chat.type in GROUPS:
            data["chat_info"] = await services.people.remember_chat(chat.id, chat.title or "")
        return await handler(event, data)


def _is_person(event: TelegramObject) -> bool:
    """Анонимный админ и канал пишут не от своего имени, их запоминать нельзя."""
    if isinstance(event, Message):
        return event.sender_chat is None
    return isinstance(event, CallbackQuery)
