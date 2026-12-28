"""Кнопки карточки и ссылка на игру."""

from aiogram import F, Router
from aiogram.filters import CommandObject, CommandStart
from aiogram.types import CallbackQuery, Message

from app import texts
from app.services.container import Services
from app.services.people import Person
from app.services.signups import Press
from app.telegram import card, links
from app.telegram.card import CardButton
from app.telegram.replies import chat_of

SIGNUP_ACTIONS = (
    card.JOIN,
    card.QUEUE,
    card.DECLINE,
    card.CONFIRM,
    card.ADD_GUEST,
    card.REMOVE_GUEST,
)


async def signup_button(
    callback: CallbackQuery, callback_data: CardButton, services: Services, person: Person
) -> None:
    press = Press(
        game_id=callback_data.game_id,
        version=callback_data.version,
        user_id=person.id,
        telegram_chat_id=chat_of(callback),
    )
    signups = services.signups
    act = {
        card.JOIN: signups.join,
        card.QUEUE: signups.join_queue,
        card.DECLINE: signups.decline,
        card.CONFIRM: signups.confirm,
        card.ADD_GUEST: signups.add_guest,
        card.REMOVE_GUEST: signups.remove_guest,
    }[callback_data.action]
    await callback.answer(texts.reply(await act(press)))


async def game_from_link(
    message: Message, command: CommandObject, services: Services, person: Person
) -> None:
    code = (command.args or "").removeprefix(links.GAME)
    await services.games.open_in_private(code, person)


def create_router() -> Router:
    router = Router(name="card")
    router.callback_query.register(signup_button, CardButton.filter(F.action.in_(SIGNUP_ACTIONS)))
    router.message.register(
        game_from_link,
        CommandStart(deep_link=True, magic=F.args.startswith(links.GAME)),
        F.chat.type == "private",
    )
    return router
