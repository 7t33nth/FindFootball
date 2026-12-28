"""Сборка бота из частей. Одинакова для настоящего запуска и для тестов."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import SimpleEventIsolation
from aiogram.types import TelegramObject

from app.db.session import Sessions
from app.domain.clock import Clock
from app.handlers import (
    attendance,
    booking,
    card,
    common,
    creation,
    errors,
    invites,
    manage,
    reminders,
    stats,
)
from app.services.container import Services, build_services
from app.telegram.alerts import Alerts
from app.telegram.background import Background
from app.telegram.cards import CardUpdater
from app.telegram.limits import LimitMiddleware, Monotonic, Pause, RateLimiter
from app.telegram.middlewares import PeopleMiddleware
from app.telegram.outbox import OutboxWorker
from app.telegram.storage import DialogStorage

# Порядок важен: последний модуль отвечает на всё, что не узнали остальные
_MODULES = (
    errors,
    card,
    booking,
    creation,
    invites,
    manage,
    attendance,
    stats,
    reminders,
    common,
)


@dataclass(frozen=True, slots=True)
class Application:
    bot: Bot
    dispatcher: Dispatcher
    services: Services
    cards: CardUpdater
    outbox: OutboxWorker
    background: Background


def build_application(
    bot: Bot,
    sessions: Sessions,
    clock: Clock,
    *,
    bot_name: str = "",
    owner_id: int | None = None,
    alive: Callable[[], None] = lambda: None,
    monotonic: Monotonic = time.monotonic,
    pause: Pause = asyncio.sleep,
) -> Application:
    services = build_services(sessions, clock)
    bot.session.middleware(LimitMiddleware(RateLimiter(), monotonic, pause))
    alerts = Alerts(bot, owner_id, monotonic)
    updater = CardUpdater(bot, services.cards, services.people, alerts, monotonic, pause)
    outbox = OutboxWorker(bot, services.outbox, services.people, alerts)
    background = Background(services.timekeeper, updater, outbox, alerts, alive)

    dispatcher = Dispatcher(
        storage=DialogStorage(sessions, clock),
        # Два быстрых нажатия одного человека обрабатываются по очереди
        events_isolation=SimpleEventIsolation(),
        services=services,
        clock=clock,
        bot_name=bot_name,
        alerts=alerts,
    )
    for module in _MODULES:
        dispatcher.include_router(module.create_router())
    people = PeopleMiddleware()
    dispatcher.message.middleware(people)
    dispatcher.callback_query.middleware(people)

    @dispatcher.update.outer_middleware
    async def wake_background(
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        try:
            return await handler(event, data)
        finally:
            background.wake()

    return Application(bot, dispatcher, services, updater, outbox, background)
