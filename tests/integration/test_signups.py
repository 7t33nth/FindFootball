import asyncio
from dataclasses import replace
from datetime import timedelta

import pytest

from app.db.models import SignupStatus
from app.domain.status import GameStatus
from app.services.errors import Reason, Refusal
from app.services.signups import Outcome, Press
from tests.integration.conftest import Field

GOING, WAITING, DECLINED = SignupStatus.GOING, SignupStatus.WAITING, SignupStatus.DECLINED


async def test_last_seat_goes_to_one_of_two_people_from_different_chats(pitch: Field) -> None:
    author, office, dorm = await pitch.person(), await pitch.chat(), await pitch.chat()
    first, second = await pitch.person(), await pitch.person()
    for _ in range(50):
        game_id = await pitch.game(author, office, max_players=1)
        await pitch.services.invites.invite(game_id, author.id, dorm.id)
        results = await asyncio.gather(
            pitch.services.signups.join(await pitch.press(game_id, first, office)),
            pitch.services.signups.join(await pitch.press(game_id, second, dorm)),
            return_exceptions=True,
        )
        refusals = [result for result in results if isinstance(result, Refusal)]
        assert [refusal.reason for refusal in refusals] == [Reason.FULL]
        assert len(await pitch.signups(game_id, GOING)) == 1
        assert await pitch.signups(game_id, WAITING) == []


async def test_simultaneous_presses_in_two_chats_make_one_signup(pitch: Field) -> None:
    author, office, dorm = await pitch.person(), await pitch.chat(), await pitch.chat()
    player = await pitch.person()
    for _ in range(20):
        game_id = await pitch.game(author, office)
        await pitch.services.invites.invite(game_id, author.id, dorm.id)
        replies = await asyncio.gather(
            pitch.services.signups.join(await pitch.press(game_id, player, office)),
            pitch.services.signups.join(await pitch.press(game_id, player, dorm)),
        )
        assert {reply.outcome for reply in replies} == {Outcome.JOINED, Outcome.ALREADY_IN}
        assert len(await pitch.signups(game_id, GOING)) == 1


async def test_guests_never_exceed_the_maximum(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office, max_players=6)
    player, other = await pitch.person(), await pitch.person()
    press = await pitch.press(game_id, player, office)
    replies = await asyncio.gather(
        *(pitch.services.signups.add_guest(press) for _ in range(8)), return_exceptions=True
    )
    assert sum(isinstance(reply, Refusal) for reply in replies) == 3
    (signup,) = await pitch.signups(game_id, GOING)
    assert signup.guests == 5

    with pytest.raises(Refusal, match=Reason.FULL):
        await pitch.join(game_id, other, office)


async def test_plus_one_signs_up_the_player_only_together_with_the_guest(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office, max_players=2)
    first, second = await pitch.person(), await pitch.person()
    await pitch.join(game_id, first, office)
    with pytest.raises(Refusal, match=Reason.FULL):
        await pitch.services.signups.add_guest(await pitch.press(game_id, second, office))
    assert len(await pitch.signups(game_id, GOING)) == 1

    await pitch.services.signups.decline(await pitch.press(game_id, first, office))
    await pitch.services.signups.add_guest(await pitch.press(game_id, second, office))
    (signup,) = await pitch.signups(game_id, GOING)
    assert (signup.user_id, signup.guests) == (second.id, 1)


async def test_minus_one_removes_a_guest_and_stops_at_zero(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office)
    press = await pitch.press(game_id, author, office)
    await pitch.services.signups.add_guest(press)
    assert (await pitch.services.signups.remove_guest(press)).guests == 0
    with pytest.raises(Refusal, match=Reason.NO_GUESTS):
        await pitch.services.signups.remove_guest(press)
    assert len(await pitch.signups(game_id, GOING)) == 1


async def test_queue_moves_up_in_order_when_seats_become_free(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office, max_players=2)
    leaving = await pitch.person()
    await pitch.services.signups.add_guest(await pitch.press(game_id, leaving, office))
    waiting = [await pitch.person() for _ in range(3)]
    for position, person in enumerate(waiting, start=1):
        press = await pitch.press(game_id, person, office)
        with pytest.raises(Refusal, match=Reason.FULL):
            await pitch.services.signups.join(press)
        reply = await pitch.services.signups.join_queue(press)
        assert (reply.outcome, reply.position) == (Outcome.QUEUED, position)
        with pytest.raises(Refusal, match=Reason.QUEUE_WITHOUT_GUESTS):
            await pitch.services.signups.add_guest(press)

    await pitch.services.signups.decline(await pitch.press(game_id, leaving, office))

    going = {signup.user_id for signup in await pitch.signups(game_id, GOING)}
    assert going == {waiting[0].id, waiting[1].id}
    assert [s.user_id for s in await pitch.signups(game_id, WAITING)] == [waiting[2].id]
    promoted = [notice.user_id for notice in await pitch.notices(game_id, "promoted")]
    assert promoted == [waiting[0].id, waiting[1].id]


