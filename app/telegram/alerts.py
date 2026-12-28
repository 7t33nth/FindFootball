"""Сообщения владельцу о сбоях. Без имён и текстов: только вид ошибки и место в коде."""

import logging
import traceback
from collections.abc import Iterator
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from app import config, texts
from app.telegram.limits import Monotonic

logger = logging.getLogger(__name__)

_PROJECT = Path(__file__).parents[2]


class Alerts:
    def __init__(self, bot: Bot, owner_id: int | None, monotonic: Monotonic) -> None:
        self._bot = bot
        self._owner_id = owner_id
        self._monotonic = monotonic
        self._reported: dict[str, float] = {}

    async def report(self, error: BaseException) -> None:
        """Пишет сбой в журнал, а владельцу сообщает, если об этом месте давно не писали."""
        logger.error("Сбой:\n%s", "\n".join(_trace(error)))
        place = _place(error)
        if self._owner_id is None or not self._is_news(place):
            return
        try:
            await self._bot.send_message(self._owner_id, texts.alert(place))
        except TelegramAPIError as problem:
            logger.warning("Владельцу не написать: %s", type(problem).__name__)

    def _is_news(self, place: str) -> bool:
        now = self._monotonic()
        self._reported = {
            known: at
            for known, at in self._reported.items()
            if now - at < config.ALERT_REPEAT_SECONDS
        }
        if place in self._reported or len(self._reported) >= config.ALERTS_AT_ONCE:
            return False
        self._reported[place] = now
        return True


def _place(error: BaseException) -> str:
    """Вид ошибки и последняя строка нашего кода, через которую она прошла."""
    kind = type(error).__name__
    own = [frame for frame in _frames(error) if frame.startswith("app/")]
    return f"{kind}, {own[-1]}" if own else kind


def _trace(error: BaseException) -> Iterator[str]:
    """Путь ошибки без её текста: в нём могут оказаться имена из запроса к базе."""
    if error.__cause__ is not None:
        yield from _trace(error.__cause__)
    yield type(error).__name__
    yield from (f"  {frame}" for frame in _frames(error))


def _frames(error: BaseException) -> list[str]:
    return [
        f"{_short(frame.filename)}:{frame.lineno}, {frame.name}"
        for frame in traceback.extract_tb(error.__traceback__)
    ]


def _short(filename: str) -> str:
    path = Path(filename)
    return path.relative_to(_PROJECT).as_posix() if path.is_relative_to(_PROJECT) else path.name
