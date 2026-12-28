"""/start и другие общие команды."""

from html import escape

from aiogram import Bot, F, Router
from aiogram.filters import CommandStart
from aiogram.types import Message

from app import texts
from app.services.container import Services
from app.services.people import Person


async def start(
    message: Message, bot: Bot, services: Services, person: Person, bot_name: str
) -> None:
    await services.people.set_can_dm(person.telegram_id, can_dm=True)
    me = await bot.me()
    await message.answer(
        texts.START.format(name=escape(bot_name or me.first_name), username=me.username)
    )


def create_router() -> Router:
    router = Router(name="common")
    router.message.register(start, CommandStart(), F.chat.type == "private")
    return router
