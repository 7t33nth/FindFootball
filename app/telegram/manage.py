"""Панель автора в личке."""

from datetime import datetime

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app import texts
from app.domain.status import GameStatus
from app.services.views import GameView


class ManageButton(CallbackData, prefix="m"):
    action: str
    game_id: int


def manage_keyboard(view: GameView, now: datetime) -> InlineKeyboardMarkup:
    def button(text: str, action: str) -> InlineKeyboardButton:
        data = ManageButton(action=action, game_id=view.id)
        return InlineKeyboardButton(text=text, callback_data=data.pack())

    rows = [
        [button(texts.MANAGE_EDIT, "edit"), button(texts.MANAGE_LINK, "link")],
        [button(texts.MANAGE_INVITE, "invite")],
    ]
    if view.status is GameStatus.GATHERING and view.min_players is None:
        rows.append([button(texts.MANAGE_SEARCH, "search")])
    if view.starts_at is not None and view.starts_at <= now:
        rows.append([button(texts.MANAGE_FINISH, "finish")])
    rows.append([button(texts.MANAGE_CANCEL, "cancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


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
