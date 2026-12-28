"""/start и другие общие команды."""

from html import escape

from aiogram import Bot, F, Router
from aiogram.filters import CommandStart
from aiogram.types import Message

from app import texts


async def start(message: Message, bot: Bot, bot_name: str) -> None:
    me = await bot.me()
    await message.answer(
        texts.START.format(name=escape(bot_name or me.first_name), username=me.username)
    )


def create_router() -> Router:
    router = Router(name="common")
    router.message.register(start, CommandStart(), F.chat.type == "private")
    return router
