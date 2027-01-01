"""Поддельный Telegram: хранит экран каждого чата, записывает вызовы и умеет отказывать."""

import asyncio
import re
from collections.abc import AsyncGenerator, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import count
from typing import Any, cast

from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
)
from aiogram.methods import (
    AnswerCallbackQuery,
    EditMessageText,
    GetMe,
    SendMessage,
    TelegramMethod,
)
from aiogram.types import BotFullInfo, Chat, InlineKeyboardMarkup, Message

BOT_USER = BotFullInfo(
    id=42,
    is_bot=True,
    first_name="Футбот",
    username="footbot",
    can_join_groups=True,
    can_read_all_group_messages=False,
    supports_guest_queries=False,
    supports_inline_queries=False,
    needs_inline_query_location=False,
    can_connect_to_business=False,
    has_main_web_app=False,
    has_topics_enabled=False,
    allows_users_to_create_topics=False,
    has_topic_sidebar=False,
    can_manage_bots=False,
    supports_join_request_queries=False,
)

type Failure = Callable[[TelegramMethod[Any]], Exception | None]


@dataclass(slots=True)
class Screen:
    """Сообщение, как его сейчас видят в чате."""

    chat_id: int
    message_id: int
    text: str
    markup: Any = None
    thread_id: int | None = None
    reply_to: int | None = None
    deleted: bool = False
    edits: int = 0

    @property
    def buttons(self) -> list[str]:
        """Подписи кнопок без значков в начале."""
        if not isinstance(self.markup, InlineKeyboardMarkup):
            return []
        return [
            re.sub(r"^\W+", "", button.text)
            for row in self.markup.inline_keyboard
            for button in row
        ]

    def callback(self, label: str) -> str:
        """Данные кнопки, в подписи которой есть `label`."""
        return self._button(label).callback_data or ""

    def url(self, label: str) -> str:
        return self._button(label).url or ""

    def _button(self, label: str) -> Any:
        assert isinstance(self.markup, InlineKeyboardMarkup), f"нет кнопок: {self.text}"
        for row in self.markup.inline_keyboard:
            for button in row:
                if label in button.text:
                    return button
        raise AssertionError(f"нет кнопки «{label}», есть {self.buttons}")


