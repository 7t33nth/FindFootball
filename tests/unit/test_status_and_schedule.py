from datetime import UTC, date, datetime, time, timedelta
from itertools import product
from typing import Final

import pytest

from app.domain.schedule import (
    auto_finish_at,
    confirm_deadline,
    end_after,
    from_local,
    gathering_deadline,
    last_call_at,
    start_in_window,
    to_local,
)
from app.domain.status import (
    Actor,
    ForbiddenTransition,
    GameStatus,
    can_move,
    ensure_transition,
    initial_status,
    next_auto_status,
)

ALLOWED: Final[set[tuple[GameStatus, GameStatus, Actor]]] = {
    (GameStatus.GATHERING, GameStatus.FIELD_SEARCH, Actor.BOT),
    (GameStatus.GATHERING, GameStatus.FIELD_SEARCH, Actor.AUTHOR),
    (GameStatus.FIELD_SEARCH, GameStatus.GATHERING, Actor.BOT),
    (GameStatus.FIELD_SEARCH, GameStatus.CONFIRMED, Actor.BOOKER),
    (GameStatus.RECRUITING, GameStatus.CONFIRMED, Actor.BOT),
    (GameStatus.CONFIRMED, GameStatus.RECRUITING, Actor.BOT),
    (GameStatus.CONFIRMED, GameStatus.FIELD_SEARCH, Actor.BOOKER),
    (GameStatus.RECRUITING, GameStatus.GATHERING, Actor.BOOKER),
    (GameStatus.RECRUITING, GameStatus.FINISHED, Actor.AUTHOR),
    (GameStatus.RECRUITING, GameStatus.FINISHED, Actor.BOT),
    (GameStatus.CONFIRMED, GameStatus.FINISHED, Actor.AUTHOR),
    (GameStatus.CONFIRMED, GameStatus.FINISHED, Actor.BOT),
    (GameStatus.GATHERING, GameStatus.CANCELLED, Actor.AUTHOR),
    (GameStatus.GATHERING, GameStatus.CANCELLED, Actor.BOT),
    (GameStatus.FIELD_SEARCH, GameStatus.CANCELLED, Actor.AUTHOR),
    (GameStatus.FIELD_SEARCH, GameStatus.CANCELLED, Actor.BOT),
    (GameStatus.RECRUITING, GameStatus.CANCELLED, Actor.AUTHOR),
    (GameStatus.CONFIRMED, GameStatus.CANCELLED, Actor.AUTHOR),
}

ALL_COMBINATIONS: Final[list[tuple[GameStatus, GameStatus, Actor]]] = list(
    product(GameStatus, GameStatus, Actor)
)


def test_ensure_transition_allows_exactly_allowed_table_and_forbids_rest() -> None:
    for old, new, actor in ALL_COMBINATIONS:
        if (old, new, actor) in ALLOWED:
            ensure_transition(old, new, actor)
        else:
            with pytest.raises(ForbiddenTransition):
                ensure_transition(old, new, actor)


def test_can_move_agrees_with_allowed_table() -> None:
    for old, new, actor in ALL_COMBINATIONS:
        assert can_move(old, new, actor) is ((old, new, actor) in ALLOWED)


def test_forbidden_transition_carries_old_new_and_actor() -> None:
    with pytest.raises(ForbiddenTransition) as excinfo:
        ensure_transition(GameStatus.FINISHED, GameStatus.RECRUITING, Actor.AUTHOR)
    assert excinfo.value.old is GameStatus.FINISHED
    assert excinfo.value.new is GameStatus.RECRUITING
    assert excinfo.value.actor is Actor.AUTHOR


def test_initial_status_with_field_is_recruiting() -> None:
    assert initial_status(True) is GameStatus.RECRUITING


def test_initial_status_without_field_is_gathering() -> None:
    assert initial_status(False) is GameStatus.GATHERING


