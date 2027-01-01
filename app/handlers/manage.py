"""Панель автора: ссылка на игру, завершение и отмена."""

from aiogram import Bot, F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from app import config, texts
from app.domain.clock import Clock
from app.domain.parsing import clean_text
from app.services.container import Services
from app.services.errors import Refusal
from app.services.people import Person
from app.services.views import GameView
from app.telegram import links
from app.telegram.card import cancel_reason, when
from app.telegram.manage import (
    OWN_REASON,
    CancelButton,
    ManageButton,
    cancel_keyboard,
    manage_keyboard,
    reasons_keyboard,
)
from app.telegram.replies import chat_of, show


class CancelDialog(StatesGroup):
    reason = State()  # автор может написать причину отмены


async def menu(
    callback: CallbackQuery,
    callback_data: ManageButton,
    state: FSMContext,
    services: Services,
    person: Person,
    clock: Clock,
) -> None:
    view = await services.games.managed(callback_data.game_id, person.id)
    await _leave_dialog(state)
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


async def ask_reason(
    callback: CallbackQuery,
    callback_data: ManageButton,
    state: FSMContext,
    services: Services,
    person: Person,
) -> None:
    view = await services.games.managed(callback_data.game_id, person.id)
    text = texts.CANCEL_ASK_REASON.format(when=when(view))
    if chat_of(callback) == callback.from_user.id:
        # В группе бот сообщений не читает, там остаются только кнопки
        await state.set_state(CancelDialog.reason)
        await state.set_data({"game_id": view.id})
        text = f"{text} {texts.CANCEL_WRITE_REASON}"
    await show(callback, text, reasons_keyboard(view.id))


async def read_reason(
    message: Message, state: FSMContext, services: Services, person: Person
) -> None:
    game_id = (await state.get_data())["game_id"]
    try:
        view = await services.games.managed(game_id, person.id)
    except Refusal:
        await state.clear()
        raise
    reason = clean_text(message.text or "", config.MAX_REASON_LENGTH)
    if reason is None:
        text = texts.too_long(config.MAX_REASON_LENGTH)
        await message.answer(text, reply_markup=reasons_keyboard(game_id))
        return
    await state.update_data(reason=reason)
    await _ask_sure(message, view, OWN_REASON, reason)


async def cancel(
    callback: CallbackQuery,
    callback_data: CancelButton,
    state: FSMContext,
    services: Services,
    person: Person,
) -> None:
    game_id, code = callback_data.game_id, callback_data.reason
    reason = texts.CANCEL_REASONS.get(code)
    if code == OWN_REASON:
        data = await state.get_data()
        if data.get("game_id") != game_id or "reason" not in data:
            await callback.answer(texts.OLD_QUESTION)
            return
        reason = data["reason"]
    if not callback_data.sure:
        view = await services.games.managed(game_id, person.id)
        await _ask_sure(callback, view, code, reason)
        return
    await services.games.cancel(game_id, person.id, reason)
    await _leave_dialog(state)
    await show(callback, texts.CANCELLED_BY_AUTHOR)


async def _ask_sure(
    event: Message | CallbackQuery, view: GameView, code: str, reason: str | None
) -> None:
    text = texts.CANCEL_QUESTION.format(when=when(view))
    if reason is not None:
        text += f"\n{cancel_reason(reason)}"
    await show(event, text, cancel_keyboard(view.id, code))


async def _leave_dialog(state: FSMContext) -> None:
    """Дальше сообщения автора уже не причина отмены. Чужой диалог не трогаем."""
    if await state.get_state() == CancelDialog.reason.state:
        await state.clear()


async def finish(
    callback: CallbackQuery, callback_data: ManageButton, services: Services, person: Person
) -> None:
    await services.games.finish(callback_data.game_id, person.id)
    await show(callback, texts.FINISHED_BY_AUTHOR)


def create_router() -> Router:
    router = Router(name="manage")
    router.callback_query.register(menu, ManageButton.filter(F.action == "menu"))
    router.callback_query.register(link, ManageButton.filter(F.action == "link"))
    router.callback_query.register(search, ManageButton.filter(F.action == "search"))
    router.callback_query.register(ask_reason, ManageButton.filter(F.action == "cancel"))
    router.callback_query.register(cancel, CancelButton.filter())
    router.callback_query.register(finish, ManageButton.filter(F.action == "finish"))
    router.message.register(
        read_reason,
        StateFilter(CancelDialog.reason),
        F.chat.type == "private",
        F.text,
        ~F.text.startswith("/"),
    )
    return router