@dataclass
class FakeSession(BaseSession):
    """Сессия бота без сети."""

    calls: list[TelegramMethod[Any]] = field(default_factory=list)
    messages: dict[tuple[int, int], Screen] = field(default_factory=dict)
    failures: list[Failure] = field(default_factory=list)
    gate: asyncio.Event | None = None  # пока закрыт, отправка висит, как при медленной сети
    waiting: int = 0

    def __post_init__(self) -> None:
        super().__init__()
        self._ids = count(1000)

    async def make_request(
        self, bot: Bot, method: TelegramMethod[Any], timeout: int | None = None
    ) -> Any:
        for failure in list(self.failures):
            error = failure(method)
            if error is not None:
                raise error
        if self.gate is not None and isinstance(method, SendMessage | EditMessageText):
            self.waiting += 1
            await self.gate.wait()
        _check_buttons(getattr(method, "reply_markup", None))
        self.calls.append(method)
        match method:
            case GetMe():
                return BOT_USER
            case SendMessage():
                return self._send(method)
            case EditMessageText():
                return self._edit(method)
            case _:
                return True

    async def close(self) -> None:
        pass

    async def stream_content(
        self,
        url: str,
        headers: dict[str, Any] | None = None,
        timeout: int = 30,
        chunk_size: int = 65536,
        raise_for_status: bool = True,
    ) -> AsyncGenerator[bytes, None]:
        yield b""

    def _send(self, method: SendMessage) -> Message:
        chat_id = cast(int, method.chat_id)
        message_id = next(self._ids)
        assert 0 < len(method.text) <= 4096, "Telegram не примет сообщение такой длины"
        reply = method.reply_parameters
        if reply is not None and not reply.allow_sending_without_reply:
            target = self.messages.get((chat_id, reply.message_id or 0))
            if target is not None and target.deleted:
                raise bad_request(method, "message to be replied not found")
        self.messages[chat_id, message_id] = Screen(
            chat_id,
            message_id,
            method.text,
            method.reply_markup,
            method.message_thread_id,
            None if reply is None else reply.message_id,
        )
        return Message(
            message_id=message_id,
            date=datetime.now(UTC),
            chat=Chat(id=chat_id, type="private" if chat_id > 0 else "supergroup"),
            text=method.text,
        )

    def _edit(self, method: EditMessageText) -> bool:
        screen = self.messages.get((cast(int, method.chat_id), cast(int, method.message_id)))
        if screen is None or screen.deleted:
            raise bad_request(method, "message to edit not found")
        text = cast(str, method.text)
        assert 0 < len(text) <= 4096, "Telegram не примет сообщение такой длины"
        if (screen.text, screen.markup) == (text, method.reply_markup):
            raise bad_request(method, "message is not modified")
        screen.text, screen.markup = text, method.reply_markup
        screen.edits += 1
        return True

    def screens(self, chat_id: int) -> list[Screen]:
        return [screen for screen in self.messages.values() if screen.chat_id == chat_id]

    def last(self, chat_id: int) -> Screen:
        screens = self.screens(chat_id)
        assert screens, f"в чате {chat_id} нет сообщений"
        return screens[-1]

    def of(self, kind: type[TelegramMethod[Any]]) -> list[Any]:
        return [call for call in self.calls if isinstance(call, kind)]

    @property
    def last_popup(self) -> str:
        """Текст последнего всплывающего ответа на нажатие."""
        answers = self.of(AnswerCallbackQuery)
        assert answers, "бот не ответил на нажатие"
        return answers[-1].text or ""

    # Отказы

    def fail_chat(self, chat_id: int, error: Callable[[TelegramMethod[Any]], Exception]) -> None:
        """Все сообщения и правки в этом чате будут падать, пока не вызван `recover`."""
        self.failures.append(
            lambda method: error(method) if getattr(method, "chat_id", None) == chat_id else None
        )

    def fail_once(
        self, kind: type[TelegramMethod[Any]], error: Callable[[TelegramMethod[Any]], Exception]
    ) -> None:
        """Следующий вызов этого вида упадёт один раз."""

        def failure(method: TelegramMethod[Any]) -> Exception | None:
            if not isinstance(method, kind):
                return None
            self.failures.remove(failure)
            return error(method)

        self.failures.append(failure)

    def recover(self) -> None:
        self.failures.clear()


# Сколько места на телефоне у подписи, когда в ряду одна, две или три кнопки. Единица: точка
# экрана шириной 1080, измерено по самой узкой плитке под коротким вопросом
_LABEL_WIDTH = {1: 720, 2: 330, 3: 198}


def label_width(text: str) -> int:
    """Примерная ширина подписи шрифтом Telegram на Android."""
    return sum(
        34 if char in "мшщжюфыМШЩЖЮФЫ"
        else 12 if char in " .,:–-!"
        else 30 if char.isupper()
        else 25 if char.isalnum()
        else 0 if char in "\ufe0f\u200d"
        else 52
        for char in text
    )  # fmt: skip


def _check_buttons(markup: Any) -> None:
    """То, из-за чего Telegram отклонил бы сообщение, и подписи, которые он обрежет."""
    if not isinstance(markup, InlineKeyboardMarkup):
        return
    buttons = [button for row in markup.inline_keyboard for button in row]
    assert len(buttons) <= 100, "слишком много кнопок"
    for row in markup.inline_keyboard:
        for button in row if len(row) > 1 else []:
            assert label_width(button.text) <= _LABEL_WIDTH[len(row)], f"обрежется: {button.text}"
    for button in buttons:
        assert button.text, "у кнопки нет подписи"
        assert len((button.callback_data or "").encode()) <= 64, "callback_data длиннее 64 байт"


def bad_request(method: TelegramMethod[Any], message: str) -> TelegramBadRequest:
    return TelegramBadRequest(method=method, message=f"Bad Request: {message}")


def forbidden(method: TelegramMethod[Any]) -> TelegramForbiddenError:
    return TelegramForbiddenError(method=method, message="Forbidden: bot was blocked by the user")


def too_many(retry_after: int) -> Callable[[TelegramMethod[Any]], TelegramRetryAfter]:
    return lambda method: TelegramRetryAfter(
        method=method, message="Too Many Requests", retry_after=retry_after
    )


def network_down(method: TelegramMethod[Any]) -> TelegramNetworkError:
    return TelegramNetworkError(method=method, message="Request timeout error")
