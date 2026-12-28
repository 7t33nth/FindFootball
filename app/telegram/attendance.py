"""Список состава, в котором автор отмечает, кто пришёл."""

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app import config, texts
from app.services.views import GameView, PlayerView


class CameButton(CallbackData, prefix="c"):
    signup_id: int


class AttendanceDoneButton(CallbackData, prefix="cd"):
    game_id: int


def attendance_keyboard(view: GameView) -> InlineKeyboardMarkup:
    buttons = [_player(player) for player in view.squad[: config.ATTENDANCE_BUTTONS]]
    rows = [buttons[index : index + 2] for index in range(0, len(buttons), 2)]
    done = InlineKeyboardButton(
        text=texts.ATTENDANCE_DONE, callback_data=AttendanceDoneButton(game_id=view.id).pack()
    )
    return InlineKeyboardMarkup(inline_keyboard=[*rows, [done]])


def _player(player: PlayerView) -> InlineKeyboardButton:
    template = texts.ATTENDANCE_CAME if player.attended else texts.ATTENDANCE_MISSED
    return InlineKeyboardButton(
        text=template.format(name=texts.short_name(player.name)),
        callback_data=CameButton(signup_id=player.signup_id).pack(),
    )
