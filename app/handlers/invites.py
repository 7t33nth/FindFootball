"""Приглашение другого чата на игру."""

from aiogram import Bot, F, Router
from aiogram.filters import CommandObject, CommandStart
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove

from app import texts
from app.services.container import Services
from app.services.invites import InviteOutcome
from app.services.people import Person
from app.services.views import GameView
from app.telegram import card, links
from app.telegram.card import CardButton, when
from app.telegram.manage import ManageButton
from app.telegram.notices import InviteButton
from app.telegram.replies import chat_of, choose_chat_keyboard, show


async def invite_button(
    callback: CallbackQuery,
    callback_data: CardButton | ManageButton,
    bot: Bot,
    services: Services,
    person: Person,
) -> None:
    """Из группы открывает личку, в личке сразу предлагает выбрать чат."""
    chat_id = chat_of(callback)
    view = await services.games.visible(callback_data.game_id, person.id, chat_id)
    if chat_id != callback.from_user.id:
        await callback.answer(url=await links.bot_link(bot, links.INVITE + view.code))
        return
    await callback.answer()
    await _offer_chats(bot, callback.from_user.id, view)


async def invite_from_link(
    message: Message, command: CommandObject, bot: Bot, services: Services
) -> None:
    view = await services.games.find((command.args or "").removeprefix(links.INVITE))
    await _offer_chats(bot, message.chat.id, view)


async def _offer_chats(bot: Bot, chat_id: int, view: GameView) -> None:
    await bot.send_message(
        chat_id,
        texts.INVITE_CHOOSE.format(when=when(view)),
        reply_markup=choose_chat_keyboard(view.id),
    )


async def chat_chosen(message: Message, services: Services, person: Person) -> None:
    assert message.chat_shared is not None
    shared = message.chat_shared
    chat = await services.people.remember_chat(shared.chat_id, shared.title or "")
    result = await services.invites.invite(shared.request_id, person.id, chat.id)
    text = (
        texts.INVITE_PUBLISHED if result.outcome is InviteOutcome.PUBLISHED else texts.INVITE_ASKED
    )
    await message.answer(
        text.format(chat=texts.text(result.chat_title)), reply_markup=ReplyKeyboardRemove()
    )


async def answer_invite(
    callback: CallbackQuery, callback_data: InviteButton, services: Services, person: Person
) -> None:
    title = await services.invites.answer(
        callback_data.post_id, person.id, approve=callback_data.approve
    )
    text = texts.INVITE_APPROVED if callback_data.approve else texts.INVITE_REJECTED
    await show(callback, text.format(chat=texts.text(title)))


def create_router() -> Router:
    router = Router(name="invites")
    in_private = F.chat.type == "private"
    router.callback_query.register(invite_button, CardButton.filter(F.action == card.INVITE))
    router.callback_query.register(invite_button, ManageButton.filter(F.action == "invite"))
    router.callback_query.register(answer_invite, InviteButton.filter())
    router.message.register(
        invite_from_link,
        CommandStart(deep_link=True, magic=F.args.startswith(links.INVITE)),
        in_private,
    )
    router.message.register(chat_chosen, in_private, F.chat_shared.request_id > 0)
    return router
