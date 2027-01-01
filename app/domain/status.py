"""Статусы игры и единственная таблица разрешённых переходов."""

from enum import StrEnum


class GameStatus(StrEnum):
    RECRUITING = "recruiting"  # Набор
    GATHERING = "gathering"  # Сбор
    FIELD_SEARCH = "field_search"  # Ищем поле
    CONFIRMED = "confirmed"  # Собралась
    FINISHED = "finished"  # Прошла
    CANCELLED = "cancelled"  # Отменена


class Actor(StrEnum):
    AUTHOR = "author"
    BOT = "bot"
    BOOKER = "booker"


ACTIVE_STATUSES = frozenset(
    {
        GameStatus.RECRUITING,
        GameStatus.GATHERING,
        GameStatus.FIELD_SEARCH,
        GameStatus.CONFIRMED,
    }
)
WITH_FIELD_STATUSES = frozenset({GameStatus.RECRUITING, GameStatus.CONFIRMED})
WITHOUT_FIELD_STATUSES = frozenset({GameStatus.GATHERING, GameStatus.FIELD_SEARCH})

_S = GameStatus
_A = Actor

TRANSITIONS: dict[tuple[GameStatus, GameStatus], frozenset[Actor]] = {
    (_S.GATHERING, _S.FIELD_SEARCH): frozenset({_A.BOT, _A.AUTHOR}),
    (_S.FIELD_SEARCH, _S.GATHERING): frozenset({_A.BOT}),
    (_S.FIELD_SEARCH, _S.CONFIRMED): frozenset({_A.BOOKER}),
    (_S.RECRUITING, _S.CONFIRMED): frozenset({_A.BOT}),
    (_S.CONFIRMED, _S.RECRUITING): frozenset({_A.BOT}),
    (_S.CONFIRMED, _S.FIELD_SEARCH): frozenset({_A.BOOKER}),
    (_S.RECRUITING, _S.GATHERING): frozenset({_A.BOOKER}),
    (_S.RECRUITING, _S.FINISHED): frozenset({_A.AUTHOR, _A.BOT}),
    (_S.CONFIRMED, _S.FINISHED): frozenset({_A.AUTHOR, _A.BOT}),
    (_S.GATHERING, _S.CANCELLED): frozenset({_A.AUTHOR, _A.BOT}),
    (_S.FIELD_SEARCH, _S.CANCELLED): frozenset({_A.AUTHOR, _A.BOT}),
    (_S.RECRUITING, _S.CANCELLED): frozenset({_A.AUTHOR}),
    (_S.CONFIRMED, _S.CANCELLED): frozenset({_A.AUTHOR}),
}


class ForbiddenTransition(Exception):
    def __init__(self, old: GameStatus, new: GameStatus, actor: Actor) -> None:
        super().__init__(f"{old} -> {new} ({actor})")
        self.old = old
        self.new = new
        self.actor = actor


def initial_status(has_field: bool) -> GameStatus:
    return GameStatus.RECRUITING if has_field else GameStatus.GATHERING


def can_move(old: GameStatus, new: GameStatus, actor: Actor) -> bool:
    return actor in TRANSITIONS.get((old, new), frozenset())


def ensure_transition(old: GameStatus, new: GameStatus, actor: Actor) -> None:
    if not can_move(old, new, actor):
        raise ForbiddenTransition(old, new, actor)


def next_auto_status(status: GameStatus, people: int, min_players: int | None) -> GameStatus | None:
    """Куда бот сам переводит игру при таком числе людей, или None, если менять нечего.

    Лист ожидания к этому моменту уже поднят в состав, поэтому здесь важен только состав.
    """
    if min_players is None:
        if status is GameStatus.FIELD_SEARCH and people == 0:
            return GameStatus.GATHERING
        return None
    enough = people >= min_players
    match status:
        case GameStatus.GATHERING if enough:
            return GameStatus.FIELD_SEARCH
        case GameStatus.FIELD_SEARCH if not enough:
            return GameStatus.GATHERING
        case GameStatus.RECRUITING if enough:
            return GameStatus.CONFIRMED
        case GameStatus.CONFIRMED if not enough:
            return GameStatus.RECRUITING
        case _:
            return None
