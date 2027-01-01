import asyncio
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

import pytest

from app.db.models import SignupStatus
from app.domain.status import GameStatus
from app.services.booking import BookedField
from app.services.errors import Reason, Refusal
from app.services.people import ChatInfo, Person
from tests.integration.conftest import Field


async def gathered(
    pitch: Field, people: int = 3, **terms: Any
) -> tuple[int, ChatInfo, Person, list[Person]]:
    """«Сбор», в котором уже набрался минимум."""
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.gathering(author, office, min_players=people, **terms)
    players = await pitch.fill(game_id, office, people)
    assert (await pitch.row(game_id)).status is GameStatus.FIELD_SEARCH
    return game_id, office, author, players


async def booked(
    pitch: Field, game_id: int, price: int = 9_000, starts_at: datetime | None = None
) -> BookedField:
    window_start = (await pitch.row(game_id)).window_start
    assert window_start is not None
    return BookedField(
        place="Арена", starts_at=starts_at or window_start, ends_at=None, field_price=price
    )


async def book(pitch: Field, game_id: int, person: Person, office: ChatInfo, **field: Any) -> None:
    await pitch.services.booking.reserve(await pitch.press(game_id, person, office))
    await pitch.services.booking.complete(game_id, person.id, await booked(pitch, game_id, **field))


async def test_only_one_of_two_gets_the_booking(pitch: Field) -> None:
    for _ in range(20):
        game_id, office, _, (first, second, _) = await gathered(pitch)
        results = await asyncio.gather(
            pitch.services.booking.reserve(await pitch.press(game_id, first, office)),
            pitch.services.booking.reserve(await pitch.press(game_id, second, office)),
            return_exceptions=True,
        )
        (refusal,) = [result for result in results if isinstance(result, Refusal)]
        assert refusal.reason is Reason.BOOKING_TAKEN
        assert (await pitch.row(game_id)).booker_id in (first.id, second.id)


async def test_reaching_the_minimum_asks_everyone_once(pitch: Field) -> None:
    game_id, office, _author, players = await gathered(pitch)
    asked = await pitch.notices(game_id, "confirm_squad")
    assert {notice.user_id for notice in asked} == {player.id for player in players}

    await pitch.services.signups.decline(await pitch.press(game_id, players[0], office))
    assert (await pitch.row(game_id)).status is GameStatus.GATHERING
    newcomer = await pitch.person()
    await pitch.join(game_id, newcomer, office)
    assert (await pitch.row(game_id)).status is GameStatus.FIELD_SEARCH
    asked = await pitch.notices(game_id, "confirm_squad")
    assert [notice.user_id for notice in asked] == [players[1].id, players[2].id, newcomer.id]


async def test_silence_keeps_the_seat(pitch: Field) -> None:
    game_id, _office, author, players = await gathered(pitch)
    await pitch.services.signups.confirm(await pitch.press(game_id, players[0], None))
    pitch.clock.advance(days=2)
    await pitch.services.timekeeper.run_due()
    view = await pitch.services.games.managed(game_id, author.id)
    assert [player.unanswered for player in view.squad] == [False, True, True]


async def test_booking_moves_the_game_to_confirmed(pitch: Field) -> None:
    game_id, office, author, players = await gathered(pitch, approx_price=3_000)
    await book(pitch, game_id, players[0], office)
    game = await pitch.row(game_id)
    assert (game.status, game.has_field, game.place) == (GameStatus.CONFIRMED, True, "Арена")
    assert (game.booker_id, game.booking_expires_at) == (players[0].id, None)
    assert [notice.chat_id for notice in await pitch.notices(game_id, "field_found")] == [office.id]
    assert await pitch.notices(game_id, "booking_objection") == []
    assert await pitch.notices(game_id, "gathered") == []
    assert len(await pitch.notices(game_id, "reminder_day")) == 3

    late = await pitch.person()
    await pitch.join(game_id, late, office)
    view = await pitch.services.games.managed(game_id, author.id)
    assert view.share == 2_250


async def test_dearer_field_lets_people_leave_without_blame(pitch: Field) -> None:
    game_id, office, _author, players = await gathered(pitch, approx_price=2_999)
    await book(pitch, game_id, players[0], office)
    asked = await pitch.notices(game_id, "booking_objection")
    assert [notice.user_id for notice in asked] == [players[1].id, players[2].id]
    assert asked[0].payload == {"dearer": True, "other_time": False}

    await pitch.services.booking.object(await pitch.press(game_id, players[1], None))
    game = await pitch.row(game_id)
    assert game.status is GameStatus.RECRUITING
    assert (game.place, game.booker_id) == ("Арена", players[0].id)
    (left,) = await pitch.signups(game_id, SignupStatus.DECLINED)
    assert (left.user_id, left.joined_at) == (players[1].id, None)


async def test_time_outside_the_window_is_reported(pitch: Field) -> None:
    game_id, office, _, players = await gathered(pitch)
    window_end = (await pitch.row(game_id)).window_end
    await book(pitch, game_id, players[0], office, starts_at=window_end)
    asked = await pitch.notices(game_id, "booking_objection")
    assert [notice.payload for notice in asked] == [{"dearer": False, "other_time": True}] * 2


