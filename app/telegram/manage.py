"""Панель автора в личке."""

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app import texts


class ManageButton(CallbackData, prefix="m"):
    action: str
    game_id: int


def manage_keyboard(game_id: int) -> InlineKeyboardMarkup:
    def button(text: str, action: str) -> InlineKeyboardButton:
        data = ManageButton(action=action, game_id=game_id)
        return InlineKeyboardButton(text=text, callback_data=data.pack())

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [button(texts.MANAGE_EDIT, "edit"), button(texts.MANAGE_LINK, "link")],
            [button(texts.MANAGE_INVITE, "invite")],
            [button(texts.MANAGE_CANCEL, "cancel")],
        ]
    )


def cancel_keyboard(game_id: int) -> InlineKeyboardMarkup:
    yes = ManageButton(action="cancel_yes", game_id=game_id).pack()
    no = ManageButton(action="menu", game_id=game_id).pack()
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=texts.CANCEL_YES, callback_data=yes),
                InlineKeyboardButton(text=texts.CANCEL_NO, callback_data=no),
            ]
        ]
    )
