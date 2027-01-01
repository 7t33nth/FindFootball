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


class CancelButton(CallbackData, prefix="c"):
    """Причина отмены: одна из готовых, `NO_REASON` или `OWN_REASON`, написанная автором."""

    game_id: int
    reason: str
    sure: bool


NO_REASON = "none"
OWN_REASON = "own"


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


def reasons_keyboard(game_id: int) -> InlineKeyboardMarkup:
    """Готовые причины отмены. Сама отмена только после вопроса «точно ли»."""
    reasons = {**texts.CANCEL_REASONS, NO_REASON: texts.CANCEL_NO_REASON}
    buttons = [
        InlineKeyboardButton(
            text=text,
            callback_data=CancelButton(game_id=game_id, reason=reason, sure=False).pack(),
        )
        for reason, text in reasons.items()
    ]
    return InlineKeyboardMarkup(
        inline_keyboard=[buttons[:2], buttons[2:], [_back("menu", game_id)]]
    )


def cancel_keyboard(game_id: int, reason: str) -> InlineKeyboardMarkup:
    yes = CancelButton(game_id=game_id, reason=reason, sure=True).pack()
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=texts.CANCEL_YES, callback_data=yes)],
            [_back("cancel", game_id)],
        ]
    )


def _back(action: str, game_id: int) -> InlineKeyboardButton:
    data = ManageButton(action=action, game_id=game_id)
    return InlineKeyboardButton(text=texts.BACK, callback_data=data.pack())
