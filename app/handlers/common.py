"""Служебные команды и события чата."""

from html import escape

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import (
    IS_MEMBER,
    IS_NOT_MEMBER,
    ChatMemberUpdatedFilter,
    Command,
    CommandStart,
    or_f,
)
from aiogram.filters.callback_data import CallbackData
from aiogram.types import (
    BotCommand,
    BotCommandScopeAllGroupChats,
    BotCommandScopeAllPrivateChats,
    CallbackQuery,
    ChatMemberUpdated,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from app import config, texts
from app.services.container import Services
from app.services.people import Person
from app.telegram.links import bot_link
from app.telegram.middlewares import GROUPS
from app.telegram.replies import show

PRIVATE_COMMANDS = ("games", "reminders", "privacy", "delete_me")


class OpenGameButton(CallbackData, prefix="o"):
    game_id: int


class DeleteButton(CallbackData, prefix="x"):
    sure: bool


async def start(message: Message, bot: Bot, bot_name: str) -> None:
    me = await bot.me()
    await message.answer(
        texts.START.format(name=escape(bot_name or me.first_name), username=me.username)
    )


async def greet(message: Message, bot: Bot) -> None:
    await message.answer(texts.GREETING.format(username=(await bot.me()).username))


async def show_help(message: Message, bot: Bot) -> None:
    await message.answer(texts.HELP.format(username=(await bot.me()).username))


async def privacy(message: Message) -> None:
    await message.answer(texts.PRIVACY)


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


async def ask_delete(message: Message) -> None:
    def button(text: str, sure: bool) -> InlineKeyboardButton:
        return InlineKeyboardButton(text=text, callback_data=DeleteButton(sure=sure).pack())

    await message.answer(
        texts.DELETE_QUESTION,
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[button(texts.DELETE_YES, True), button(texts.DELETE_NO, False)]]
        ),
    )


async def delete_me(
    callback: CallbackQuery, callback_data: DeleteButton, services: Services, person: Person
) -> None:
    if callback_data.sure:
        await services.privacy.forget(person)
    await show(callback, texts.DELETED if callback_data.sure else texts.NOT_DELETED)


async def send_to_private(message: Message, bot: Bot) -> None:
    """Личные вещи в группе не показываем."""
    command = (message.text or "").removeprefix("/").split(maxsplit=1)[0].split("@")[0]
    button = InlineKeyboardButton(text=texts.OPEN_PRIVATE, url=await bot_link(bot, command))
    await message.reply(
        texts.IN_PRIVATE, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button]])
    )


async def unknown(message: Message) -> None:
    await message.answer(texts.UNKNOWN)


async def added_to_group(event: ChatMemberUpdated, bot: Bot, services: Services) -> None:
    await services.people.remember_chat(event.chat.id, event.chat.title or "")
    try:
        await event.answer(texts.GREETING.format(username=(await bot.me()).username))
    except TelegramAPIError:
        # В чате может быть запрещено писать. Это не мешает работать, когда разрешат
        return


async def removed_from_chat(event: ChatMemberUpdated, services: Services) -> None:
    """Бота убрали из группы или заблокировали в личке."""
    await services.people.lost_chat(event.chat.id)


async def became_supergroup(message: Message, services: Services) -> None:
    assert message.migrate_to_chat_id is not None
    await services.people.migrate_chat(message.chat.id, message.migrate_to_chat_id)


async def set_commands(bot: Bot) -> None:
    for commands, scope in (
        (texts.COMMANDS_PRIVATE, BotCommandScopeAllPrivateChats()),
        (texts.COMMANDS_GROUP, BotCommandScopeAllGroupChats()),
    ):
        await bot.set_my_commands(
            [BotCommand(command=name, description=text) for name, text in commands.items()],
            scope=scope,
        )


def create_router() -> Router:
    router = Router(name="common")
    in_group, in_private = F.chat.type.in_(GROUPS), F.chat.type == "private"

    # /start с названием команды приходит из группы по кнопке «Открыть личку»
    for name, handler in (("games", games), ("privacy", privacy), ("delete_me", ask_delete)):
        from_group = CommandStart(deep_link=True, magic=F.args == name)
        router.message.register(handler, in_private, or_f(Command(name), from_group))
    router.message.register(start, CommandStart(), in_private)
    router.message.register(greet, CommandStart(), in_group)
    router.message.register(show_help, Command("help"))
    router.message.register(send_to_private, Command(*PRIVATE_COMMANDS), in_group)
    router.callback_query.register(open_game, OpenGameButton.filter())
    router.callback_query.register(delete_me, DeleteButton.filter())

    router.my_chat_member.register(
        added_to_group, ChatMemberUpdatedFilter(IS_NOT_MEMBER >> IS_MEMBER), in_group
    )
    router.my_chat_member.register(
        removed_from_chat, ChatMemberUpdatedFilter(IS_MEMBER >> IS_NOT_MEMBER)
    )
    router.message.register(became_supergroup, F.migrate_to_chat_id)
    router.message.register(unknown, in_private, F.text)
    return router
