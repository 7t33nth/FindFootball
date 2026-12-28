"""Все сервисы вместе. Обработчики получают их одним объектом."""

from dataclasses import dataclass

from app.db.session import Sessions
from app.domain.clock import Clock
from app.services.people import PeopleService


@dataclass(frozen=True, slots=True)
class Services:
    people: PeopleService


def build_services(sessions: Sessions, clock: Clock) -> Services:
    return Services(people=PeopleService(sessions))
