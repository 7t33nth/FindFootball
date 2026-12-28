"""Доля с человека."""


def share(field_price: int | None, people: int) -> int | None:
    """Цена поля на одного, округлённая вверх до тенге. Без цены или людей доли нет."""
    if field_price is None or people <= 0:
        return None
    return -(-field_price // people)
