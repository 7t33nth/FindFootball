"""/start и другие общие команды."""

from html import escape

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.filters.callback_data import CallbackData
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app import config, texts
from app.services.container import Services
from app.services.people import Person


class OpenGameButton(CallbackData, prefix="o"):
    game_id: int


async def start(message: Message, bot: Bot, bot_name: str) -> None:
    me = await bot.me()
    await message.answer(
        texts.START.format(name=escape(bot_name or me.first_name), username=me.username)
    )


async def games(message: Message, services: Services, person: Person) -> None:
    upcoming = (await services.games.upcoming(person.id))[: config.GAMES_SHOWN]
    if not upcoming:
        await message.answer(texts.GAMES_EMPTY)
        return
    rows = [
        [
            InlineKeyboardButton(
                text=texts.game_button(game.when, game.place),
                callback_data=OpenGameButton(game_id=game.id).pack(),
            )
        ]
        for game in upcoming
    ]
    await message.answer(texts.GAMES_TITLE, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


async def open_game(
    callback: CallbackQuery, callback_data: OpenGameButton, services: Services, person: Person
) -> None:
    await services.games.open_by_id(callback_data.game_id, person)
    await callback.answer()


def create_router() -> Router:
    router = Router(name="common")
    router.message.register(start, CommandStart(), F.chat.type == "private")
    router.message.register(games, Command("games"), F.chat.type == "private")
    router.callback_query.register(open_game, OpenGameButton.filter())
    return router
