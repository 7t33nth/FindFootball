"""Источник текущего времени. В тестах подменяется, чтобы не ждать по-настоящему."""

from datetime import UTC, datetime
from typing import Protocol


class Clock(Protocol):
    def now(self) -> datetime:
        """Текущее время в UTC."""


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)
