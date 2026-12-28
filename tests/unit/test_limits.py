from bisect import bisect_left

from hypothesis import given
from hypothesis import strategies as st

from app.telegram.limits import RateLimiter

GROUPS = (-1, -2, -3)
PEOPLE = tuple(range(1, 60))


def busiest(slots: list[float], seconds: float) -> int:
    """Больше всего отправок в любом промежутке такой длины."""
    ordered = sorted(slots)
    return max(bisect_left(ordered, start + seconds) - index for index, start in enumerate(ordered))


@given(
    st.lists(st.tuples(st.sampled_from(GROUPS + PEOPLE), st.floats(0, 5)), min_size=1, max_size=400)
)
def test_no_limit_is_ever_exceeded(requests: list[tuple[int, float]]) -> None:
    limiter, now = RateLimiter(), 0.0
    slots: dict[int, list[float]] = {}
    for chat_id, passed in requests:
        now += passed
        slot = limiter.reserve(chat_id, now)
        assert slot >= now
        slots.setdefault(chat_id, []).append(slot)
    assert busiest([slot for chat in slots.values() for slot in chat], 1) <= 30
    for chat_id, sent in slots.items():
        assert busiest(sent, 1) == 1
        if chat_id < 0:
            assert busiest(sent, 60) <= 20


def test_pause_moves_only_its_own_chat() -> None:
    limiter = RateLimiter()
    limiter.pause(-1, until=30)
    assert limiter.reserve(-1, now=10) == 30
    assert limiter.reserve(-2, now=10) == 10