async def test_queue_button_gives_a_seat_that_became_free(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office, max_players=5)
    reply = await pitch.services.signups.join_queue(await pitch.press(game_id, author, office))
    assert reply.outcome is Outcome.JOINED


async def test_refusal_before_signup_is_saved_and_can_be_changed(pitch: Field) -> None:
    author, office, dorm = await pitch.person(), await pitch.chat(), await pitch.chat()
    game_id = await pitch.game(author, office)
    await pitch.services.invites.invite(game_id, author.id, dorm.id)
    player = await pitch.person()
    signups = pitch.services.signups
    assert (
        await signups.decline(await pitch.press(game_id, player, office))
    ).outcome is Outcome.DECLINED
    assert (
        await signups.decline(await pitch.press(game_id, player, office))
    ).outcome is Outcome.ALREADY_DECLINED
    await pitch.join(game_id, player, dorm)
    (signup,) = await pitch.signups(game_id, GOING)
    assert signup.source_chat_id == dorm.id


async def test_second_chat_does_not_change_the_chat_of_the_signup(pitch: Field) -> None:
    author, office, dorm = await pitch.person(), await pitch.chat(), await pitch.chat()
    game_id = await pitch.game(author, office)
    await pitch.services.invites.invite(game_id, author.id, dorm.id)
    player = await pitch.person()
    await pitch.join(game_id, player, office)
    await pitch.join(game_id, player, dorm)
    (signup,) = await pitch.signups(game_id, GOING)
    assert signup.source_chat_id == office.id


async def test_signup_by_link_has_no_chat(pitch: Field) -> None:
    author, office, player = await pitch.person(), await pitch.chat(), await pitch.person()
    game_id = await pitch.game(author, office)
    await pitch.services.games.open_in_private((await pitch.row(game_id)).public_code, player)
    await pitch.join(game_id, player, None)
    (signup,) = await pitch.signups(game_id, GOING)
    assert signup.source_chat_id is None


async def test_minimum_moves_the_status_both_ways(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office, min_players=2)
    first, _ = await pitch.fill(game_id, office, 2)
    assert (await pitch.row(game_id)).status is GameStatus.CONFIRMED
    await pitch.services.signups.decline(await pitch.press(game_id, first, office))
    assert (await pitch.row(game_id)).status is GameStatus.RECRUITING


async def test_game_without_minimum_stays_recruiting(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office)
    await pitch.fill(game_id, office, 5)
    assert (await pitch.row(game_id)).status is GameStatus.RECRUITING
    assert await pitch.notices(game_id, "gathered") == []


async def test_signup_stays_open_after_the_start(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office, starts_in=timedelta(hours=1))
    await pitch.join(game_id, author, office)
    pitch.clock.advance(hours=1, minutes=5)
    late = await pitch.person()
    await pitch.join(game_id, late, office)
    view = await pitch.services.games.visible(game_id, author.id, office.telegram_chat_id)
    assert [player.late for player in view.squad] == [False, True]


async def test_old_buttons_explain_why_nothing_happened(pitch: Field) -> None:
    author, office, player = await pitch.person(), await pitch.chat(), await pitch.person()
    signups, games = pitch.services.signups, pitch.services.games
    game_id = await pitch.game(author, office)
    old = await pitch.press(game_id, player, office)
    terms = await games.terms(game_id, author.id)
    await games.change(game_id, author.id, terms, replace(terms, place="Арена"))
    for action in (signups.join, signups.add_guest, signups.join_queue):
        with pytest.raises(Refusal, match=Reason.GAME_CHANGED):
            await action(old)
    await games.cancel(game_id, author.id)
    for action in (signups.join, signups.add_guest, signups.decline, signups.confirm):
        with pytest.raises(Refusal, match=Reason.GAME_CANCELLED):
            await action(old)
    assert await pitch.signups(game_id, GOING) == []


async def test_forged_button_from_a_stranger_does_nothing(pitch: Field) -> None:
    author, office, dorm = await pitch.person(), await pitch.chat(), await pitch.chat()
    game_id = await pitch.game(author, office)
    stranger = await pitch.person()
    for chat in (dorm, None):
        with pytest.raises(Refusal, match=Reason.NO_ACCESS):
            await pitch.join(game_id, stranger, chat)
    with pytest.raises(Refusal, match=Reason.GAME_NOT_FOUND):
        await pitch.services.signups.join(
            Press(
                game_id=game_id + 1,
                version=1,
                user_id=stranger.id,
                telegram_chat_id=office.telegram_chat_id,
            )
        )
