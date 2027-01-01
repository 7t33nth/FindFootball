"""Условия игры: то, что задаёт и меняет автор."""

from __future__ import annotations

from dataclasses import dataclass, fields, replace
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from typing import Any, Self

from app import config
from app.domain import schedule


class TermsProblem(StrEnum):
    MIN_ABOVE_MAX = "min_above_max"
    START_IN_PAST = "start_in_past"
    WINDOW_TOO_SOON = "window_too_soon"


@dataclass(frozen=True, slots=True, kw_only=True)
class Terms:
    has_field: bool
    min_players: int | None = None
    max_players: int | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    window_start: datetime | None = None
    window_end: datetime | None = None
    place: str | None = None
    map_point: str | None = None
    district: str | None = None
    field_price: int | None = None
    approx_price: int | None = None
    rules: str | None = None

    def problem(self, now: datetime, before: Terms | None = None) -> TermsProblem | None:
        """Что мешает опубликовать или сохранить. Время проверяется, только если оно новое."""
        if (
            self.min_players is not None
            and self.max_players is not None
            and self.min_players > self.max_players
        ):
            return TermsProblem.MIN_ABOVE_MAX
        if self.has_field:
            new_start = before is None or before.starts_at != self.starts_at
            if new_start and self.starts_at is not None and self.starts_at <= now:
                return TermsProblem.START_IN_PAST
            return None
        new_window = before is None or before.window_start != self.window_start
        if (
            new_window
            and self.window_start is not None
            and self.window_start - now < config.GATHERING_MIN_LEAD
        ):
            return TermsProblem.WINDOW_TOO_SOON
        return None

    def changed_from(self, old: Terms) -> dict[str, Any]:
        """Поля, которые отличаются, с новыми значениями."""
        return {
            field.name: getattr(self, field.name)
            for field in fields(self)
            if getattr(self, field.name) != getattr(old, field.name)
        }


@dataclass(frozen=True, slots=True, kw_only=True)
class Draft:
    """Ответы автора в том виде, как он их вводит: день и время по Алматы отдельно.

    У игры без поля `start` и `end` задают промежуток, в который удобно играть.
    """

    has_field: bool = True
    min_players: int | None = None
    max_players: int | None = None
    day: date | None = None
    start: time | None = None
    end: time | None = None
    place: str | None = None
    map_point: str | None = None
    district: str | None = None
    field_price: int | None = None
    approx_price: int | None = None
    rules: str | None = None

    def with_values(self, **values: Any) -> Self:
        return replace(self, **values)

    def terms(self) -> Terms:
        """Собирает условия. Вызывать, когда день и время уже известны."""
        if self.day is None or self.start is None:
            raise ValueError("День и время ещё не указаны")
        start = schedule.from_local(self.day, self.start)
        end = None if self.end is None else schedule.end_after(start, self.end)
        shared: dict[str, Any] = {
            "min_players": self.min_players,
            "max_players": self.max_players,
            "rules": self.rules,
        }
        if self.has_field:
            return Terms(
                has_field=True,
                starts_at=start,
                ends_at=end,
                place=self.place,
                map_point=self.map_point,
                field_price=self.field_price,
                **shared,
            )
        return Terms(
            has_field=False,
            window_start=start,
            window_end=end,
            district=self.district,
            approx_price=self.approx_price,
            **shared,
        )

    @classmethod
    def from_terms(cls, terms: Terms) -> Self:
        start, end = (
            (terms.starts_at, terms.ends_at)
            if terms.has_field
            else (terms.window_start, terms.window_end)
        )
        local_start = None if start is None else schedule.to_local(start)
        return cls(
            has_field=terms.has_field,
            min_players=terms.min_players,
            max_players=terms.max_players,
            day=None if local_start is None else local_start.date(),
            start=None if local_start is None else local_start.time(),
            end=None if end is None else schedule.to_local(end).time(),
            place=terms.place,
            map_point=terms.map_point,
            district=terms.district,
            field_price=terms.field_price,
            approx_price=terms.approx_price,
            rules=terms.rules,
        )

    def to_dict(self) -> dict[str, Any]:
        """Вид, в котором черновик лежит в базе."""
        result: dict[str, Any] = {field.name: getattr(self, field.name) for field in fields(self)}
        for name in ("day", "start", "end"):
            if result[name] is not None:
                result[name] = result[name].isoformat()
        return result

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        values = dict(data)
        if values.get("day") is not None:
            values["day"] = date.fromisoformat(values["day"])
        for name in ("start", "end"):
            if values.get(name) is not None:
                values[name] = time.fromisoformat(values[name])
        return cls(**values)


def suggested_days(today: date) -> list[date]:
    """Дни для быстрых кнопок: сегодня, завтра и ближайшие выходные. Остальные пишут текстом."""
    saturday, sunday = (today + timedelta(days=(day - today.weekday()) % 7) for day in (5, 6))
    return sorted({today, today + timedelta(days=1), saturday, sunday})


def last_day(today: date) -> date:
    return today + timedelta(days=config.DAYS_AHEAD)