async def test_objection_cannot_be_forged_to_avoid_a_no_show(pitch: Field) -> None:
    game_id, office, _, players = await gathered(pitch)
    await book(pitch, game_id, players[0], office)
    with pytest.raises(Refusal, match=Reason.GAME_CHANGED):
        await pitch.services.booking.object(await pitch.press(game_id, players[1], office))
    assert len(await pitch.signups(game_id, SignupStatus.GOING)) == 3


async def test_silent_booker_frees_the_button_after_half_an_hour(pitch: Field) -> None:
    game_id, office, _, players = await gathered(pitch)
    await pitch.services.booking.reserve(await pitch.press(game_id, players[0], office))
    pitch.clock.advance(minutes=29)
    await pitch.services.timekeeper.run_due()
    assert (await pitch.row(game_id)).booker_id == players[0].id
    pitch.clock.advance(minutes=1)
    await pitch.services.timekeeper.run_due()
    assert (await pitch.row(game_id)).booker_id is None
    assert len(await pitch.signups(game_id, SignupStatus.GOING)) == 3
    await pitch.services.booking.reserve(await pitch.press(game_id, players[1], office))


async def test_late_answer_counts_if_nobody_else_is_booking(pitch: Field) -> None:
    game_id, office, _, players = await gathered(pitch)
    await pitch.services.booking.reserve(await pitch.press(game_id, players[0], office))
    pitch.clock.advance(minutes=31)
    await pitch.services.booking.reserve(await pitch.press(game_id, players[1], office))
    field = await booked(pitch, game_id)
    with pytest.raises(Refusal, match=Reason.BOOKING_TAKEN):
        await pitch.services.booking.complete(game_id, players[0].id, field)
    pitch.clock.advance(minutes=31)
    await pitch.services.booking.complete(game_id, players[0].id, field)
    assert (await pitch.row(game_id)).status is GameStatus.CONFIRMED


async def test_booker_who_leaves_the_squad_releases_the_booking(pitch: Field) -> None:
    game_id, office, _, players = await gathered(pitch)
    await pitch.join(game_id, await pitch.person(), office)
    await pitch.services.booking.reserve(await pitch.press(game_id, players[0], office))
    await pitch.services.signups.decline(await pitch.press(game_id, players[0], office))
    game = await pitch.row(game_id)
    assert (game.status, game.booker_id) == (GameStatus.FIELD_SEARCH, None)


async def test_lost_minimum_cancels_the_search_and_the_booking(pitch: Field) -> None:
    game_id, office, _, players = await gathered(pitch)
    await pitch.services.booking.reserve(await pitch.press(game_id, players[0], office))
    await pitch.services.signups.decline(await pitch.press(game_id, players[1], office))
    game = await pitch.row(game_id)
    assert (game.status, game.booking_expires_at) == (GameStatus.GATHERING, None)
    with pytest.raises(Refusal, match=Reason.NOT_ENOUGH_PEOPLE):
        await pitch.services.booking.complete(game_id, players[0].id, await booked(pitch, game_id))


async def test_only_squad_members_can_book(pitch: Field) -> None:
    game_id, office, author, _ = await gathered(pitch)
    with pytest.raises(Refusal, match=Reason.NOT_IN_SQUAD):
        await pitch.services.booking.reserve(await pitch.press(game_id, author, office))
    with pytest.raises(Refusal, match=Reason.NOT_IN_SQUAD):
        await pitch.services.booking.complete(game_id, author.id, await booked(pitch, game_id))


async def test_booker_gives_up_and_the_search_starts_again(pitch: Field) -> None:
    game_id, office, _, players = await gathered(pitch)
    await book(pitch, game_id, players[0], office)
    with pytest.raises(Refusal, match=Reason.NOT_BOOKER):
        await pitch.services.booking.give_up(game_id, players[1].id)
    await pitch.services.booking.give_up(game_id, players[0].id)
    game = await pitch.row(game_id)
    assert (game.status, game.has_field, game.place, game.starts_at, game.field_price) == (
        GameStatus.FIELD_SEARCH,
        False,
        None,
        None,
        None,
    )
    assert game.deadline_at is not None
    assert len(await pitch.notices(game_id, "field_lost")) == 1
    assert await pitch.notices(game_id, "reminder_day") == []
    assert len(await pitch.signups(game_id, SignupStatus.GOING)) == 3


async def test_booking_stays_while_the_squad_is_too_small(pitch: Field) -> None:
    game_id, office, _, players = await gathered(pitch)
    await book(pitch, game_id, players[0], office)
    await pitch.services.signups.decline(await pitch.press(game_id, players[1], office))
    game = await pitch.row(game_id)
    assert (game.status, game.place, game.booker_id) == (
        GameStatus.RECRUITING,
        "Арена",
        players[0].id,
    )


