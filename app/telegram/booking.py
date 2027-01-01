"""Сообщения и кнопки для того, кто бронирует поле."""

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app import texts
from app.services.booking import BookedField
from app.services.views import GameView
from app.telegram.card import GiveUpButton, map_button, wanted

NAMES_SHOWN = 30
KEPT_SHOWN = 30  # символов прежнего ответа на кнопке


class BookingButton(CallbackData, prefix="f"):
    action: str


class StepButton(CallbackData, prefix="s"):
    """Вернуться с шага `step` или оставить на нём прежний ответ."""

    step: str
    keep: bool


def ask_place_text(view: GameView) -> str:
    """Кто точно идёт, а кто молчит: платить или подождать, решает бронирующий."""
    assert view.booking_expires_at is not None
    lines = [
        texts.BOOKING_START.format(until=texts.clock_time(view.booking_expires_at)),
        "",
        texts.BOOKING_WISHES.format(window=wanted(view)),
    ]
    if view.approx_price is not None:
        lines.append(f"{texts.CARD_APPROX_PRICE}: {texts.approx_price(view.approx_price)}")
    for title, unanswered in ((texts.BOOKING_CONFIRMED, False), (texts.BOOKING_UNANSWERED, True)):
        names = [
            texts.name(player.name) + (f" +{player.guests}" if player.guests else "")
            for player in view.squad
            if player.unanswered is unanswered
        ]
        if len(names) > NAMES_SHOWN:
            names = [*names[:NAMES_SHOWN], texts.and_more(len(names) - NAMES_SHOWN)]
        if names:
            lines.append(f"{title}: {', '.join(names)}")
    return "\n".join(lines)


def ready_text(booked: BookedField, price: int | None) -> str:
    cost = f"{texts.CARD_PRICE}: {texts.money(booked.field_price)}"
    if price is not None:
        cost += f", {texts.share_now(price)}"
    until = texts.CARD_UNTIL_ANY if booked.ends_at is None else texts.clock_time(booked.ends_at)
    return "\n".join(
        [
            texts.BOOKING_READY,
            "",
            f"{texts.CARD_PLACE}: {texts.text(booked.place)}",
            f"{texts.CARD_WHEN}: {texts.moment(booked.starts_at)}",
            f"{texts.CARD_UNTIL}: {until}",
            cost,
        ]
    )


def booking_keyboard(game_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[_give_up(game_id)]])


def step_keyboard(
    step: str, *, kept: str | None, can_go_back: bool, can_skip: bool = False
) -> InlineKeyboardMarkup:
    """Кнопки под вопросом. К вопросу вернулись: прежний ответ можно оставить."""

    def button(text: str, *, keep: bool) -> InlineKeyboardButton:
        return InlineKeyboardButton(
            text=text, callback_data=StepButton(step=step, keep=keep).pack()
        )

    skip = BookingButton(action="no_point").pack()
    return InlineKeyboardMarkup(
        inline_keyboard=[
            *([[button(texts.keep_answer(kept, KEPT_SHOWN), keep=True)]] if kept else []),
            *(
                [[InlineKeyboardButton(text=texts.REMOVE_VALUE, callback_data=skip)]]
                if can_skip
                else []
            ),
            *([[button(texts.BACK, keep=False)]] if can_go_back else []),
        ]
    )


def ready_keyboard(game_id: int, map_point: str | None) -> InlineKeyboardMarkup:
    def button(text: str, action: str) -> InlineKeyboardButton:
        return InlineKeyboardButton(text=text, callback_data=BookingButton(action=action).pack())

    return InlineKeyboardMarkup(
        inline_keyboard=[
            *([[map_button(map_point)]] if map_point else []),
            [button(texts.BOOKING_SAVE, "save"), button(texts.BOOKING_ADD_END, "end")],
            [button(texts.BOOKING_ADD_MAP_POINT, "point")],
            [
                InlineKeyboardButton(
                    text=texts.BACK, callback_data=StepButton(step="ready", keep=False).pack()
                ),
                _give_up(game_id),
            ],
        ]
    )


def _give_up(game_id: int) -> InlineKeyboardButton:
    return InlineKeyboardButton(
        text=texts.CARD_BUTTON_GIVE_UP, callback_data=GiveUpButton(game_id=game_id).pack()
    )
