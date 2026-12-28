"""Разбор того, что человек ввёл текстом. Непонятный ввод даёт None."""

import re
from datetime import time

from app import config

_TIME = re.compile(r"(\d{1,2})(?:\s*[:.]\s*(\d{2})|(\d{2}))?")
_RANGE_SEPARATORS = re.compile(r"\s*(?:-|–|—|\bдо\b)\s*|\s+")
_CURRENCY = re.compile(r"(тенге|тнг|тг|₸|kzt)\.?$")


def parse_time(text: str) -> time | None:
    """Понимает 19:00, 19.00, 1900 и 19."""
    match = _TIME.fullmatch(text.strip())
    if match is None:
        return None
    hour = int(match[1])
    minute = int(match[2] or match[3] or 0)
    if hour == 24 and minute == 0:
        hour = 0
    if hour > 23 or minute > 59:
        return None
    return time(hour, minute)


def parse_time_range(text: str) -> tuple[time, time] | None:
    """Понимает «19:00-22:00», «19 22», «с 19 до 22»."""
    cleaned = re.sub(r"^с\s+", "", text.strip().lower())
    parts = [part for part in _RANGE_SEPARATORS.split(cleaned) if part]
    if len(parts) != 2:
        return None
    start, end = parse_time(parts[0]), parse_time(parts[1])
    if start is None or end is None or start == end:
        return None
    return start, end


def parse_players(text: str) -> int | None:
    """Число людей от 1 до разумного предела."""
    cleaned = text.strip()
    if not re.fullmatch(r"[0-9]{1,4}", cleaned):
        return None
    number = int(cleaned)
    return number if 1 <= number <= config.MAX_PLAYERS_LIMIT else None


def parse_price(text: str) -> int | None:
    """Целые тенге: «15000», «15 000», «15 000 тг»."""
    cleaned = _CURRENCY.sub("", text.strip().lower())
    cleaned = re.sub(r"\s+", "", cleaned)
    if not re.fullmatch(r"[0-9]{1,9}", cleaned):
        return None
    price = int(cleaned)
    return price if price <= config.MAX_PRICE else None


def clean_text(text: str, limit: int) -> str | None:
    """Текст без лишних пробелов. None, если пусто или длиннее предела."""
    cleaned = "\n".join(" ".join(line.split()) for line in text.strip().splitlines())
    return cleaned if 0 < len(cleaned) <= limit else None
