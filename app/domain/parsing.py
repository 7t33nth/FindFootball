"""Разбор того, что человек ввёл текстом. Непонятный ввод даёт None."""

import re
from dataclasses import dataclass
from datetime import date, time, timedelta
from urllib.parse import quote, urlsplit

from app import config

_TIME = re.compile(r"(\d{1,2})(?:\s*[:.]\s*(\d{2})|(\d{2}))?")
_RANGE_SEPARATORS = re.compile(r"\s*(?:-|–|—|\bдо\b)\s*|\s+")
_WEEKDAYS = (
    "пн|пон[а-я]*",
    "вт[а-я]*",
    "ср[а-я]*",
    "чт|чет[а-я]*",
    "пт|пят[а-я]*",
    "сб|суб[а-я]*",
    "вс|воск[а-я]*",
)
_MONTHS = ("янв", "фев", "мар", "апр", "ма[йя]", "июн", "июл", "авг", "сен", "окт", "ноя", "дек")
_NEAR_DAYS = {"сегодня": 0, "завтра": 1, "послезавтра": 2}
_FILLERS = re.compile(r"\b(?:в|во|на|эт[уао]|ближайш[а-я]+|числа|года|г)\b|[,()]|(?<=\d)-?го\b")
_DAY_IN_WORDS = re.compile(r"(\d{1,2})\s*([а-я]{3,8})\.?(?:\s+(\d{4}))?")
_DAY_IN_NUMBERS = re.compile(r"(\d{1,2})(?:\s*[./-]\s*(\d{1,2})(?:\s*[./-]\s*(\d{4}|\d{2}))?)?")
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


@dataclass(frozen=True, slots=True)
class WrittenDay:
    day: date
    weekday: int | None  # день недели, если он или «завтра» есть в ответе


def parse_day(text: str, today: date) -> WrittenDay | None:
    """Понимает «16 января», «сб, 16 января», «16.01», «16», «суббота» и «завтра».

    День может оказаться в прошлом или слишком далеко: решать, годится ли он, не здесь.
    """
    words = text.strip().lower().rstrip(".")
    try:
        return WrittenDay(date.fromisoformat(words), None)
    except ValueError:
        words = _FILLERS.sub(" ", words)
    named: date | None = None
    rest: list[str] = []
    for word in filter(None, (word.rstrip(".") for word in words.split())):
        day = _named_day(word, today)
        if day is None:
            rest.append(word)
        elif named in (None, day):
            named = day
        else:
            return None
    weekday = None if named is None else named.weekday()
    day = _date(" ".join(rest), today) if rest else named
    return None if day is None else WrittenDay(day, weekday)


def _named_day(word: str, today: date) -> date | None:
    """«Завтра» или ближайший день недели, сегодняшний тоже."""
    if word in _NEAR_DAYS:
        return today + timedelta(days=_NEAR_DAYS[word])
    weekday = _index(_WEEKDAYS, word)
    return None if weekday is None else today + timedelta(days=(weekday - today.weekday()) % 7)


def _date(text: str, today: date) -> date | None:
    words, numbers = _DAY_IN_WORDS.fullmatch(text), _DAY_IN_NUMBERS.fullmatch(text)
    if words is not None:
        index = _index(tuple(f"{month}[а-я]*" for month in _MONTHS), words[2])
        if index is None:
            return None
        day, month, year = int(words[1]), index + 1, words[3]
    elif numbers is not None:
        day, year = int(numbers[1]), numbers[3]
        if numbers[2] is None:
            return _day_of_month(day, today)
        month = int(numbers[2])
    else:
        return None
    if year is not None:
        return _real(int(year) + (2000 if len(year) == 2 else 0), month, day)
    this_year, next_year = (_real(today.year + shift, month, day) for shift in (0, 1))
    if this_year is not None and this_year >= today:
        return this_year
    # В декабре «5 января» это следующий год, а вчерашнее число скорее ошибка
    limit = today + timedelta(days=config.DAYS_AHEAD)
    return next_year if next_year is not None and next_year <= limit else this_year


def _day_of_month(day: int, today: date) -> date | None:
    """Ближайшее такое число: в этом месяце или в одном из следующих."""
    for shift in range(3):
        years, month = divmod(today.month - 1 + shift, 12)
        result = _real(today.year + years, month + 1, day)
        if result is not None and result >= today:
            return result
    return None


def _real(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _index(patterns: tuple[str, ...], word: str) -> int | None:
    return next((i for i, pattern in enumerate(patterns) if re.fullmatch(pattern, word)), None)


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
