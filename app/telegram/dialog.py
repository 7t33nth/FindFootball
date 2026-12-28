"""Вопросы диалога, в котором автор описывает игру: текст, кнопки и разбор ответа."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app import config, texts
from app.domain.parsing import (
    clean_text,
    parse_players,
    parse_price,
    parse_time,
    parse_time_range,
)
from app.domain.terms import Draft, available_days

NOTHING = "-"  # «не имеет значения» или «не указывать»
OTHER_DAY = "day"  # вместо времени: сначала выбрать другой день

PLAYERS_CHOICE = (8, 10, 12, 14, 16)
START_CHOICE = (18, 19, 20, 21, 22)
WINDOW_CHOICE = ((18, 21), (19, 22), (20, 23))


class AnswerButton(CallbackData, prefix="a"):
    """Готовый ответ на вопрос диалога."""

    question: str
    value: str


class BadAnswer(Exception):
    """Ответ не понят. Текст объясняет, что не так."""


@dataclass(frozen=True, slots=True)
class Question:
    text: Callable[[Draft], str]
    buttons: Callable[[Draft, datetime], list[list[tuple[str, str]]]]
    read: Callable[[Draft, str], Draft]


def _optional(draft: Draft, term: str, answer: str, parse: Callable[[str], Any], bad: str) -> Draft:
    """Ответ, вместо которого можно выбрать «не указывать»."""
    if answer == NOTHING:
        return draft.with_values(**{term: None})
    value = parse(answer)
    if value is None:
        raise BadAnswer(bad)
    return draft.with_values(**{term: value})


def _read_field(draft: Draft, answer: str) -> Draft:
    choice = {"yes": True, "no": False, "да": True, "нет": False}.get(answer.strip().lower())
    if choice is None:
        raise BadAnswer(texts.BAD_FIELD)
    if choice == draft.has_field:
        return draft
    # Время начала и промежуток значат разное, поэтому время спросим заново
    return draft.with_values(has_field=choice, start=None, end=None)


def _read_players(term: str) -> Callable[[Draft, str], Draft]:
    def read(draft: Draft, answer: str) -> Draft:
        result = _optional(draft, term, answer, parse_players, texts.BAD_PLAYERS)
        if (
            result.min_players is not None
            and result.max_players is not None
            and result.min_players > result.max_players
        ):
            raise BadAnswer(texts.MIN_ABOVE_MAX)
        return result

    return read


def _read_day(draft: Draft, answer: str) -> Draft:
    try:
        return draft.with_values(day=date.fromisoformat(answer))
    except ValueError:
        raise BadAnswer(texts.BAD_DAY) from None


def _read_start(draft: Draft, answer: str) -> Draft:
    if draft.has_field:
        start = parse_time(answer)
        if start is None:
            raise BadAnswer(texts.BAD_TIME)
        return draft.with_values(start=start)
    window = parse_time_range(answer)
    if window is None:
        raise BadAnswer(texts.BAD_WINDOW)
    return draft.with_values(start=window[0], end=window[1])


def _read_end(draft: Draft, answer: str) -> Draft:
    return _optional(draft, "end", answer, parse_time, texts.BAD_TIME)


def _read_price(term: str) -> Callable[[Draft, str], Draft]:
    return lambda draft, answer: _optional(draft, term, answer, parse_price, texts.BAD_PRICE)


def _read_text(term: str, limit: int) -> Callable[[Draft, str], Draft]:
    bad = texts.too_long(limit)
    return lambda draft, answer: _optional(
        draft, term, answer, lambda value: clean_text(value, limit), bad
    )


def _field_buttons(_: Draft, __: datetime) -> list[list[tuple[str, str]]]:
    return [[(texts.FIELD_YES, "yes"), (texts.FIELD_NO, "no")]]


def _players_buttons(_: Draft, __: datetime) -> list[list[tuple[str, str]]]:
    numbers = [(str(number), str(number)) for number in PLAYERS_CHOICE]
    return [numbers, [(texts.DOES_NOT_MATTER, NOTHING)]]


def _day_buttons(_: Draft, now: datetime) -> list[list[tuple[str, str]]]:
    days = [(texts.day(day), day.isoformat()) for day in available_days(now)]
    return [days[index : index + 2] for index in range(0, len(days), 2)]


def _start_buttons(draft: Draft, _: datetime) -> list[list[tuple[str, str]]]:
    if draft.has_field:
        choice = [(f"{hour}:00", str(hour)) for hour in START_CHOICE]
    else:
        choice = [(f"{start}:00–{end}:00", f"{start}-{end}") for start, end in WINDOW_CHOICE]
    return [choice, [(texts.OTHER_DAY, OTHER_DAY)]]


def _skip_button(_: Draft, __: datetime) -> list[list[tuple[str, str]]]:
    return [[(texts.REMOVE_VALUE, NOTHING)]]


def _always(text: str) -> Callable[[Draft], str]:
    return lambda _: text


QUESTIONS: dict[str, Question] = {
    "has_field": Question(_always(texts.ASK_FIELD), _field_buttons, _read_field),
    "min_players": Question(_always(texts.ASK_MIN), _players_buttons, _read_players("min_players")),
    "max_players": Question(_always(texts.ASK_MAX), _players_buttons, _read_players("max_players")),
    "day": Question(_always(texts.ASK_DAY), _day_buttons, _read_day),
    "start": Question(
        lambda draft: texts.ASK_START if draft.has_field else texts.ASK_WINDOW,
        _start_buttons,
        _read_start,
    ),
    "end": Question(_always(texts.ASK_END), _skip_button, _read_end),
    "place": Question(
        _always(texts.ASK_PLACE), _skip_button, _read_text("place", config.MAX_PLACE_LENGTH)
    ),
    "district": Question(
        _always(texts.ASK_DISTRICT),
        _skip_button,
        _read_text("district", config.MAX_PLACE_LENGTH),
    ),
    "field_price": Question(
        _always(texts.ASK_FIELD_PRICE), _skip_button, _read_price("field_price")
    ),
    "approx_price": Question(
        _always(texts.ASK_APPROX_PRICE), _skip_button, _read_price("approx_price")
    ),
    "rules": Question(
        _always(texts.ASK_RULES), _skip_button, _read_text("rules", config.MAX_RULES_LENGTH)
    ),
}

FIRST_QUESTIONS = ["has_field", "min_players", "max_players", "day", "start"]


def details(draft: Draft) -> list[str]:
    """Необязательные условия: их предлагает кнопка «Добавить детали»."""
    if draft.has_field:
        return ["place", "field_price", "end", "rules"]
    return ["district", "approx_price"]


def changeable(draft: Draft, *, published: bool) -> list[str]:
    """Условия, которые можно поправить кнопкой «Изменить»."""
    main = ["min_players", "max_players", "day", "start"]
    return [*main, *details(draft)] if published else ["has_field", *main]


class TermButton(CallbackData, prefix="t"):
    """Какое условие добавить или поменять."""

    term: str


class DraftButton(CallbackData, prefix="d"):
    """Действия с готовым черновиком."""

    action: str


def draft_keyboard(*, published: bool) -> InlineKeyboardMarkup:
    rows = (
        [[(texts.SAVE, "save")], [(texts.CHANGE, "change")], [(texts.CANCEL, "drop")]]
        if published
        else [
            [(texts.PUBLISH, "publish")],
            [(texts.ADD_DETAILS, "details"), (texts.CHANGE, "change")],
            [(texts.CANCEL, "drop")],
        ]
    )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=text, callback_data=DraftButton(action=action).pack())
                for text, action in row
            ]
            for row in rows
        ]
    )


def terms_keyboard(terms: list[str]) -> InlineKeyboardMarkup:
    """Список условий на выбор, по два в ряд."""
    buttons = [
        InlineKeyboardButton(
            text=texts.TERM_BUTTONS[term], callback_data=TermButton(term=term).pack()
        )
        for term in terms
    ]
    rows = [buttons[index : index + 2] for index in range(0, len(buttons), 2)]
    back = InlineKeyboardButton(text=texts.BACK, callback_data=DraftButton(action="show").pack())
    return InlineKeyboardMarkup(inline_keyboard=[*rows, [back]])


def follow_ups(question: str, draft: Draft) -> list[str]:
    """Что нужно спросить следом, чтобы черновик снова стал полным."""
    is_complete = draft.day is not None
    return ["start"] if question == "has_field" and is_complete and draft.start is None else []


def question_keyboard(name: str, draft: Draft, now: datetime) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=text, callback_data=AnswerButton(question=name, value=value).pack()
                )
                for text, value in row
            ]
            for row in QUESTIONS[name].buttons(draft, now)
        ]
    )
