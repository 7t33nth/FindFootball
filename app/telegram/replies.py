"""Ответы, одинаковые для нажатия кнопки и для сообщения."""

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardMarkup,
    KeyboardButton,
    KeyboardButtonRequestChat,
    Location,
    Message,
    ReplyKeyboardMarkup,
)

from app import texts
from app.services.people import Person
from app.services.signups import Press
from app.telegram.card import CardButton

CREATE_REQUEST = -1  # остальные запросы чата носят номер игры, на которую его зовут


def chat_of(callback: CallbackQuery) -> int:
    """Чат, в котором нажали кнопку."""
    return callback.from_user.id if callback.message is None else callback.message.chat.id


def press_of(callback: CallbackQuery, data: CardButton, person: Person) -> Press:
    return Press(
        game_id=data.game_id,
        version=data.version,
        user_id=person.id,
        telegram_chat_id=chat_of(callback),
    )


async def show(
    event: Message | CallbackQuery,
    text: str,
    keyboard: InlineKeyboardMarkup | None = None,
    popup: str | None = None,
) -> None:
    """После нажатия меняет то же сообщение, на текст отвечает новым."""
    if isinstance(event, Message):
        await event.answer(text, reply_markup=keyboard)
        return
    await event.answer(popup)
    if isinstance(event.message, Message):
        try:
            await event.message.edit_text(text, reply_markup=keyboard)
            return
        except TelegramBadRequest as error:
            if "not modified" in error.message:
                return
    assert event.bot is not None
    await event.bot.send_message(event.from_user.id, text, reply_markup=keyboard)


def location_text(location: Location) -> str:
    """Геопозиция в том же виде, в каком координаты пишут текстом."""
    return f"{location.latitude:.6f},{location.longitude:.6f}"


def choose_chat_keyboard(request_id: int) -> ReplyKeyboardMarkup:
    """Системная кнопка, которая показывает только группы, где есть и человек, и бот."""
    request = KeyboardButtonRequestChat(
        request_id=request_id, chat_is_channel=False, bot_is_member=True, request_title=True
    )
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=texts.CHOOSE_CHAT_BUTTON, request_chat=request)],
            [KeyboardButton(text=texts.BACK)],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )
