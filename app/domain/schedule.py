"""Сроки: когда подтвердить, когда напомнить, когда закрыть. Всё в UTC, если не сказано иное."""

from datetime import UTC, date, datetime, time, timedelta

from app import config


def to_local(moment: datetime) -> datetime:
    return moment.astimezone(config.TIMEZONE)


def from_local(day: date, at: time) -> datetime:
    """Время по Алматы, переведённое в UTC."""
    return datetime.combine(day, at, tzinfo=config.TIMEZONE).astimezone(UTC)


def end_after(start: datetime, at: time) -> datetime:
    """Время окончания: если оно не позже начала, это уже следующий день."""
    local = to_local(start)
    end = from_local(local.date(), at)
    return end if end > start else from_local(local.date() + timedelta(days=1), at)


def start_in_window(window_start: datetime, window_end: datetime, at: time) -> datetime:
    """Начало игры в день промежутка. Промежуток через полночь захватывает и следующий день."""
    day = to_local(window_start).date()
    same_day = from_local(day, at)
    next_day = from_local(day + timedelta(days=1), at)
    if same_day < window_start and next_day <= window_end:
        return next_day
    return same_day


def confirm_deadline(now: datetime, old_start: datetime, new_start: datetime) -> datetime | None:
    """До какого времени нужно подтвердить участие. None: поздно, бот только уведомляет."""
    latest = new_start - config.CONFIRM_LATEST
    if now >= latest or now >= old_start - config.CONFIRM_LATEST:
        return None
    return min(now + config.CONFIRM_WINDOW, latest)


def last_call_at(now: datetime, deadline: datetime) -> datetime:
    """Когда напомнить о подтверждении ещё раз. Для короткого срока берём середину."""
    return max(deadline - config.CONFIRM_LAST_CALL, now + (deadline - now) / 2)


def gathering_deadline(window_start: datetime, now: datetime) -> datetime:
    """Крайний срок «Сбора»: за сутки, а если сутки не помещаются, за 3 часа."""
    deadline = window_start - config.GATHERING_DEADLINE
    if deadline <= now:
        deadline = window_start - config.GATHERING_DEADLINE_SHORT
    return deadline


def auto_finish_at(starts_at: datetime, ends_at: datetime | None) -> datetime:
    """Когда бот сам считает игру прошедшей."""
    if ends_at is not None:
        return ends_at
    return from_local(to_local(starts_at).date() + timedelta(days=1), config.AUTO_FINISH_TIME)
