"""Лимиты Telegram: сколько и как часто можно писать."""

import asyncio
import time
from collections import Counter, deque
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import Bot
from aiogram.client.session.middlewares.base import (
    BaseRequestMiddleware,
    NextRequestMiddlewareType,
)
from aiogram.exceptions import TelegramRetryAfter
from aiogram.methods import EditMessageText, SendMessage, TelegramMethod

from app import config

type Pause = Callable[[float], Awaitable[None]]
type Monotonic = Callable[[], float]


class RateLimiter:
    """Раздаёт сообщениям время отправки так, чтобы ни один лимит не был превышен."""

    def __init__(self) -> None:
        self._chats: dict[int, deque[float]] = {}
        self._paused: dict[int, float] = {}
        self._per_second: Counter[int] = Counter()

    def reserve(self, chat_id: int, now: float) -> float:
        """Ближайшее время, когда в этот чат можно написать. Место сразу считается занятым."""
        self._forget_old(now)
        sent = self._chats.setdefault(chat_id, deque(maxlen=config.GROUP_PER_MINUTE))
        slot = max(now, self._paused.get(chat_id, now))
        if sent:
            slot = max(slot, sent[-1] + config.CHAT_INTERVAL)
        if chat_id < 0 and len(sent) == config.GROUP_PER_MINUTE:
            slot = max(slot, sent[0] + 60)
        # Любая секунда задевает не больше двух соседних целых секунд, поэтому в каждой
        # из них разрешена только половина общего лимита
        while self._per_second[int(slot)] >= config.TOTAL_PER_SECOND // 2:
            slot = float(int(slot) + 1)
        self._per_second[int(slot)] += 1
        sent.append(slot)
        return slot

    def pause(self, chat_id: int, until: float) -> None:
        """Telegram попросил подождать с этим чатом."""
        self._paused[chat_id] = until

    def _forget_old(self, now: float) -> None:
        if len(self._per_second) > 120:
            self._per_second = Counter(
                {second: used for second, used in self._per_second.items() if second >= now - 1}
            )
            self._chats = {
                chat_id: sent for chat_id, sent in self._chats.items() if sent[-1] > now - 60
            }
            self._paused = {
                chat_id: until for chat_id, until in self._paused.items() if until > now
            }


class LimitMiddleware(BaseRequestMiddleware):
    """Задерживает сообщения и правки до разрешённого времени, а на 429 ждёт и повторяет."""

    def __init__(
        self,
        limiter: RateLimiter,
        monotonic: Monotonic = time.monotonic,
        pause: Pause = asyncio.sleep,
    ) -> None:
        self._limiter = limiter
        self._monotonic = monotonic
        self._pause = pause

    async def __call__(
        self,
        make_request: NextRequestMiddlewareType[Any],
        bot: Bot,
        method: TelegramMethod[Any],
    ) -> Any:
        if not isinstance(method, SendMessage | EditMessageText) or not isinstance(
            method.chat_id, int
        ):
            return await make_request(bot, method)
        for attempt in range(1, config.RETRY_AFTER_ATTEMPTS + 1):
            now = self._monotonic()
            slot = self._limiter.reserve(method.chat_id, now)
            if slot > now:
                await self._pause(slot - now)
            try:
                return await make_request(bot, method)
            except TelegramRetryAfter as error:
                too_long = error.retry_after > config.RETRY_AFTER_MAX_WAIT
                if too_long or attempt == config.RETRY_AFTER_ATTEMPTS:
                    raise
                self._limiter.pause(method.chat_id, self._monotonic() + error.retry_after)
        raise AssertionError("недостижимо")
