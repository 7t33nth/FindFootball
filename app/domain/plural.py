"""Русские склонения после числа."""


def plural(number: int, one: str, few: str, many: str) -> str:
    """Форма слова: 1 место, 2 места, 5 мест."""
    tail = abs(number) % 100
    if 11 <= tail <= 14:
        return many
    match tail % 10:
        case 1:
            return one
        case 2 | 3 | 4:
            return few
        case _:
            return many


def count(number: int, one: str, few: str, many: str) -> str:
    """Число вместе со словом: «5 мест»."""
    return f"{number} {plural(number, one, few, many)}"
