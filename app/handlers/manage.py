"""Панель автора: ссылка на игру и отмена."""

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery

from app import texts
from app.domain.clock import Clock
from app.services.container import Services
from app.services.people import Person
from app.telegram import links
from app.telegram.card import when
from app.telegram.manage import ManageButton, cancel_keyboard, manage_keyboard
from app.telegram.replies import show


async def menu(
    callback: CallbackQuery,
    callback_data: ManageButton,
    services: Services,
    person: Person,
    clock: Clock,
) -> None:
    view = await services.games.managed(callback_data.game_id, person.id)
    title = texts.MANAGE_TITLE.format(when=when(view))
    await show(callback, title, manage_keyboard(view, clock.now()))


async def link(
    callback: CallbackQuery,
    callback_data: ManageButton,
    bot: Bot,
    services: Services,
    person: Person,
    clock: Clock,
) -> None:
    view = await services.games.managed(callback_data.game_id, person.id)
    url = await links.bot_link(bot, links.GAME + view.code)
    await show(callback, texts.GAME_LINK.format(link=url), manage_keyboard(view, clock.now()))


async def search(
    callback: CallbackQuery,
    callback_data: ManageButton,
    services: Services,
    person: Person,
    clock: Clock,
) -> None:
    await services.booking.start_search(callback_data.game_id, person.id)
    view = await services.games.managed(callback_data.game_id, person.id)
    await show(callback, texts.SEARCH_STARTED, manage_keyboard(view, clock.now()))


async def ask_cancel(
    callback: CallbackQuery, callback_data: ManageButton, services: Services, person: Person
) -> None:
    view = await services.games.managed(callback_data.game_id, person.id)
    await show(callback, texts.CANCEL_QUESTION.format(when=when(view)), cancel_keyboard(view.id))


async def cancel(
    callback: CallbackQuery, callback_data: ManageButton, services: Services, person: Person
) -> None:
    await services.games.cancel(callback_data.game_id, person.id)
    await show(callback, texts.CANCELLED_BY_AUTHOR)


async def finish(
    callback: CallbackQuery, callback_data: ManageButton, services: Services, person: Person
) -> None:
    await services.attendance.finish(callback_data.game_id, person.id)
    await show(callback, texts.FINISHED_BY_AUTHOR)


def create_router() -> Router:
    router = Router(name="manage")
    router.callback_query.register(menu, ManageButton.filter(F.action == "menu"))
    router.callback_query.register(link, ManageButton.filter(F.action == "link"))
    router.callback_query.register(search, ManageButton.filter(F.action == "search"))
    router.callback_query.register(ask_cancel, ManageButton.filter(F.action == "cancel"))
    router.callback_query.register(cancel, ManageButton.filter(F.action == "cancel_yes"))
    router.callback_query.register(finish, ManageButton.filter(F.action == "finish"))
    return router
