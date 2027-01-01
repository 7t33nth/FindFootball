"""Тексты и кнопки уведомлений."""

from datetime import datetime
from typing import Any

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app import texts
from app.domain.status import GameStatus
from app.services.notices import Kind
from app.services.outbox import Delivery, Mention
from app.services.views import GameView, load_terms
from app.telegram.card import CONFIRM, DECLINE, OBJECT, CardButton, cancel_reason, wanted, when
from app.telegram.manage import ManageButton


class InviteButton(CallbackData, prefix="i"):
    post_id: int
    approve: bool


class MuteButton(CallbackData, prefix="mute"):
    """«Не напоминать»: действует на того, кто нажал."""


def notice(delivery: Delivery) -> tuple[str, InlineKeyboardMarkup | None]:
    """Текст и кнопки одного сообщения. Упоминания идут первой строкой."""
    body = _text(delivery)
    if delivery.mentions:
        body = ", ".join(_mention(person) for person in delivery.mentions) + "\n" + body
    return body, _keyboard(delivery)


def _text(delivery: Delivery) -> str:
    view, payload = delivery.view, delivery.payload
    match delivery.kind:
        case Kind.GATHERED:
            people = texts.people_line(view.people, None, view.max_players)
            return texts.GATHERED.format(when=when(view), people=people)
        case Kind.CHANGED:
            return "\n".join([texts.CHANGED, *_changes(payload)])
        case Kind.CONFIRM_CHANGE:
            assert view.confirm_deadline is not None
            asked = texts.CONFIRM_CHANGE.format(deadline=texts.moment(view.confirm_deadline))
            return "\n".join([asked, *_changes(payload)])
        case Kind.CONFIRM_LAST_CALL:
            assert view.confirm_deadline is not None
            return texts.CONFIRM_LAST_CALL.format(
                deadline=texts.moment(view.confirm_deadline), when=when(view)
            )
        case Kind.PROMOTED:
            return texts.PROMOTED.format(when=when(view))
        case Kind.FIELD_FOUND:
            return "\n".join(
                [texts.FIELD_FOUND.format(when=when(view)), *_where_and_price(delivery)]
            )
        case Kind.FIELD_LOST:
            is_short = view.status is GameStatus.GATHERING
            return texts.FIELD_LOST_SHORT if is_short else texts.FIELD_LOST
        case Kind.CONFIRM_SQUAD:
            return texts.CONFIRM_SQUAD.format(when=when(view))
        case Kind.BOOKING_OBJECTION:
            return "\n".join([texts.BOOKING_OBJECTION, *_objections(view, payload)])
        case Kind.DEADLINE:
            return texts.DEADLINE.format(when=when(view))
        case Kind.REMINDER_DAY | Kind.REMINDER_SOON:
            return "\n".join([texts.REMINDER.format(when=when(view)), *_where_and_price(delivery)])
        case Kind.SHORTAGE_INVITE | Kind.SHORTAGE_NOTICE:
            template = (
                texts.SHORTAGE_INVITE
                if delivery.kind is Kind.SHORTAGE_INVITE
                else texts.SHORTAGE_NOTICE
            )
            return template.format(when=when(view), people=view.people, minimum=view.min_players)
        case Kind.CANCELLED:
            cancelled = texts.CANCELLED.format(when=when(view))
            if view.cancel_reason is None:
                return cancelled
            return f"{cancelled}\n{cancel_reason(view.cancel_reason)}"
        case Kind.INVITE_REQUEST:
            return texts.INVITE_REQUEST.format(
                inviter=texts.name(payload["inviter"]),
                when=when(view),
                chat=texts.text(payload["chat"]),
            )
        case Kind.SEAT_LOST:
            return texts.SEAT_LOST.format(when=when(view))


