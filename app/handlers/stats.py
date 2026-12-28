"""/stats и /globalstats."""

from collections.abc import Sequence

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.filters.callback_data import CallbackData
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app import config, texts
from app.services.container import Services
from app.services.people import ChatInfo, Person
from app.services.stats import StatsLine
from app.telegram.fitting import fit, length
from app.telegram.middlewares import GROUPS
from app.telegram.replies import show


class VisibilityButton(CallbackData, prefix="v"):
    """Действует на того, кто нажал."""


async def chat_stats(message: Message, services: Services, chat_info: ChatInfo) -> None:
    lines = await services.stats.of_chat(chat_info.id)
    await message.answer(_table(texts.STATS_CHAT, lines))


async def own_stats(message: Message, services: Services, person: Person) -> None:
    line = await services.stats.of_person(person.id)
    await message.answer(
        texts.STATS_EMPTY if line is None else texts.STATS_OWN.format(score=texts.score(line))
    )


async def global_stats(message: Message, services: Services) -> None:
    await message.answer(
        _table(texts.STATS_EVERYWHERE, await services.stats.everywhere()),
        reply_markup=_visibility_keyboard(),
    )


async def switch_visibility(callback: CallbackQuery, services: Services, person: Person) -> None:
    is_visible = await services.stats.switch_visibility(person.id)
    table = _table(texts.STATS_EVERYWHERE, await services.stats.everywhere())
    popup = texts.STATS_VISIBLE if is_visible else texts.STATS_HIDDEN
    await show(callback, table, _visibility_keyboard(), popup)


def _table(title: str, lines: Sequence[StatsLine]) -> str:
    if not lines:
        return texts.STATS_EMPTY
    head = f"{title}\n\n"
    rows = [f"{number}. {texts.stats_line(line)}" for number, line in enumerate(lines, start=1)]
    return head + fit(rows, config.MESSAGE_LIMIT - length(head))


def _visibility_keyboard() -> InlineKeyboardMarkup:
    button = InlineKeyboardButton(
        text=texts.STATS_VISIBILITY, callback_data=VisibilityButton().pack()
    )
    return InlineKeyboardMarkup(inline_keyboard=[[button]])


def create_router() -> Router:
    router = Router(name="stats")
    router.message.register(chat_stats, Command("stats"), F.chat.type.in_(GROUPS))
    router.message.register(own_stats, Command("stats"), F.chat.type == "private")
    router.message.register(global_stats, Command("globalstats"))
    router.callback_query.register(switch_visibility, VisibilityButton.filter())
    return router
