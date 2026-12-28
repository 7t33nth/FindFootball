from datetime import time

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app import config
from app.domain.money import share
from app.domain.parsing import clean_text, parse_players, parse_price, parse_time, parse_time_range
from app.domain.plural import count, plural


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
