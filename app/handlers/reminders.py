"""Включение и выключение напоминаний."""

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from app import texts
from app.services.container import Services
from app.services.people import Person
from app.telegram.notices import MuteButton


async def mute(callback: CallbackQuery, services: Services, person: Person) -> None:
    await services.people.set_reminders(person, enabled=False)
    await callback.answer(texts.REMINDERS_OFF, show_alert=True)


async def switch(message: Message, services: Services, person: Person) -> None:
    enabled = not person.reminders_enabled
    await services.people.set_reminders(person, enabled=enabled)
    await message.answer(texts.REMINDERS_ON if enabled else texts.REMINDERS_OFF)


def create_router() -> Router:
    router = Router(name="reminders")
    router.callback_query.register(mute, MuteButton.filter())
    router.message.register(switch, Command("reminders"), F.chat.type == "private")
    return router
