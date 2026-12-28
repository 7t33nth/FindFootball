"""Все сервисы вместе. Обработчики получают их одним объектом."""

from dataclasses import dataclass

from app.db.session import Sessions
from app.domain.clock import Clock
from app.services.attendance import AttendanceService
from app.services.booking import BookingService
from app.services.cards import CardService
from app.services.games import GameService
from app.services.invites import InviteService
from app.services.outbox import OutboxService
from app.services.people import PeopleService
from app.services.privacy import PrivacyService
from app.services.signups import SignupService
from app.services.stats import StatsService
from app.services.timekeeper import Timekeeper


@dataclass(frozen=True, slots=True)
class Services:
    people: PeopleService
    games: GameService
    signups: SignupService
    invites: InviteService
    booking: BookingService
    attendance: AttendanceService
    stats: StatsService
    privacy: PrivacyService
    cards: CardService
    outbox: OutboxService
    timekeeper: Timekeeper


def build_services(sessions: Sessions, clock: Clock) -> Services:
    return Services(
        people=PeopleService(sessions),
        games=GameService(sessions, clock),
        signups=SignupService(sessions, clock),
        invites=InviteService(sessions, clock),
        booking=BookingService(sessions, clock),
        attendance=AttendanceService(sessions, clock),
        stats=StatsService(sessions),
        privacy=PrivacyService(sessions, clock),
        cards=CardService(sessions),
        outbox=OutboxService(sessions, clock),
        timekeeper=Timekeeper(sessions, clock),
    )
