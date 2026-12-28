"""Понятные отказы: действие не выполнено, и человеку надо объяснить почему."""

from enum import StrEnum


class Reason(StrEnum):
    GAME_NOT_FOUND = "game_not_found"
    GAME_CANCELLED = "game_cancelled"
    GAME_FINISHED = "game_finished"
    GAME_CHANGED = "game_changed"
    NO_ACCESS = "no_access"
    NOT_AUTHOR = "not_author"
    NOT_IN_SQUAD = "not_in_squad"
    FULL = "full"
    NO_GUESTS = "no_guests"
    QUEUE_WITHOUT_GUESTS = "queue_without_guests"
    CHAT_NOT_FOUND = "chat_not_found"
    MIN_ABOVE_MAX = "min_above_max"
    START_IN_PAST = "start_in_past"
    WINDOW_TOO_SOON = "window_too_soon"
    MAX_BELOW_SQUAD = "max_below_squad"
    NOTHING_CHANGED = "nothing_changed"
    INVITE_EXISTS = "invite_exists"
    INVITE_PENDING = "invite_pending"
    INVITE_REJECTED = "invite_rejected"
    TOO_MANY_CHATS = "too_many_chats"
    INVITE_ANSWERED = "invite_answered"
    NOT_GATHERING = "not_gathering"
    MINIMUM_DECIDES = "minimum_decides"
    NOBODY_SIGNED_UP = "nobody_signed_up"
    NOT_ENOUGH_PEOPLE = "not_enough_people"
    NOT_SEARCHING = "not_searching"
    BOOKING_TAKEN = "booking_taken"
    BOOKING_EXPIRED = "booking_expired"
    BOOKING_NOT_NOW = "booking_not_now"
    NOT_BOOKER = "not_booker"
    GAME_STARTED = "game_started"
    GAME_NOT_STARTED = "game_not_started"
    ATTENDANCE_CLOSED = "attendance_closed"


class Refusal(Exception):
    def __init__(self, reason: Reason) -> None:
        super().__init__(reason.value)
        self.reason = reason
