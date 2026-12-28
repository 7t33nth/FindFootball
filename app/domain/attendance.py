"""Кто не пришёл: поздние отказы, чьё место осталось пустым."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from app import config


@dataclass(frozen=True, slots=True)
class Refusal:
    user_id: int
    at: datetime


@dataclass(frozen=True, slots=True)
class Arrival:
    """Кто занял места в составе и сколько их было вместе с гостями."""

    at: datetime
    seats: int


def unreplaced(
    starts_at: datetime, refusals: Sequence[Refusal], arrivals: Sequence[Arrival]
) -> set[int]:
    """Люди, которые отказались меньше чем за три часа и никого не осталось вместо них.

    Одно занятое место закрывает один отказ. Раннему отказу достаётся первое подходящее.
    """
    late = sorted(
        (refusal for refusal in refusals if refusal.at > starts_at - config.LATE_REFUSAL),
        key=lambda refusal: refusal.at,
    )
    free = sorted(arrival.at for arrival in arrivals for _ in range(arrival.seats))
    missing = set()
    for refusal in late:
        replacement = next((at for at in free if at >= refusal.at), None)
        if replacement is None:
            missing.add(refusal.user_id)
        else:
            free.remove(replacement)
    return missing
