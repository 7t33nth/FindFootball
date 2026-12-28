"""Ответы на отказы и сбои."""

import logging

from aiogram import Router
from aiogram.filters import ExceptionTypeFilter
from aiogram.types import ErrorEvent, Update

from app import texts
from app.services.errors import Refusal

logger = logging.getLogger(__name__)


async def refused(event: ErrorEvent) -> None:
    """Действие невозможно по правилам: объясняем почему."""
    assert isinstance(event.exception, Refusal)
    await _tell(event.update, texts.REFUSALS[event.exception.reason])


async def failed(event: ErrorEvent) -> None:
    """Неожиданная ошибка. В журнал попадает только её место, без текста сообщения."""
    logger.error("Ошибка обработчика", exc_info=event.exception)
    await _tell(event.update, texts.FAILURE)


async def _tell(update: Update, text: str) -> None:
    if update.callback_query is not None:
        await update.callback_query.answer(text, show_alert=len(text) > 60)
    elif update.message is not None:
        await update.message.answer(text)


def create_router() -> Router:
    router = Router(name="errors")
    router.errors.register(refused, ExceptionTypeFilter(Refusal))
    router.errors.register(failed)
    return router