async def test_booker_gives_up_while_the_squad_is_too_small(pitch: Field) -> None:
    game_id, office, _, players = await gathered(pitch)
    await book(pitch, game_id, players[0], office)
    await pitch.services.signups.decline(await pitch.press(game_id, players[1], office))
    with pytest.raises(Refusal, match=Reason.NOT_BOOKER):
        await pitch.services.booking.give_up(game_id, players[2].id)
    await pitch.services.booking.give_up(game_id, players[0].id)
    game = await pitch.row(game_id)
    assert (game.status, game.has_field, game.place, game.booker_id) == (
        GameStatus.GATHERING,
        False,
        None,
        None,
    )
    assert game.deadline_at is not None
    assert len(await pitch.notices(game_id, "field_lost")) == 1
    assert await pitch.notices(game_id, "reminder_day") == []
    assert len(await pitch.signups(game_id, SignupStatus.GOING)) == 2

    # Минимум набрался снова: поле ищут заново
    await pitch.fill(game_id, office, 1)
    assert (await pitch.row(game_id)).status is GameStatus.FIELD_SEARCH


async def test_field_cannot_be_given_up_after_the_start(pitch: Field) -> None:
    game_id, office, _, players = await gathered(pitch)
    await book(pitch, game_id, players[0], office)
    await pitch.services.signups.decline(await pitch.press(game_id, players[1], office))
    starts_at = (await pitch.row(game_id)).starts_at
    assert starts_at is not None
    pitch.clock.advance(seconds=(starts_at - pitch.clock.now()).total_seconds())
    with pytest.raises(Refusal, match=Reason.GAME_STARTED):
        await pitch.services.booking.give_up(game_id, players[0].id)


async def test_without_a_minimum_the_author_starts_the_search(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.gathering(author, office)
    booking = pitch.services.booking
    with pytest.raises(Refusal, match=Reason.NOBODY_SIGNED_UP):
        await booking.start_search(game_id, author.id)
    (player,) = await pitch.fill(game_id, office, 1)
    assert (await pitch.row(game_id)).status is GameStatus.GATHERING
    with pytest.raises(Refusal, match=Reason.NOT_AUTHOR):
        await booking.start_search(game_id, player.id)
    await booking.start_search(game_id, author.id)
    assert (await pitch.row(game_id)).status is GameStatus.FIELD_SEARCH
    with pytest.raises(Refusal, match=Reason.NOT_GATHERING):
        await booking.start_search(game_id, author.id)

    await pitch.services.signups.decline(await pitch.press(game_id, player, office))
    assert (await pitch.row(game_id)).status is GameStatus.GATHERING


async def test_with_a_minimum_the_author_does_not_decide(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.gathering(author, office, min_players=5)
    await pitch.fill(game_id, office, 1)
    with pytest.raises(Refusal, match=Reason.MINIMUM_DECIDES):
        await pitch.services.booking.start_search(game_id, author.id)


async def test_deadline_asks_the_author_and_cancels_in_an_hour(pitch: Field) -> None:
    game_id, _office, author, players = await gathered(pitch)
    timekeeper = pitch.services.timekeeper
    pitch.clock.advance(days=3, hours=23, minutes=59)
    await timekeeper.run_due()
    assert await pitch.notices(game_id, "deadline") == []
    pitch.clock.advance(minutes=1)
    await timekeeper.run_due()
    (question,) = await pitch.notices(game_id, "deadline")
    assert question.user_id == author.id

    pitch.clock.advance(minutes=59)
    await timekeeper.run_due()
    assert (await pitch.row(game_id)).status is GameStatus.FIELD_SEARCH
    pitch.clock.advance(minutes=1)
    await timekeeper.run_due()
    assert (await pitch.row(game_id)).status is GameStatus.CANCELLED
    told = {notice.user_id for notice in await pitch.notices(game_id, "cancelled")}
    assert told == {None, author.id, *(player.id for player in players)}


async def test_another_day_saves_the_game(pitch: Field) -> None:
    game_id, _, author, _ = await gathered(pitch)
    pitch.clock.advance(days=4)
    await pitch.services.timekeeper.run_due()
    terms = await pitch.services.games.terms(game_id, author.id)
    assert terms.window_start is not None and terms.window_end is not None
    later = replace(
        terms,
        window_start=terms.window_start + timedelta(days=2),
        window_end=terms.window_end + timedelta(days=2),
    )
    await pitch.services.games.change(game_id, author.id, terms, later)
    pitch.clock.advance(hours=2)
    await pitch.services.timekeeper.run_due()
    game = await pitch.row(game_id)
    assert game.status is GameStatus.FIELD_SEARCH
    assert game.deadline_at == later.window_start - timedelta(days=1)  # type: ignore[operator]


async def test_deadline_waits_for_the_current_booking(pitch: Field) -> None:
    game_id, office, _, players = await gathered(pitch)
    pitch.clock.advance(days=3, hours=23, minutes=50)
    await pitch.services.booking.reserve(await pitch.press(game_id, players[0], office))
    pitch.clock.advance(minutes=29)
    await pitch.services.timekeeper.run_due()
    assert await pitch.notices(game_id, "deadline") == []
    pitch.clock.advance(minutes=1)
    await pitch.services.timekeeper.run_due()
    assert len(await pitch.notices(game_id, "deadline")) == 1