@pytest.mark.parametrize(
    ("status", "people", "min_players", "expected"),
    [
        (GameStatus.GATHERING, 10, 10, GameStatus.FIELD_SEARCH),
        (GameStatus.GATHERING, 9, 10, None),
        (GameStatus.FIELD_SEARCH, 9, 10, GameStatus.GATHERING),
        (GameStatus.FIELD_SEARCH, 10, 10, None),
        (GameStatus.RECRUITING, 10, 10, GameStatus.CONFIRMED),
        (GameStatus.RECRUITING, 50, 10, GameStatus.CONFIRMED),
        (GameStatus.RECRUITING, 9, 10, None),
        (GameStatus.CONFIRMED, 9, 10, GameStatus.RECRUITING),
        (GameStatus.CONFIRMED, 10, 10, None),
        (GameStatus.FIELD_SEARCH, 0, None, GameStatus.GATHERING),
        (GameStatus.FIELD_SEARCH, 1, None, None),
        (GameStatus.RECRUITING, 50, None, None),
        (GameStatus.CONFIRMED, 0, None, None),
        (GameStatus.GATHERING, 0, None, None),
        (GameStatus.FINISHED, 10, 10, None),
        (GameStatus.CANCELLED, 10, 10, None),
        (GameStatus.FINISHED, 0, None, None),
        (GameStatus.CANCELLED, 0, None, None),
    ],
)
def test_next_auto_status_table(
    status: GameStatus, people: int, min_players: int | None, expected: GameStatus | None
) -> None:
    assert next_auto_status(status, people, min_players) is expected


def test_from_local_converts_almaty_time_to_utc() -> None:
    assert from_local(date(2027, 1, 15), time(19, 0)) == datetime(2027, 1, 15, 14, 0, tzinfo=UTC)


def test_to_local_returns_almaty_wall_clock() -> None:
    local = to_local(datetime(2027, 1, 15, 14, 0, tzinfo=UTC))
    assert local.date() == date(2027, 1, 15)
    assert local.hour == 19
    assert local.minute == 0
    assert local.utcoffset() == timedelta(hours=5)


def test_end_after_same_evening_state_same_day() -> None:
    start = from_local(date(2027, 1, 15), time(19, 0))
    assert end_after(start, time(21, 0)) == datetime(2027, 1, 15, 16, 0, tzinfo=UTC)


def test_end_after_past_midnight_rolls_to_next_day() -> None:
    start = from_local(date(2027, 1, 15), time(19, 0))
    assert end_after(start, time(1, 0)) == datetime(2027, 1, 15, 20, 0, tzinfo=UTC)


def test_end_after_equal_to_start_rolls_to_next_day() -> None:
    start = from_local(date(2027, 1, 15), time(19, 0))
    assert end_after(start, time(19, 0)) == datetime(2027, 1, 16, 14, 0, tzinfo=UTC)


def test_start_in_window_evening_uses_same_day() -> None:
    window_start = from_local(date(2027, 1, 15), time(19, 0))
    window_end = from_local(date(2027, 1, 15), time(22, 0))
    assert start_in_window(window_start, window_end, time(20, 0)) == datetime(
        2027, 1, 15, 15, 0, tzinfo=UTC
    )


def test_start_in_window_outside_time_still_same_day() -> None:
    window_start = from_local(date(2027, 1, 15), time(19, 0))
    window_end = from_local(date(2027, 1, 15), time(22, 0))
    assert start_in_window(window_start, window_end, time(23, 0)) == datetime(
        2027, 1, 15, 18, 0, tzinfo=UTC
    )


def test_start_in_window_across_midnight_uses_next_day() -> None:
    window_start = from_local(date(2027, 1, 15), time(22, 0))
    window_end = from_local(date(2027, 1, 16), time(2, 0))
    assert start_in_window(window_start, window_end, time(0, 30)) == datetime(
        2027, 1, 15, 19, 30, tzinfo=UTC
    )


def test_confirm_deadline_far_away_gives_full_confirm_window() -> None:
    now = datetime(2027, 1, 10, 0, 0, tzinfo=UTC)
    game = datetime(2027, 1, 15, 14, 0, tzinfo=UTC)
    assert confirm_deadline(now, game, game) == datetime(2027, 1, 11, 0, 0, tzinfo=UTC)


