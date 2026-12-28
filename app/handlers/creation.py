"""Создание игры: /game."""

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from app import texts
from app.services.people import ChatInfo
from app.telegram.links import bot_link, create_payload
from app.telegram.middlewares import GROUPS


async def game_from_anonymous(message: Message) -> None:
    await message.reply(texts.GAME_ANONYMOUS)


async def game_in_group(message: Message, bot: Bot, chat_info: ChatInfo) -> None:
    thread_id = message.message_thread_id if message.is_topic_message else None
    link = await bot_link(bot, create_payload(chat_info.code, thread_id))
    button = InlineKeyboardButton(text=texts.GAME_IN_GROUP_BUTTON, url=link)
    await message.reply(
        texts.GAME_IN_GROUP, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button]])
    )


def create_router() -> Router:
    router = Router(name="creation")
    in_group = F.chat.type.in_(GROUPS)
    router.message.register(game_from_anonymous, Command("game"), in_group, F.sender_chat)
    router.message.register(game_in_group, Command("game"), in_group)
    return router
