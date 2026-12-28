"""Отправка и обновление карточек.

Карточка правится не чаще раза в несколько секунд. Изменения за это время склеиваются:
перед отправкой берётся самое свежее состояние. Если игра изменилась, пока правка была
в пути, карточка остаётся в очереди и обновится ещё раз, поэтому последнее состояние
доходит всегда.
"""

import asyncio
import logging
import time

from aiogram import Bot
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramMigrateToChat,
    TelegramRetryAfter,
)

from app import config
from app.services.cards import Card, CardService
from app.services.people import PeopleService
from app.telegram.alerts import Alerts
from app.telegram.card import card_keyboard, card_text
from app.telegram.limits import Monotonic, Pause

logger = logging.getLogger(__name__)


class CardUpdater:
    def __init__(
        self,
        bot: Bot,
        cards: CardService,
        people: PeopleService,
        alerts: Alerts,
        monotonic: Monotonic = time.monotonic,
        pause: Pause = asyncio.sleep,
    ) -> None:
        self._bot = bot
        self._cards = cards
        self._people = people
        self._alerts = alerts
        self._monotonic = monotonic
        self._pause = pause
        self._not_before: dict[int, float] = {}
        self._tasks: dict[int, asyncio.Task[None]] = {}

    async def start_updates(self, on_done: asyncio.Event) -> None:
        """Запускает обновление каждой отставшей карточки, которая ещё не обновляется.

        Чаты не ждут друг друга. Когда карточка готова, `on_done` просит проверить очередь снова.
        """
        for post_id in await self._cards.outdated():
            if post_id in self._tasks:
                continue
            task = asyncio.create_task(self._update(post_id))
            self._tasks[post_id] = task

            def finished(_: asyncio.Task[None], post_id: int = post_id) -> None:
                del self._tasks[post_id]
                on_done.set()

            task.add_done_callback(finished)

    async def update_all(self) -> int:
        """Один проход по всем отставшим карточкам. Возвращает, сколько их было."""
        outdated = await self._cards.outdated()
        await asyncio.gather(*(self._update(post_id) for post_id in outdated))
        return len(outdated)

    async def finish(self) -> None:
        """Дожидается правок, которые уже начаты."""
        await asyncio.gather(*self._tasks.values(), return_exceptions=True)

    async def _update(self, post_id: int) -> None:
        delay = self._not_before.pop(post_id, 0) - self._monotonic()
        if delay > 0:
            await self._pause(delay)
        next_try = config.CARD_EDIT_INTERVAL
        try:
            card = await self._cards.load(post_id)
            if card is not None:
                await self._show(card)
        except TelegramRetryAfter as error:
            next_try = float(error.retry_after)
        except TelegramMigrateToChat as error:
            await self._people.migrate_chat(_chat_id(error), error.migrate_to_chat_id)
        except TelegramAPIError as error:
            next_try = config.TICK_SECONDS
            logger.warning("Карточка %s не обновлена: %s", post_id, type(error).__name__)
        except Exception as error:
            next_try = config.TICK_SECONDS
            await self._alerts.report(error)
        self._not_before[post_id] = self._monotonic() + next_try

    async def _show(self, card: Card) -> None:
        text = card_text(card.view)
        keyboard = card_keyboard(card.view, card.viewer_id)
        message_id = card.message_id
        try:
            if message_id is None:
                message = await self._bot.send_message(
                    card.telegram_chat_id,
                    text,
                    message_thread_id=card.thread_id,
                    reply_markup=keyboard,
                )
                message_id = message.message_id
            else:
                await self._bot.edit_message_text(
                    text,
                    chat_id=card.telegram_chat_id,
                    message_id=message_id,
                    reply_markup=keyboard,
                )
        except TelegramForbiddenError:
            await self._people.lost_chat(card.telegram_chat_id)
            return
        except TelegramBadRequest as error:
            # Карточка уже такая или её удалили вручную: повтор ничего не изменит
            if "not modified" not in error.message:
                logger.info("Карточка %s недоступна: %s", card.post_id, error.message)
        await self._cards.shown(card, message_id)


def _chat_id(error: TelegramMigrateToChat) -> int:
    chat_id = getattr(error.method, "chat_id", None)
    assert isinstance(chat_id, int)
    return chat_id