def test_confirm_deadline_within_day_caps_at_three_hours_before_start() -> None:
    now = datetime(2027, 1, 15, 4, 0, tzinfo=UTC)
    game = datetime(2027, 1, 15, 14, 0, tzinfo=UTC)
    assert confirm_deadline(now, game, game) == datetime(2027, 1, 15, 11, 0, tzinfo=UTC)


def test_confirm_deadline_none_when_old_start_is_too_close() -> None:
    now = datetime(2027, 1, 15, 12, 0, tzinfo=UTC)
    old_start = datetime(2027, 1, 15, 14, 0, tzinfo=UTC)
    new_start = datetime(2027, 1, 17, 14, 0, tzinfo=UTC)
    assert confirm_deadline(now, old_start, new_start) is None


def test_confirm_deadline_none_when_new_start_is_too_close() -> None:
    now = datetime(2027, 1, 15, 12, 0, tzinfo=UTC)
    old_start = datetime(2027, 1, 20, 14, 0, tzinfo=UTC)
    new_start = datetime(2027, 1, 15, 14, 0, tzinfo=UTC)
    assert confirm_deadline(now, old_start, new_start) is None


def test_last_call_at_for_day_long_deadline_is_two_hours_before() -> None:
    now = datetime(2027, 1, 10, 0, 0, tzinfo=UTC)
    deadline = datetime(2027, 1, 11, 0, 0, tzinfo=UTC)
    assert last_call_at(now, deadline) == datetime(2027, 1, 10, 22, 0, tzinfo=UTC)


def test_last_call_at_for_short_deadline_is_midpoint() -> None:
    now = datetime(2027, 1, 10, 0, 0, tzinfo=UTC)
    deadline = datetime(2027, 1, 10, 1, 0, tzinfo=UTC)
    assert last_call_at(now, deadline) == datetime(2027, 1, 10, 0, 30, tzinfo=UTC)


def test_gathering_deadline_three_days_ahead_is_day_before() -> None:
    now = datetime(2027, 1, 15, 0, 0, tzinfo=UTC)
    window_start = datetime(2027, 1, 18, 14, 0, tzinfo=UTC)
    assert gathering_deadline(window_start, now) == datetime(2027, 1, 17, 14, 0, tzinfo=UTC)


def test_gathering_deadline_ten_hours_ahead_is_three_hours_before() -> None:
    now = datetime(2027, 1, 15, 0, 0, tzinfo=UTC)
    window_start = datetime(2027, 1, 15, 10, 0, tzinfo=UTC)
    assert gathering_deadline(window_start, now) == datetime(2027, 1, 15, 7, 0, tzinfo=UTC)


def test_gathering_deadline_exactly_one_day_ahead_is_three_hours_before() -> None:
    now = datetime(2027, 1, 15, 0, 0, tzinfo=UTC)
    window_start = datetime(2027, 1, 16, 0, 0, tzinfo=UTC)
    assert gathering_deadline(window_start, now) == datetime(2027, 1, 15, 21, 0, tzinfo=UTC)


def test_auto_finish_at_uses_explicit_end() -> None:
    starts_at = from_local(date(2027, 1, 15), time(19, 0))
    ends_at = from_local(date(2027, 1, 15), time(21, 0))
    assert auto_finish_at(starts_at, ends_at) == datetime(2027, 1, 15, 16, 0, tzinfo=UTC)


def test_auto_finish_at_without_end_is_next_day_ten_local() -> None:
    starts_at = from_local(date(2027, 1, 15), time(19, 0))
    assert auto_finish_at(starts_at, None) == datetime(2027, 1, 16, 5, 0, tzinfo=UTC)


def test_auto_finish_at_without_end_after_midnight_is_next_calendar_day() -> None:
    starts_at = from_local(date(2027, 1, 16), time(0, 30))
    assert auto_finish_at(starts_at, None) == datetime(2027, 1, 17, 5, 0, tzinfo=UTC)
