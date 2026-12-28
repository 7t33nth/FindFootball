"""Сборка бота из частей. Одинакова для настоящего запуска и для тестов."""

from dataclasses import dataclass

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import SimpleEventIsolation

from app.db.session import Sessions
from app.domain.clock import Clock
from app.handlers import common, creation
from app.services.container import Services, build_services
from app.telegram.middlewares import PeopleMiddleware
from app.telegram.storage import DialogStorage


@dataclass(frozen=True, slots=True)
class Application:
    bot: Bot
    dispatcher: Dispatcher
    services: Services


def build_application(
    bot: Bot, sessions: Sessions, clock: Clock, bot_name: str = ""
) -> Application:
    services = build_services(sessions, clock)
    dispatcher = Dispatcher(
        storage=DialogStorage(sessions, clock),
        # Два быстрых нажатия одного человека обрабатываются по очереди
        events_isolation=SimpleEventIsolation(),
        services=services,
        bot_name=bot_name,
    )
    dispatcher.include_routers(creation.create_router(), common.create_router())
    people = PeopleMiddleware()
    dispatcher.message.middleware(people)
    dispatcher.callback_query.middleware(people)
    return Application(bot, dispatcher, services)
