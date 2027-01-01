"""Карточка игры: текст и кнопки. Строится только из снимка игры."""

from collections.abc import Callable
from typing import Any
from urllib.parse import quote

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app import config, texts
from app.domain.status import GameStatus
from app.services.views import GameView, PlayerView
from app.telegram.fitting import fit, length
from app.telegram.manage import ManageButton

LIMITS = ("min_players", "max_players")


class CardButton(CallbackData, prefix="g"):
    """Кнопка карточки. По версии видно, что игра с тех пор изменилась."""

    action: str
    game_id: int
    version: int


class GiveUpButton(CallbackData, prefix="b"):
    """«Отказаться от брони»."""

    game_id: int


JOIN = "join"
QUEUE = "queue"
DECLINE = "decline"
CONFIRM = "confirm"
ADD_GUEST = "plus"
REMOVE_GUEST = "minus"
INVITE = "invite"
BOOK = "book"
OBJECT = "object"


def card_text(view: GameView, above: str = "") -> str:
    """Текст карточки. Длинный состав сокращается, чтобы уместиться в одно сообщение.

    `above` ставится перед карточкой и тоже входит в предел.
    """
    head = "\n".join([_title(view), *_terms(view), "", _people(view)])
    if above:
        head = f"{above}\n\n{head}"
    squad = [_player(number, player) for number, player in enumerate(view.squad, start=1)]
    queue = [_player(number, player) for number, player in enumerate(view.queue, start=1)]
    declined = [f"• {texts.name(player.name)}" for player in view.declined]
    titles = [
        f"\n\n{title}:\n" if people else ""
        for title, people in ((texts.CARD_QUEUE, queue), (texts.CARD_DECLINED, declined))
    ]

    # Состав важнее всего: остальным спискам гарантирована только небольшая часть сообщения
    budget = config.MESSAGE_LIMIT - length(head) - sum(length(title) for title in titles) - 1
    queue_size = min(length("\n".join(queue)), budget // 3)
    declined_size = min(length("\n".join(declined)), budget // 6)
    squad_text = fit(squad, budget - queue_size - declined_size)
    queue_text = fit(queue, budget - length(squad_text) - declined_size)
    declined_text = fit(declined, budget - length(squad_text) - length(queue_text))
    body = f"{head}\n{squad_text}" if squad else head
    return f"{body}{titles[0]}{queue_text}{titles[1]}{declined_text}"


def card_keyboard(view: GameView, viewer_id: int | None = None) -> InlineKeyboardMarkup | None:
    """Кнопки карточки. `viewer_id` известен в личке: там остаётся только то, что ему доступно."""
    if not view.is_active:
        return None

    def button(text: str, action: str) -> InlineKeyboardButton:
        data = CardButton(action=action, game_id=view.id, version=view.version)
        return InlineKeyboardButton(text=text, callback_data=data.pack())

    is_going, is_waiting, has_declined = (
        any(player.user_id == viewer_id for player in people)
        for people in (view.squad, view.queue, view.declined)
    )
    enter = (
        button(texts.CARD_BUTTON_QUEUE, QUEUE)
        if view.is_full
        else button(texts.CARD_BUTTON_JOIN, JOIN)
    )
    book = view.status is GameStatus.FIELD_SEARCH and view.booking_player is None
    is_booker = viewer_id is not None and viewer_id == view.booker_id
    answers = [
        *([] if is_going or is_waiting else [enter]),
        *([] if has_declined else [button(texts.CARD_BUTTON_DECLINE, DECLINE)]),
    ]
    # Поле бронируют и гостей приводят только те, кто идёт. Карточка группы одна на всех
    for_squad = is_going or viewer_id is None
    rows = [
        *([[button(texts.CARD_BUTTON_BOOK, BOOK)]] if book and for_squad else []),
        # «В лист ожидания» рядом с другой кнопкой на телефоне обрезается
        *([[answer] for answer in answers] if view.is_full else [answers]),
        *(
            [
                [
                    button(texts.CARD_BUTTON_ADD_GUEST, ADD_GUEST),
                    button(texts.CARD_BUTTON_REMOVE_GUEST, REMOVE_GUEST),
                ]
            ]
            if for_squad
            else []
        ),
        *([[map_button(view.map_point)]] if view.map_point else []),
        [button(texts.CARD_BUTTON_INVITE, INVITE)],
    ]
    if is_booker:
        give_up = GiveUpButton(game_id=view.id)
        rows.append(
            [InlineKeyboardButton(text=texts.CARD_BUTTON_GIVE_UP, callback_data=give_up.pack())]
        )
    if viewer_id == view.author_id:
        manage = ManageButton(action="menu", game_id=view.id)
        rows.append([InlineKeyboardButton(text=texts.MANAGE, callback_data=manage.pack())])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def map_button(point: str) -> InlineKeyboardButton:
    """Ссылку открывает как есть, а адрес и координаты через страницу, которая зовёт карту."""
    is_link = "://" in point
    url = point if is_link else f"{config.MAP_PAGE}#{quote(point, safe='')}"
    return InlineKeyboardButton(text=texts.CARD_BUTTON_MAP, url=url)


def when(view: GameView) -> str:
    """Когда игра: точное начало или промежуток, если поля ещё нет."""
    return wanted(view) if view.starts_at is None else texts.moment(view.starts_at)


def wanted(view: GameView) -> str:
    """Промежуток, в который хотели играть, когда собирались без поля."""
    assert view.window_start is not None and view.window_end is not None
    return texts.window(view.window_start, view.window_end)


def cancel_reason(reason: str) -> str:
    return texts.CANCEL_REASON.format(reason=texts.text(reason))


def _title(view: GameView) -> str:
    title = texts.STATUS_TITLES[view.status]
    if view.is_demo:
        title += f" ({texts.CARD_DEMO})"
    if view.is_active and view.is_full:
        title += f"\n{texts.CARD_FULL}"
    if view.cancel_reason is not None:
        title += f"\n{cancel_reason(view.cancel_reason)}"
    return title


def _terms(view: GameView) -> list[str]:
    old = view.previous
    lines = []
    if view.starts_at is not None:
        lines.append(_change(view, texts.CARD_WHEN, "starts_at", texts.moment))
        lines.append(_change(view, texts.CARD_UNTIL, "ends_at", texts.clock_time))
    elif view.window_start is not None and view.window_end is not None:
        now = when(view)
        if "window_start" in old or "window_end" in old:
            before = texts.window(
                old.get("window_start") or view.window_start,
                old.get("window_end") or view.window_end,
            )
            now = f"<s>{before}</s> → {now}"
        lines.append(f"{texts.CARD_WHEN} {now}")
    lines.append(_change(view, texts.CARD_PLACE, "place", texts.text))
    if view.place is None:
        lines.append(_change(view, texts.CARD_DISTRICT, "district", texts.text))
    price = _change(view, texts.CARD_PRICE, "field_price", texts.money)
    if price and view.share is not None:
        show_share = texts.share_now if view.is_active else texts.share
        price += f", {show_share(view.share)}"
    lines.append(price)
    if view.field_price is None:
        lines.append(_change(view, texts.CARD_PRICE, "approx_price", texts.approx_price))
    lines.append(_change(view, texts.CARD_RULES, "rules", texts.text))
    booking = view.booking_player
    if booking is not None and view.booking_expires_at is not None:
        until = texts.clock_time(view.booking_expires_at)
        lines.append(texts.CARD_BOOKING.format(name=texts.name(booking.name), until=until))
    return [line for line in lines if line]


def _change(view: GameView, label: str, term: str, show: Callable[[Any], str]) -> str:
    """Строка условия. После изменения рядом видно и прежнее значение."""
    value, old = getattr(view, term), view.previous.get(term)
    parts = []
    if old is not None:
        parts.append(f"<s>{show(old)}</s>")
    if value is not None:
        parts.append(show(value))
    return f"{label} {' → '.join(parts)}" if parts else ""


def _people(view: GameView) -> str:
    if not view.is_active:
        return f"👥 <b>{texts.squad_size(view.people)}</b>"
    line = f"👥 <b>{texts.people_line(view.people, view.min_players, view.max_players)}</b>"
    limits = {term: value for term, value in view.previous.items() if term in LIMITS}
    return f"{line} ({texts.previous_limits(limits)})" if limits else line


def _player(number: int, player: PlayerView) -> str:
    line = f"{number}. {texts.name(player.name)}"
    if player.guests:
        line += f" +{player.guests}"
    marks = []
    if player.late:
        marks.append(texts.CARD_LATE)
    if player.unanswered:
        marks.append(texts.CARD_UNANSWERED)
    return " ".join([line, *marks])
