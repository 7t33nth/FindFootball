"""Длинные списки в пределах одного сообщения."""

from collections.abc import Sequence

from app import texts

_MORE_RESERVE = 20  # место под «и ещё N»


def fit(lines: Sequence[str], budget: int) -> str:
    """Столько строк, сколько умещается, и «и ещё N» вместо остальных."""
    if length("\n".join(lines)) <= budget:
        return "\n".join(lines)
    used, taken = 0, []
    for line in lines:
        used += length(line) + 1
        if used > budget - _MORE_RESERVE:
            break
        taken.append(line)
    return "\n".join([*taken, texts.and_more(len(lines) - len(taken))])


def length(value: str) -> int:
    """Длина в единицах Telegram. Разметка тоже посчитана, поэтому оценка с запасом."""
    return len(value.encode("utf-16-le")) // 2
