from datetime import date, time

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app import config
from app.domain.money import share
from app.domain.parsing import (
    clean_text,
    parse_day,
    parse_map_point,
    parse_players,
    parse_price,
    parse_time,
    parse_time_range,
)
from app.domain.plural import count, plural
from app.domain.terms import suggested_days


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("19:00", time(19, 0)),
        ("19.00", time(19, 0)),
        ("1900", time(19, 0)),
        ("19", time(19, 0)),
        ("9", time(9, 0)),
        ("930", time(9, 30)),
        (" 19:30 ", time(19, 30)),
        ("24:00", time(0, 0)),
    ],
)
def test_parse_time_accepts_common_notations(text: str, expected: time) -> None:
    assert parse_time(text) == expected


@pytest.mark.parametrize("text", ["25:00", "19:60", "", "вечером", "19:0", "-5"])
def test_parse_time_rejects_invalid_notation(text: str) -> None:
    assert parse_time(text) is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("19:00-22:00", (time(19, 0), time(22, 0))),
        ("19 22", (time(19, 0), time(22, 0))),
        ("с 19 до 22", (time(19, 0), time(22, 0))),
        ("19:00 – 22:30", (time(19, 0), time(22, 30))),
        ("22-01", (time(22, 0), time(1, 0))),
    ],
)
def test_parse_time_range_accepts_common_notations(text: str, expected: tuple[time, time]) -> None:
    assert parse_time_range(text) == expected


@pytest.mark.parametrize("text", ["19", "19-19", "19-22-23", "abc"])
def test_parse_time_range_rejects_invalid_notation(text: str) -> None:
    assert parse_time_range(text) is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [("1", 1), (str(config.MAX_PLAYERS_LIMIT), config.MAX_PLAYERS_LIMIT)],
)
def test_parse_players_accepts_values_within_limits(text: str, expected: int) -> None:
    assert parse_players(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "0",
        str(config.MAX_PLAYERS_LIMIT + 1),
        "-1",
        "десять",
        "1.5",
    ],
)
def test_parse_players_rejects_out_of_range_and_non_numeric(text: str) -> None:
    assert parse_players(text) is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("15000", 15000),
        ("15 000", 15000),
        ("15 000 тг", 15000),
        ("15000₸", 15000),
        ("0", 0),
    ],
)
def test_parse_price_accepts_integer_tenge_with_currency(text: str, expected: int) -> None:
    assert parse_price(text) == expected


@pytest.mark.parametrize("text", ["", "бесплатно", "-5", str(config.MAX_PRICE + 1)])
def test_parse_price_rejects_invalid_or_too_large_input(text: str) -> None:
    assert parse_price(text) is None


def test_clean_text_collapses_spaces() -> None:
    assert clean_text("  мяч   в  ворота  ", 100) == "мяч в ворота"


def test_clean_text_keeps_line_breaks() -> None:
    assert clean_text("правило  одно\n  правило два ", 100) == "правило одно\nправило два"


@pytest.mark.parametrize("text", ["", "   ", "\n", "a" * 101])
def test_clean_text_returns_none_for_empty_or_too_long(text: str) -> None:
    assert clean_text(text, 100) is None


def test_clean_text_accepts_text_of_exact_limit() -> None:
    assert clean_text("a" * 100, 100) == "a" * 100


@pytest.mark.parametrize(
    ("number", "expected"),
    [
        (1, "место"),
        (2, "места"),
        (5, "мест"),
        (11, "мест"),
        (14, "мест"),
        (21, "место"),
        (22, "места"),
        (25, "мест"),
        (111, "мест"),
        (112, "мест"),
        (0, "мест"),
    ],
)
def test_plural_picks_russian_form_for_number(number: int, expected: str) -> None:
    assert plural(number, "место", "места", "мест") == expected


@pytest.mark.parametrize(
    ("number", "expected"), [(1, "1 место"), (22, "22 места"), (25, "25 мест")]
)
def test_count_joins_number_and_form(number: int, expected: str) -> None:
    assert count(number, "место", "места", "мест") == expected


@pytest.mark.parametrize(
    ("field_price", "people", "expected"),
    [(100, 3, 34), (1, 200, 1), (0, 5, 0), (None, 5, None), (100, 0, None)],
)
def test_share_rounds_up_and_requires_price_and_people(
    field_price: int | None, people: int, expected: int | None
) -> None:
    assert share(field_price, people) == expected


