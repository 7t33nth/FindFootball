"""Отправка уведомлений из очереди."""

import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramMigrateToChat,
)
from aiogram.types import ReplyParameters

from app.services.outbox import Delivery, OutboxService
from app.services.people import PeopleService
from app.telegram.alerts import Alerts
from app.telegram.notices import notice

logger = logging.getLogger(__name__)


class OutboxWorker:
    def __init__(
        self, bot: Bot, outbox: OutboxService, people: PeopleService, alerts: Alerts
    ) -> None:
        self._bot = bot
        self._outbox = outbox
        self._people = people
        self._alerts = alerts
        self._stopping = False

    def stop(self) -> None:
        """Новых сообщений не брать, начатые закончить."""
        self._stopping = True

    async def deliver_due(self) -> int:
        """Отправляет всё, чему пришло время. Возвращает число сообщений."""
        total = 0
        while not self._stopping and (deliveries := await self._outbox.claim()):
            await asyncio.gather(*(self._deliver(delivery) for delivery in deliveries))
            total += len(deliveries)
        return total

    async def _deliver(self, delivery: Delivery) -> None:
        try:
            text, keyboard = notice(delivery)
            await self._bot.send_message(
                delivery.telegram_chat_id,
                text,
                message_thread_id=delivery.thread_id,
                reply_parameters=_reply_to(delivery),
                reply_markup=keyboard,
            )
        except TelegramForbiddenError:
            await self._outbox.blocked(delivery)
        except TelegramMigrateToChat as error:
            await self._people.migrate_chat(delivery.telegram_chat_id, error.migrate_to_chat_id)
            await self._outbox.retry(delivery.ids)
        except TelegramBadRequest as error:
            logger.warning("Уведомление %s отклонено: %s", delivery.kind, error.message)
            await self._outbox.failed(delivery.ids)
        except TelegramAPIError as error:
            logger.warning("Уведомление %s отложено: %s", delivery.kind, type(error).__name__)
            await self._outbox.retry(delivery.ids)
        except Exception as error:
            await self._alerts.report(error)
            await self._outbox.retry(delivery.ids)
        else:
            await self._outbox.sent(delivery.ids)


def _reply_to(delivery: Delivery) -> ReplyParameters | None:
    """Ответ на карточку. Если её удалили, сообщение всё равно уйдёт."""
    if delivery.reply_to is None:
        return None
    return ReplyParameters(message_id=delivery.reply_to, allow_sending_without_reply=True)
