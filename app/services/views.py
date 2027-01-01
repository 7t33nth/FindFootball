"""Снимки игры для показа. Собираются в базе и дальше от неё не зависят."""

from dataclasses import dataclass, field, fields
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Game, Signup, SignupStatus, User
from app.domain.money import share
from app.domain.status import ACTIVE_STATUSES, GameStatus, initial_status
from app.domain.terms import Terms

DATETIME_TERMS = ("starts_at", "ends_at", "window_start", "window_end")


@dataclass(frozen=True, slots=True, kw_only=True)
class PlayerView:
    signup_id: int
    user_id: int
    name: str
    guests: int = 0
    unanswered: bool = False
    late: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class GameView:
    id: int
    code: str
    version: int
    status: GameStatus
    author_id: int
    has_field: bool
    starts_at: datetime | None
    ends_at: datetime | None
    window_start: datetime | None
    window_end: datetime | None
    place: str | None
    map_point: str | None
    district: str | None
    approx_price: int | None
    field_price: int | None
    min_players: int | None
    max_players: int | None
    rules: str | None
    is_demo: bool = False
    previous: dict[str, Any] = field(default_factory=dict)  # только в предпросмотре изменений
    confirm_deadline: datetime | None
    booker_id: int | None
    booking_expires_at: datetime | None
    cancel_reason: str | None = None
    squad: tuple[PlayerView, ...]
    queue: tuple[PlayerView, ...]
    declined: tuple[PlayerView, ...]

    @property
    def people(self) -> int:
        """Сколько человек идёт вместе с гостями."""
        return sum(1 + player.guests for player in self.squad)

    @property
    def is_full(self) -> bool:
        return self.max_players is not None and self.people >= self.max_players

    @property
    def is_active(self) -> bool:
        return self.status in ACTIVE_STATUSES

    @property
    def share(self) -> int | None:
        return share(self.field_price, self.people)

    @property
    def booking_player(self) -> PlayerView | None:
        """Кто сейчас бронирует поле."""
        if self.booking_expires_at is None:
            return None
        return next((player for player in self.squad if player.user_id == self.booker_id), None)


def dump_terms(values: dict[str, Any]) -> dict[str, Any]:
    """Значения условий в виде, пригодном для JSON."""
    return {
        name: value.isoformat() if isinstance(value, datetime) else value
        for name, value in values.items()
    }


def load_terms(values: dict[str, Any]) -> dict[str, Any]:
    return {
        name: datetime.fromisoformat(value)
        if name in DATETIME_TERMS and value is not None
        else value
        for name, value in values.items()
    }


def preview(terms: Terms) -> GameView:
    """Как будет выглядеть игра, которую ещё не опубликовали."""
    return GameView(
        id=0,
        code="",
        version=0,
        status=initial_status(terms.has_field),
        author_id=0,
        confirm_deadline=None,
        booker_id=None,
        booking_expires_at=None,
        squad=(),
        queue=(),
        declined=(),
        **{field.name: getattr(terms, field.name) for field in fields(terms)},
    )


async def build_view(session: AsyncSession, game: Game) -> GameView:
    rows = (
        await session.execute(
            select(Signup, User)
            .join(User, User.id == Signup.user_id)
            .where(
                Signup.game_id == game.id,
                (Signup.status != SignupStatus.DECLINED) | Signup.declined_at.is_not(None),
            )
            .order_by(Signup.queue_position, Signup.declined_at, Signup.joined_at, Signup.id)
        )
    ).all()
    people: dict[SignupStatus, list[PlayerView]] = {status: [] for status in SignupStatus}
    for signup, user in rows:
        player = PlayerView(
            signup_id=signup.id,
            user_id=user.id,
            name=user.first_name,
            guests=signup.guests,
            unanswered=awaits_answer(game, signup),
            late=_comes_late(game, signup),
        )
        people[signup.status].append(player)
    return GameView(
        id=game.id,
        code=game.public_code,
        version=game.version,
        status=game.status,
        author_id=game.author_id,
        has_field=game.has_field,
        starts_at=game.starts_at,
        ends_at=game.ends_at,
        window_start=game.window_start,
        window_end=game.window_end,
        place=game.place,
        map_point=game.map_point,
        district=game.district,
        approx_price=game.approx_price,
        field_price=game.field_price,
        min_players=game.min_players,
        max_players=game.max_players,
        rules=game.rules,
        is_demo=game.is_demo,
        confirm_deadline=game.confirm_deadline,
        booker_id=game.booker_id,
        booking_expires_at=game.booking_expires_at,
        cancel_reason=game.cancel_reason,
        squad=tuple(people[SignupStatus.GOING]),
        queue=tuple(people[SignupStatus.WAITING]),
        declined=tuple(people[SignupStatus.DECLINED]),
    )


def awaits_answer(game: Game, signup: Signup) -> bool:
    """Ждёт ли бот от игрока ответа: «Точно идёшь?» или согласия на перенос."""
    asked = game.status is GameStatus.FIELD_SEARCH or game.confirm_deadline is not None
    return (
        asked
        and signup.status is SignupStatus.GOING
        and game.confirm_version is not None
        and signup.confirmed_version < game.confirm_version
    )


def _comes_late(game: Game, signup: Signup) -> bool:
    return (
        game.starts_at is not None
        and signup.joined_at is not None
        and signup.joined_at >= game.starts_at
    )