@given(
    st.integers(min_value=0, max_value=10_000_000),
    st.integers(min_value=1, max_value=200),
)
def test_share_is_minimal_covering_amount_per_person(price: int, people: int) -> None:
    result = share(price, people)
    assert result is not None
    assert result * people >= price
    assert (result - 1) * people < price


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("https://2gis.kz/almaty/geo/7003", "https://2gis.kz/almaty/geo/7003"),
        ("Поле «Арена»\nhttps://go.2gis.com/abc12.", "https://go.2gis.com/abc12"),
        ("https://maps.app.goo.gl/AbC", "https://maps.app.goo.gl/AbC"),
        ("https://www.google.com/maps/place/x", "https://www.google.com/maps/place/x"),
        ("https://maps.google.com/?q=1,2", "https://maps.google.com/?q=1,2"),
        ("https://yandex.kz/maps/-/CDabc", "https://yandex.kz/maps/-/CDabc"),
        ("https://maps.apple.com/?ll=43,76", "https://maps.apple.com/?ll=43,76"),
        ("https://2gis.kz/search/Поле", "https://2gis.kz/search/%D0%9F%D0%BE%D0%BB%D0%B5"),
        ("43.238949, 76.889709", "43.238949,76.889709"),
        ("-33.9 18.4", "-33.900000,18.400000"),
        ("Абая 10,\nАлматы", "Абая 10, Алматы"),
    ],
)
def test_map_point_is_a_link_coordinates_or_an_exact_address(text: str, expected: str) -> None:
    assert parse_map_point(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "",
        "поле за школой",
        "15",
        "143.2, 276.8",
        "https://example.com/maps",
        "https://www.google.com/url?q=https://example.com",
        "https://2gis.kz.example.com/geo/1",
        "https://2gis.kz@example.com/",
        "https://example.com\\@2gis.kz/",
        "https://[2gis.kz/",
        "ftp://2gis.kz/1",
        "https://2gis.kz/" + "a" * 1000,
        "Абая 10 " + "а" * 100,
    ],
)
def test_map_point_is_not_guessed(text: str) -> None:
    assert parse_map_point(text) is None


FRIDAY = date(2027, 1, 1)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("16 января", date(2027, 1, 16)),
        ("сб, 16 января", date(2027, 1, 16)),
        ("16 Января (суббота)", date(2027, 1, 16)),
        ("в субботу, 16-го января 2027 г.", date(2027, 1, 16)),
        ("16 янв.", date(2027, 1, 16)),
        ("16.01", date(2027, 1, 16)),
        ("16.1.27", date(2027, 1, 16)),
        ("16/01/2027", date(2027, 1, 16)),
        ("2027-01-16", date(2027, 1, 16)),
        ("16", date(2027, 1, 16)),
        ("16 числа", date(2027, 1, 16)),
        ("суббота", date(2027, 1, 2)),
        ("в эту субботу", date(2027, 1, 2)),
        ("в пятницу", FRIDAY),
        ("чт", date(2027, 1, 7)),
        ("Сегодня", FRIDAY),
        ("завтра", date(2027, 1, 2)),
        ("Завтра, 2 января", date(2027, 1, 2)),
        ("послезавтра, вс", date(2027, 1, 3)),
        ("31 декабря", date(2027, 12, 31)),
        ("31.12.2026", date(2026, 12, 31)),
    ],
)
def test_day_can_be_written_in_many_ways(text: str, expected: date) -> None:
    written = parse_day(text, FRIDAY)
    assert written is not None
    assert written.day == expected


@pytest.mark.parametrize(
    "text",
    [
        "",
        "скоро",
        "30 февраля",
        "32",
        "0",
        "16 попугаев",
        "16.13",
        "в следующую субботу",
        "сб или вс",
        "16 января 19:00",
        "5 января 0000",
    ],
)
def test_unclear_day_is_not_guessed(text: str) -> None:
    assert parse_day(text, FRIDAY) is None


@pytest.mark.parametrize(
    ("text", "today", "expected"),
    [
        ("5 января", date(2026, 12, 28), date(2027, 1, 5)),
        ("5", date(2026, 12, 28), date(2027, 1, 5)),
        ("27 декабря", date(2026, 12, 28), date(2026, 12, 27)),
        ("31", date(2027, 2, 1), date(2027, 3, 31)),
        ("29 февраля", date(2027, 12, 20), date(2028, 2, 29)),
    ],
)
def test_day_without_a_year_is_the_nearest_one(text: str, today: date, expected: date) -> None:
    written = parse_day(text, today)
    assert written is not None
    assert written.day == expected


def test_named_weekday_is_kept_to_compare_with_the_date() -> None:
    written = parse_day("пт, 16 января", FRIDAY)
    assert written is not None
    assert (written.day.weekday(), written.weekday) == (5, 4)


@pytest.mark.parametrize("text", ["3\u0664", "1" * 50, "-5", "...", "2027-02-30"])
def test_strange_day_does_not_break_anything(text: str) -> None:
    assert parse_day(text, FRIDAY) is None


@pytest.mark.parametrize(
    ("today", "days"),
    [
        (date(2027, 1, 1), [1, 2, 3]),  # пятница
        (date(2027, 1, 2), [2, 3]),  # суббота
        (date(2027, 1, 3), [3, 4, 9]),  # воскресенье
        (date(2027, 1, 4), [4, 5, 9, 10]),  # понедельник
    ],
)
def test_quick_days_do_not_repeat(today: date, days: list[int]) -> None:
    assert [day.day for day in suggested_days(today)] == days
