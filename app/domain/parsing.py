"""Разбор того, что человек ввёл текстом. Непонятный ввод даёт None."""

import re
from datetime import time
from urllib.parse import quote, urlsplit

from app import config

_TIME = re.compile(r"(\d{1,2})(?:\s*[:.]\s*(\d{2})|(\d{2}))?")
_RANGE_SEPARATORS = re.compile(r"\s*(?:-|–|—|\bдо\b)\s*|\s+")
_LINK = re.compile(r"https?://[^\s<>\"]+", re.IGNORECASE)
_COORDINATES = re.compile(r"(-?\d{1,2}[.]\d+)\s*[,;\s]\s*(-?\d{1,3}[.]\d+)")
# Кнопка «Открыть на карте» ведёт только в известные карты, а не на любой сайт
_MAP_SITES = re.compile(
    r"""
    (?:[\w-]+\.)*2gis\.(?:kz|ru|com|kg|uz|ae)/
    | maps\.app\.goo\.gl/ | goo\.gl/maps/
    | maps\.google\.(?:com?\.)?[a-z]{2,3}/ | (?:www\.)?google\.(?:com?\.)?[a-z]{2,3}/maps
    | (?:www\.)?yandex\.(?:kz|ru|com|by|uz)/(?:maps|navi) | maps\.yandex\.(?:kz|ru|com|by|uz)/
    | maps\.apple(?:\.com)?/
    | (?:www\.)?openstreetmap\.org/ | osm\.org/
    """,
    re.VERBOSE,
)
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


def parse_map_point(text: str) -> str | None:
    """Точка на карте: ссылка на карту, координаты или точный адрес.

    Из приложений карт ссылку часто присылают вместе с названием, поэтому ищем её в тексте.
    В точном адресе есть номер дома, по «полю за школой» карта ничего не найдёт.
    """
    link = _LINK.search(text)
    if link is not None:
        return _map_link(link[0])
    coordinates = _COORDINATES.fullmatch(text.strip())
    if coordinates is not None:
        latitude, longitude = float(coordinates[1]), float(coordinates[2])
        if abs(latitude) > 90 or abs(longitude) > 180:
            return None
        return f"{latitude:.6f},{longitude:.6f}"
    address = clean_text(text.replace("\n", " "), config.MAX_PLACE_LENGTH)
    if address is None or "://" in address:
        return None
    has_name = any(symbol.isalpha() for symbol in address)
    has_number = any(symbol.isdigit() for symbol in address)
    return address if has_name and has_number else None


def _map_link(link: str) -> str | None:
    # Русские буквы в ссылке записываем так, как их передают сайты
    link = quote(link.rstrip(".,;)"), safe="%/:?#[]@!$&'()*+,;=~\\")
    if len(link) > config.MAX_LINK_LENGTH:
        return None
    try:
        parts = urlsplit(link)
        host = parts.hostname or ""
    except ValueError:
        return None
    # Такие знаки в имени сайта прячут настоящий адрес, в ссылках на карты их не бывает
    if "@" in parts.netloc or "\\" in link:
        return None
    return link if _MAP_SITES.match(f"{host}{parts.path or '/'}") else None
