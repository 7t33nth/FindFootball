"""Случайные цепочки действий. Что бы люди ни нажимали, правила игры не нарушаются."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import timedelta
from typing import Any

from hypothesis import HealthCheck, event, given, settings
from hypothesis import strategies as st
from sqlalchemy import select

from app.db.models import Game, GameEvent, NoticeStatus, Notification, Signup, SignupStatus
from app.db.session import Sessions, create_engine, create_sessions
from app.domain.status import (
    ACTIVE_STATUSES,
    TRANSITIONS,
    WITH_FIELD_STATUSES,
    WITHOUT_FIELD_STATUSES,
    GameStatus,
    initial_status,
)
from app.services.booking import BookedField
from app.services.container import build_services
from app.services.errors import Refusal
from app.services.people import ChatInfo, Person
from tests.conftest import FakeClock
from tests.integration.conftest import Field

PEOPLE = 6

LIMIT = st.none() | st.integers(1, 7)
ACTIONS = st.one_of(
    st.tuples(
        st.sampled_from(
            ["join", "join", "join_queue", "decline", "confirm", "add_guest", "remove_guest"]
        ),
        st.integers(0, PEOPLE - 1),
    ),
    st.tuples(st.sampled_from(["reserve", "give_up", "object", "forget"]), st.integers(1, 5)),
    st.tuples(st.just("complete"), st.integers(0, PEOPLE - 1)),
    st.tuples(st.sampled_from(["min_players", "max_players"]), LIMIT),
    st.tuples(st.sampled_from(["start", "price"]), st.integers(1, 100)),
    st.tuples(st.just("wait"), st.sampled_from([1, 1, 3, 12, 40])),
    st.tuples(st.sampled_from(["search", "cancel", "finish", "close"]), st.just(0)),
    st.tuples(st.just("toggle"), st.integers(0, 3)),
)


@dataclass
class Match:
    """Одна игра, люди из двух чатов и действия по названиям."""

    pitch: Field
    game_id: int
    people: list[Person]
    chats: list[ChatInfo]

    async def act(self, name: str, value: Any) -> None:
        services = self.pitch.services
        author = self.people[0].id
        match name:
            case "min_players" | "max_players":
                await self._change(**{name: value})
            case "start":
                moment = self.pitch.at(hours=value)
                row = await self.pitch.row(self.game_id)
                if row.has_field:
                    await self._change(starts_at=moment)
                else:
                    await self._change(window_start=moment, window_end=moment + timedelta(hours=3))
            case "price":
                await self._change(field_price=value * 100)
            case "wait":
                self.pitch.clock.advance(hours=value)
                await services.timekeeper.run_due()
            case "search":
                await services.booking.start_search(self.game_id, author)
            case "cancel":
                await services.games.cancel(self.game_id, author)
            case "finish":
                await services.attendance.finish(self.game_id, author)
            case "close":
                await services.attendance.close(self.game_id, author)
            case "toggle":
                squad = await self.pitch.signups(self.game_id, SignupStatus.GOING)
                if value < len(squad):
                    await services.attendance.toggle(squad[value].id, author)
            case _:
                await self._press(name, value)

    async def _change(self, **terms: Any) -> None:
        games = self.pitch.services.games
        before = await games.terms(self.game_id, self.people[0].id)
        await games.change(self.game_id, self.people[0].id, before, replace(before, **terms))

    async def _press(self, name: str, number: int) -> None:
        services = self.pitch.services
        person = self.people[number]
        chat = self.chats[number % len(self.chats)]
        press = await self.pitch.press(self.game_id, person, chat)
        buttons: dict[str, Callable[..., Awaitable[object]]] = {
            "reserve": services.booking.reserve,
            "object": services.booking.object,
        }
        match name:
            case "give_up":
                await services.booking.give_up(self.game_id, person.id)
            case "complete":
                field = BookedField(
                    place="Арена",
                    starts_at=self.pitch.at(hours=30),
                    ends_at=None,
                    field_price=9_000,
                )
                await services.booking.complete(self.game_id, person.id, field)
            case "forget":
                await services.privacy.forget(person)
                self.people[number] = await services.people.remember_user(
                    person.telegram_id, "Снова здесь", None
                )
            case _:
                await buttons.get(name, getattr(services.signups, name, None))(press)  # type: ignore[misc]

    async def check(self) -> None:
        async with self.pitch.sessions() as session:
            game = await session.get_one(Game, self.game_id)
            signups = (
                await session.scalars(select(Signup).where(Signup.game_id == self.game_id))
            ).all()
            history = (
                await session.scalars(
                    select(GameEvent)
                    .where(GameEvent.game_id == self.game_id, GameEvent.kind == "status")
                    .order_by(GameEvent.id)
                )
            ).all()
            pending = (
                await session.scalars(
                    select(Notification.kind).where(
                        Notification.game_id == self.game_id,
                        Notification.status == NoticeStatus.PENDING,
                    )
                )
            ).all()
        going = [signup for signup in signups if signup.status is SignupStatus.GOING]
        waiting = [signup for signup in signups if signup.status is SignupStatus.WAITING]
        people = sum(1 + signup.guests for signup in going)

        assert game.max_players is None or people <= game.max_players
        assert len({signup.user_id for signup in signups}) == len(signups)
        if game.status in ACTIVE_STATUSES and waiting:
            assert game.max_players is not None
            assert people == game.max_players, "очередь ждёт при свободном месте"
        self._check_status(game, people)
        self._check_history(game, history)
        if game.status is GameStatus.FINISHED:
            assert set(pending) <= {"attendance"}
        if game.status is GameStatus.CANCELLED:
            assert set(pending) <= {"cancelled"}

    @staticmethod
    def _check_status(game: Game, people: int) -> None:
        if game.status in WITH_FIELD_STATUSES:
            assert game.has_field
            if game.min_players is not None:
                assert (people >= game.min_players) == (game.status is GameStatus.CONFIRMED)
        if game.status in WITHOUT_FIELD_STATUSES:
            assert not game.has_field
            if game.min_players is not None:
                assert (people >= game.min_players) == (game.status is GameStatus.FIELD_SEARCH)
        if game.booking_expires_at is not None:
            assert game.status is GameStatus.FIELD_SEARCH
            assert game.booker_id is not None

    @staticmethod
    def _check_history(game: Game, history: Any) -> None:
        current = initial_status(game.window_start is None)
        for step in history:
            old, new = GameStatus(step.payload["old"]), GameStatus(step.payload["new"])
            assert old is current
            assert (old, new) in TRANSITIONS
            current = new
        assert current is game.status


@settings(
    max_examples=40,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)
@given(
    has_field=st.booleans(),
    minimum=LIMIT,
    maximum=LIMIT,
    squad=st.integers(0, PEOPLE),
    actions=st.lists(ACTIONS, min_size=5, max_size=40),
)
def test_rules_hold_after_any_actions(
    database_url: str,
    has_field: bool,
    minimum: int | None,
    maximum: int | None,
    squad: int,
    actions: list[tuple[str, Any]],
) -> None:
    if minimum is not None and maximum is not None:
        minimum, maximum = min(minimum, maximum), max(minimum, maximum)

    async def play() -> None:
        engine = create_engine(database_url)
        try:
            match = await start(create_sessions(engine))
            for name, value in [*(("join", number) for number in range(squad)), *actions]:
                try:
                    await match.act(name, value)
                except Refusal as refusal:
                    event(f"отказ: {refusal.reason}")
                await match.check()
            event(f"в конце: {(await match.pitch.row(match.game_id)).status}")
        finally:
            await engine.dispose()

    async def start(sessions: Sessions) -> Match:
        clock = FakeClock()
        pitch = Field(sessions, clock, build_services(sessions, clock))
        people = [await pitch.person() for _ in range(PEOPLE)]
        chats = [await pitch.chat(), await pitch.chat()]
        create = pitch.game if has_field else pitch.gathering
        game_id = await create(people[0], chats[0], min_players=minimum, max_players=maximum)
        await pitch.services.invites.invite(game_id, people[0].id, chats[1].id)
        return Match(pitch, game_id, people, chats)

    asyncio.run(play())