def _keyboard(delivery: Delivery) -> InlineKeyboardMarkup | None:
    view = delivery.view
    match delivery.kind:
        case Kind.CONFIRM_CHANGE | Kind.CONFIRM_LAST_CALL:
            return _row(
                _action(view, texts.CONFIRM_YES, CONFIRM), _action(view, texts.CONFIRM_NO, DECLINE)
            )
        case Kind.CONFIRM_SQUAD:
            return _row(
                _action(view, texts.CONFIRM_SQUAD_YES, CONFIRM),
                _action(view, texts.CONFIRM_NO, DECLINE),
            )
        case Kind.BOOKING_OBJECTION:
            return _row(_action(view, texts.BOOKING_OBJECT, OBJECT))
        case Kind.DEADLINE:
            return _column(
                _manage(view, texts.DEADLINE_OTHER_DAY, "day"),
                _manage(view, texts.MANAGE_CANCEL, "cancel"),
            )
        case Kind.PROMOTED:
            return _row(_action(view, texts.CONFIRM_NO, DECLINE))
        case Kind.REMINDER_DAY | Kind.REMINDER_SOON:
            return InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        _action(view, texts.CONFIRM_YES, CONFIRM),
                        _action(view, texts.CONFIRM_NO, DECLINE),
                    ],
                    [_button(texts.REMINDERS_MUTE, MuteButton())],
                ]
            )
        case Kind.SHORTAGE_INVITE:
            return _row(_manage(view, texts.SHORTAGE_INVITE_BUTTON, "invite"))
        case Kind.SHORTAGE_NOTICE:
            return _column(
                _manage(view, texts.SHORTAGE_INVITE_BUTTON, "invite"),
                _manage(view, texts.MANAGE_CANCEL, "cancel"),
            )
        case Kind.INVITE_REQUEST:
            post_id = delivery.payload["post_id"]
            return _row(
                _button(texts.INVITE_APPROVE, InviteButton(post_id=post_id, approve=True)),
                _button(texts.INVITE_REJECT, InviteButton(post_id=post_id, approve=False)),
            )
        case _:
            return None


def _where_and_price(delivery: Delivery) -> list[str]:
    """Место и цена. В напоминании за день цены нет: доля ещё изменится."""
    view = delivery.view
    lines = [] if view.place is None else [f"{texts.CARD_PLACE} {texts.text(view.place)}"]
    if delivery.kind is not Kind.REMINDER_DAY and view.field_price is not None:
        price = f"{texts.CARD_PRICE} {texts.money(view.field_price)}"
        if view.share is not None:
            price += f", {texts.share_now(view.share)}"
        lines.append(price)
    return lines


def _objections(view: GameView, payload: dict[str, Any]) -> list[str]:
    """Чем бронь отличается от того, на что люди записывались."""
    lines = []
    if payload["dearer"] and view.share is not None and view.approx_price is not None:
        lines.append(
            texts.BOOKING_DEARER.format(
                share=texts.money(view.share), approx=texts.money(view.approx_price)
            )
        )
    if payload["other_time"]:
        lines.append(texts.BOOKING_OTHER_TIME.format(when=when(view), window=wanted(view)))
    return [*lines, texts.BOOKING_STAY]


def _changes(payload: dict[str, Any]) -> list[str]:
    """Строки «было → стало»."""
    old, new = load_terms(payload["old"]), load_terms(payload["new"])
    return [
        f"{label} <s>{_value(term, old[term])}</s> → <b>{_value(term, new[term])}</b>"
        for term, label in texts.CHANGE_LABELS.items()
        if term in new
    ]


def _value(term: str, value: Any) -> str:
    if value is None:
        return texts.CARD_UNTIL_ANY if term == "ends_at" else texts.NOT_SET
    if term in ("ends_at", "window_end"):
        return texts.clock_time(value)
    if isinstance(value, datetime):
        return texts.moment(value)
    if isinstance(value, int):
        return texts.money(value)
    return texts.text(value)


def _mention(person: Mention) -> str:
    if person.username:
        return f"@{person.username}"
    return f'<a href="tg://user?id={person.telegram_id}">{texts.name(person.name)}</a>'


def _action(view: GameView, text: str, action: str) -> InlineKeyboardButton:
    return _button(text, CardButton(action=action, game_id=view.id, version=view.version))


def _manage(view: GameView, text: str, action: str) -> InlineKeyboardButton:
    return _button(text, ManageButton(action=action, game_id=view.id))


def _button(text: str, data: CallbackData) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data.pack())


def _row(*buttons: InlineKeyboardButton) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[list(buttons)])


def _column(*buttons: InlineKeyboardButton) -> InlineKeyboardMarkup:
    """По одной в ряд: длинные подписи рядом на телефоне обрезаются."""
    return InlineKeyboardMarkup(inline_keyboard=[[button] for button in buttons])
