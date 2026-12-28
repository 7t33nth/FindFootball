from datetime import UTC, datetime, timedelta

from app import config
from app.domain.attendance import Arrival, Refusal, unreplaced


def dt(seconds: int = 0) -> datetime:
    base = datetime(2023, 1, 1, 12, 0, 0, tzinfo=UTC)
    return base + timedelta(seconds=seconds)


def make_refusal(user_id: int, offset: timedelta) -> Refusal:
    return Refusal(user_id=user_id, at=dt() + offset)


def make_arrival(offset: timedelta, seats: int) -> Arrival:
    return Arrival(at=dt() + offset, seats=seats)


def test_no_refusals_returns_empty_set() -> None:
    starts = dt()
    assert unreplaced(starts, [], []) == set()


def test_refusal_before_three_hours_not_counted() -> None:
    starts = dt()
    early = make_refusal(1, -(config.LATE_REFUSAL + timedelta(seconds=1)))
    assert unreplaced(starts, [early], []) == set()


def test_refusal_exactly_three_hours_before_not_counted() -> None:
    starts = dt()
    exact = make_refusal(2, -config.LATE_REFUSAL)
    assert unreplaced(starts, [exact], []) == set()


def test_refusal_one_second_later_than_three_hours_is_counted() -> None:
    starts = dt()
    late = make_refusal(3, -config.LATE_REFUSAL + timedelta(seconds=1))
    assert unreplaced(starts, [late], []) == {3}


def test_late_refusal_without_arrivals_is_counted() -> None:
    starts = dt()
    late = make_refusal(4, -timedelta(hours=2))
    assert unreplaced(starts, [late], []) == {4}


def test_arrival_before_refusal_does_not_replace() -> None:
    starts = dt()
    arrival = make_arrival(timedelta(hours=-1), seats=1)
    refusal = make_refusal(5, -timedelta(hours=2))
    # arrival occurs after refusal, so it replaces the refusal
    assert unreplaced(starts, [refusal], [arrival]) == set()


def test_arrival_at_same_moment_or_later_replaces_refusal() -> None:
    starts = dt()
    arrival_same = make_arrival(timedelta(hours=-2), seats=1)
    refusal = make_refusal(6, -timedelta(hours=2))
    assert unreplaced(starts, [refusal], [arrival_same]) == set()

    arrival_later = make_arrival(timedelta(hours=-1, minutes=30), seats=1)
    assert unreplaced(starts, [refusal], [arrival_later]) == set()


def test_two_refusals_one_arrival_covers_first_only() -> None:
    starts = dt()
    r1 = make_refusal(7, -timedelta(hours=2, minutes=30))
    r2 = make_refusal(8, -timedelta(hours=2))
    arrival = make_arrival(timedelta(hours=-2, minutes=15), seats=1)
    assert unreplaced(starts, [r1, r2], [arrival]) == {8}


def test_arrival_with_two_seats_covers_two_refusals() -> None:
    starts = dt()
    r1 = make_refusal(9, -timedelta(hours=2, minutes=45))
    r2 = make_refusal(10, -timedelta(hours=2, minutes=30))
    arrival = make_arrival(timedelta(hours=-2, minutes=40), seats=2)
    assert unreplaced(starts, [r1, r2], [arrival]) == set()


def test_arrival_between_two_refusals_covers_first_only() -> None:
    starts = dt()
    r1 = make_refusal(11, -timedelta(hours=2, minutes=50))
    r2 = make_refusal(12, -timedelta(hours=2, minutes=20))
    arrival = make_arrival(timedelta(hours=-2, minutes=45), seats=1)
    assert unreplaced(starts, [r1, r2], [arrival]) == {12}


def test_refusal_after_start_counts() -> None:
    starts = dt()
    late = make_refusal(13, timedelta(minutes=10))
    assert unreplaced(starts, [late], []) == {13}


def test_complex_mix_of_refusals_and_arrivals() -> None:
    starts = dt()
    refusals: list[Refusal] = [
        make_refusal(14, -timedelta(hours=2, minutes=55)),  # late
        make_refusal(15, -timedelta(hours=2, minutes=30)),  # late
        make_refusal(16, -timedelta(hours=1, minutes=0)),  # late
        make_refusal(17, timedelta(minutes=5)),  # after start
    ]
    arrivals: list[Arrival] = [
        make_arrival(timedelta(hours=-2, minutes=50), seats=1),
        make_arrival(timedelta(hours=-2, minutes=20), seats=2),
    ]
    # Expected: 14 covered, 15 covered, 16 uncovered, 17 uncovered
    assert unreplaced(starts, refusals, arrivals) == {16, 17}
