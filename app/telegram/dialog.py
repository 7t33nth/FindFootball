"""Вопросы диалога, в котором автор описывает игру: текст, кнопки и разбор ответа."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app import config, texts
from app.domain import schedule
from app.domain.parsing import (
    clean_text,
    parse_day,
    parse_map_point,
    parse_players,
    parse_price,
    parse_time,
    parse_time_range,
)
from app.domain.terms import Draft, last_day, suggested_days
from app.telegram.card import map_button

NOTHING = "-"  # «не имеет значения» или «не указывать»
OTHER_DAY = "day"  # вместо времени: сначала выбрать другой день
STEP_BACK = "back"  # вместо ответа: вернуться к прошлому шагу
KEEP = "keep"  # вместо ответа: оставить тот, что уже был

START_CHOICE = (19, 20, 21)
WINDOW_CHOICE = ((18, 21), (19, 22), (20, 23))


class AnswerButton(CallbackData, prefix="a"):
    """Готовый ответ на вопрос диалога."""

    question: str
    value: str


class BadAnswer(Exception):
    """Ответ не понят. Текст объясняет, что не так."""


@dataclass(frozen=True, slots=True)
class Question:
    text: Callable[[Draft, datetime], str]
    buttons: Callable[[Draft, datetime], list[list[tuple[str, str]]]]
    read: Callable[[Draft, str, datetime], Draft]
    shown: Callable[[Draft], str | None]  # уже данный ответ
    nothing: str = ""  # кнопка «без ответа». Пусто, если ответ обязателен


def _optional(draft: Draft, term: str, answer: str, parse: Callable[[str], Any], bad: str) -> Draft:
    """Ответ, вместо которого можно выбрать «не указывать»."""
    if answer == NOTHING:
        return draft.with_values(**{term: None})
    value = parse(answer)
    if value is None:
        raise BadAnswer(bad)
    return draft.with_values(**{term: value})


def _read_field(draft: Draft, answer: str, _: datetime) -> Draft:
    choice = {"yes": True, "no": False, "да": True, "нет": False}.get(answer.strip().lower())
    if choice is None:
        raise BadAnswer(texts.BAD_FIELD)
    if choice == draft.has_field:
        return draft
    # Время начала и промежуток значат разное, поэтому время спросим заново
    return draft.with_values(has_field=choice, start=None, end=None)


def _read_min(draft: Draft, answer: str, _: datetime) -> Draft:
    """Максимум меньше нового минимума не мешает: его бот спросит заново."""
    return _optional(draft, "min_players", answer, parse_players, texts.BAD_PLAYERS)


def _read_max(draft: Draft, answer: str, _: datetime) -> Draft:
    result = _optional(draft, "max_players", answer, parse_players, texts.BAD_PLAYERS)
    if _limits_conflict(result):
        raise BadAnswer(texts.MIN_ABOVE_MAX)
    return result


def _limits_conflict(draft: Draft) -> bool:
    low, high = draft.min_players, draft.max_players
    return low is not None and high is not None and low > high


def _read_day(draft: Draft, answer: str, now: datetime) -> Draft:
    today = schedule.to_local(now).date()
    written = parse_day(answer, today)
    if written is None:
        raise BadAnswer(texts.BAD_DAY)
    day, last = written.day, last_day(today)
    if day < today:
        raise BadAnswer(texts.DAY_IN_PAST)
    if day > last:
        raise BadAnswer(texts.DAY_TOO_FAR.format(last=texts.short_day(last)))
    if written.weekday not in (None, day.weekday()):
        raise BadAnswer(texts.WRONG_WEEKDAY.format(day=texts.day(day)))
    return draft.with_values(day=day)


def _day_example(today: date) -> str:
    """Пример даты, которую бот сейчас точно примет."""
    return texts.short_day(today + timedelta(days=10))


def _ask_day(_: Draft, now: datetime) -> str:
    return texts.ASK_DAY.format(example=_day_example(schedule.to_local(now).date()))


def _read_start(draft: Draft, answer: str, _: datetime) -> Draft:
    if draft.has_field:
        start = parse_time(answer)
        if start is None:
            raise BadAnswer(texts.BAD_TIME)
        return draft.with_values(start=start)
    window = parse_time_range(answer)
    if window is None:
        raise BadAnswer(texts.BAD_WINDOW)
    return draft.with_values(start=window[0], end=window[1])


def _read_end(draft: Draft, answer: str, _: datetime) -> Draft:
    return _optional(draft, "end", answer, parse_time, texts.BAD_TIME)


def _read_price(term: str) -> Callable[[Draft, str, datetime], Draft]:
    return lambda draft, answer, _: _optional(draft, term, answer, parse_price, texts.BAD_PRICE)


def _read_text(term: str, limit: int) -> Callable[[Draft, str, datetime], Draft]:
    bad = texts.too_long(limit)
    return lambda draft, answer, _: _optional(
        draft, term, answer, lambda value: clean_text(value, limit), bad
    )


def _read_place(draft: Draft, answer: str, now: datetime) -> Draft:
    result = _read_text("place", config.MAX_PLACE_LENGTH)(draft, answer, now)
    if result.place == draft.place:
        return result
    # Точка прежнего места новому не подходит. Ссылка на карту вместо названия сразу даёт новую
    is_link = "://" in answer
    return result.with_values(map_point=parse_map_point(answer) if is_link else None)


def _read_map_point(draft: Draft, answer: str, _: datetime) -> Draft:
    return _optional(draft, "map_point", answer, parse_map_point, texts.BAD_MAP_POINT)


def _field_buttons(_: Draft, __: datetime) -> list[list[tuple[str, str]]]:
    return [[(texts.FIELD_YES, "yes"), (texts.FIELD_NO, "no")]]


def _no_buttons(_: Draft, __: datetime) -> list[list[tuple[str, str]]]:
    return []


def _day_buttons(_: Draft, now: datetime) -> list[list[tuple[str, str]]]:
    today = schedule.to_local(now).date()
    days = [(texts.day_button(day, today), day.isoformat()) for day in suggested_days(today)]
    return [days[index : index + 2] for index in range(0, len(days), 2)]


def _start_buttons(draft: Draft, _: datetime) -> list[list[tuple[str, str]]]:
    if draft.has_field:
        choice = [(f"{hour}:00", str(hour)) for hour in START_CHOICE]
    else:
        choice = [(f"{start}–{end}", f"{start}-{end}") for start, end in WINDOW_CHOICE]
    return [choice, [(texts.OTHER_DAY, OTHER_DAY)]]


def _shown_players(value: int | None) -> str:
    return texts.DOES_NOT_MATTER if value is None else str(value)


def _shown_start(draft: Draft) -> str | None:
    if draft.start is None:
        return None
    start = f"{draft.start:%H:%M}"
    return start if draft.has_field or draft.end is None else f"{start}–{draft.end:%H:%M}"


def _shown(term: str, show: Callable[[Any], str] = str) -> Callable[[Draft], str | None]:
    def shown(draft: Draft) -> str | None:
        value = getattr(draft, term)
        return None if value is None else show(value)

    return shown


def _always(text: str) -> Callable[[Draft, datetime], str]:
    return lambda _, __: text


QUESTIONS: dict[str, Question] = {
    "has_field": Question(
        _always(texts.ASK_FIELD),
        _field_buttons,
        _read_field,
        lambda draft: texts.FIELD_YES if draft.has_field else texts.FIELD_NO,
    ),
    "min_players": Question(
        _always(texts.ASK_MIN),
        _no_buttons,
        _read_min,
        lambda draft: _shown_players(draft.min_players),
        texts.DOES_NOT_MATTER,
    ),
    "max_players": Question(
        _always(texts.ASK_MAX),
        _no_buttons,
        _read_max,
        lambda draft: None if _limits_conflict(draft) else _shown_players(draft.max_players),
        texts.DOES_NOT_MATTER,
    ),
    "day": Question(_ask_day, _day_buttons, _read_day, _shown("day", texts.day)),
    "start": Question(
        lambda draft, _: texts.ASK_START if draft.has_field else texts.ASK_WINDOW,
        _start_buttons,
        _read_start,
        _shown_start,
    ),
    "end": Question(
        _always(texts.ASK_END),
        _no_buttons,
        _read_end,
        _shown("end", lambda end: f"{end:%H:%M}"),
        texts.SKIP,
    ),
    "place": Question(
        _always(texts.ASK_PLACE), _no_buttons, _read_place, _shown("place"), texts.SKIP
    ),
    "map_point": Question(
        _always(texts.ASK_MAP_POINT), _no_buttons, _read_map_point, _shown("map_point"), texts.SKIP
    ),
    "district": Question(
        _always(texts.ASK_DISTRICT),
        _no_buttons,
        _read_text("district", config.MAX_PLACE_LENGTH),
        _shown("district"),
        texts.SKIP,
    ),
    "field_price": Question(
        _always(texts.ASK_FIELD_PRICE),
        _no_buttons,
        _read_price("field_price"),
        _shown("field_price", texts.money),
        texts.SKIP,
    ),
    "approx_price": Question(
        _always(texts.ASK_APPROX_PRICE),
        _no_buttons,
        _read_price("approx_price"),
        _shown("approx_price", texts.money),
        texts.SKIP,
    ),
    "rules": Question(
        _always(texts.ASK_RULES),
        _no_buttons,
        _read_text("rules", config.MAX_RULES_LENGTH),
        _shown("rules"),
        texts.SKIP,
    ),
}

FIRST_QUESTIONS = ["has_field", "min_players", "max_players", "day", "start"]


def details(draft: Draft) -> list[str]:
    """Необязательные условия: их предлагает кнопка «Детали»."""
    if draft.has_field:
        return ["place", "map_point", "field_price", "end", "rules"]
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


def draft_keyboard(
    *, published: bool, map_point: str | None, can_go_back: bool
) -> InlineKeyboardMarkup:
    """Действия с черновиком. Кнопка карты здесь для проверки: туда ли она ведёт."""
    last = [*([(texts.BACK, "back")] if can_go_back else []), (texts.CANCEL, "drop")]
    rows = (
        [[(texts.SAVE, "save")], [(texts.CHANGE, "change")], last]
        if published
        else [
            [(texts.PUBLISH, "publish")],
            [(texts.ADD_DETAILS, "details"), (texts.CHANGE, "change")],
            last,
        ]
    )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            *([[map_button(map_point)]] if map_point else []),
            *(
                [
                    InlineKeyboardButton(text=text, callback_data=DraftButton(action=action).pack())
                    for text, action in row
                ]
                for row in rows
            ),
        ]
    )


def terms_keyboard(terms: list[str]) -> InlineKeyboardMarkup:
    """Список условий на выбор, по два в ряд: минимум рядом с максимумом, день со временем."""
    buttons = [
        InlineKeyboardButton(
            text=texts.TERM_BUTTONS[term], callback_data=TermButton(term=term).pack()
        )
        for term in terms
    ]
    single = [buttons.pop(0)] if "has_field" in terms else []
    rows = [single, *(buttons[index : index + 2] for index in range(0, len(buttons), 2))]
    back = InlineKeyboardButton(text=texts.BACK, callback_data=DraftButton(action="show").pack())
    return InlineKeyboardMarkup(inline_keyboard=[*filter(None, rows), [back]])


def follow_ups(question: str, draft: Draft) -> list[str]:
    """Что спросить следом: чего не хватает черновику и где новое место на карте."""
    if question == "place":
        return ["map_point"] if draft.place and not draft.map_point else []
    is_complete = draft.day is not None
    return ["start"] if question == "has_field" and is_complete and draft.start is None else []


def question_keyboard(
    name: str, draft: Draft, now: datetime, *, answered: bool, can_go_back: bool, can_move_on: bool
) -> InlineKeyboardMarkup:
    """Готовые ответы и служебные кнопки. Двух кнопок с одинаковым итогом не бывает.

    `can_move_on`: дальше ждёт следующий шаг. Иначе вопрос открыли из списка условий, и не
    отвечать на него значит вернуться: для этого есть «Назад».
    """
    question = QUESTIONS[name]
    rows = question.buttons(draft, now)
    has_value = getattr(draft, name) is not None
    if question.nothing and (has_value or can_move_on):
        is_removal = has_value and question.nothing == texts.SKIP
        rows = [*rows, [(texts.REMOVE_VALUE if is_removal else question.nothing, NOTHING)]]
    options = [value for row in rows for _, value in row]
    if (
        answered
        and can_move_on
        and question.shown(draft) is not None
        and not any(_changes_nothing(question, draft, value, now) for value in options)
    ):
        rows = [*rows, [(texts.KEEP_ANSWER, KEEP)]]
    if can_go_back:
        rows = [*rows, [(texts.BACK, STEP_BACK)]]
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=text, callback_data=AnswerButton(question=name, value=value).pack()
                )
                for text, value in row
            ]
            for row in rows
        ]
    )


def _changes_nothing(question: Question, draft: Draft, value: str, now: datetime) -> bool:
    """Прежний ответ уже есть среди готовых."""
    try:
        return question.read(draft, value, now) == draft
    except BadAnswer:
        return False
