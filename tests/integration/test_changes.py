from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

from app.db.models import SignupStatus
from app.domain.status import GameStatus
from app.services.errors import Reason, Refusal
from app.services.people import Person
from tests.integration.conftest import Field


async def change(pitch: Field, game_id: int, author: Person, **values: Any) -> None:
    before = await pitch.services.games.terms(game_id, author.id)
    await pitch.services.games.change(game_id, author.id, before, replace(before, **values))


async def test_new_start_asks_everyone_but_the_author(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office)
    await pitch.join(game_id, author, office)
    players = await pitch.fill(game_id, office, 2)
    await change(pitch, game_id, author, starts_at=pitch.at(days=6))

    game = await pitch.row(game_id)
    assert (game.version, game.confirm_version) == (2, 2)
    assert game.confirm_deadline == pitch.at(hours=24)
    asked = [notice.user_id for notice in await pitch.notices(game_id, "confirm_change")]
    assert asked == [player.id for player in players]
    last_calls = await pitch.notices(game_id, "confirm_last_call")
    assert {notice.send_at for notice in last_calls} == {pitch.at(hours=22)}
    view = await pitch.services.games.managed(game_id, author.id)
    assert [player.unanswered for player in view.squad] == [False, True, True]


async def test_confirmation_removes_the_mark_and_the_last_call(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office, place="Арена")
    (player,) = await pitch.fill(game_id, office, 1)
    await change(pitch, game_id, author, place="Стадион")
    await pitch.services.signups.confirm(await pitch.press(game_id, player, None))
    view = await pitch.services.games.managed(game_id, author.id)
    assert [player.unanswered for player in view.squad] == [False]
    assert await pitch.notices(game_id, "confirm_last_call") == []


async def test_agreement_with_older_terms_does_not_count(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office)
    (player,) = await pitch.fill(game_id, office, 1)
    await change(pitch, game_id, author, starts_at=pitch.at(days=6))
    old = await pitch.press(game_id, player, office)
    await change(pitch, game_id, author, starts_at=pitch.at(days=7))
    with pytest.raises(Refusal, match=Reason.GAME_CHANGED):
        await pitch.services.signups.confirm(old)

    # Правка, которая согласия не требует, прошлый вопрос не отменяет
    current = await pitch.press(game_id, player, office)
    await change(pitch, game_id, author, min_players=3)
    await pitch.services.signups.confirm(current)
    view = await pitch.services.games.managed(game_id, author.id)
    assert [player.unanswered for player in view.squad] == [False]


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ({"field_price": 10_000}, {"field_price": 8_000}),
        ({}, {"field_price": 8_000}),
        ({}, {"place": "Арена"}),
        ({"place": "Арена"}, {"place": None}),
    ],
)
async def test_harmless_change_only_informs(
    pitch: Field, before: dict[str, Any], after: dict[str, Any]
) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office, **before)
    (player,) = await pitch.fill(game_id, office, 1)
    await change(pitch, game_id, author, **after)
    assert (await pitch.row(game_id)).confirm_deadline is None
    assert await pitch.notices(game_id, "confirm_change") == []
    notices = await pitch.notices(game_id, "changed")
    assert {notice.user_id or notice.chat_id for notice in notices} == {player.id, office.id}


async def test_dearer_field_needs_consent(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office, field_price=10_000)
    await pitch.fill(game_id, office, 1)
    await change(pitch, game_id, author, field_price=10_001)
    assert len(await pitch.notices(game_id, "confirm_change")) == 1


async def test_limits_and_rules_change_without_messages(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office)
    await pitch.fill(game_id, office, 2)
    await change(pitch, game_id, author, min_players=2, max_players=10, rules="Без шипов")
    assert await pitch.notices(game_id, "changed") == []
    game = await pitch.row(game_id)
    assert game.status is GameStatus.CONFIRMED
    assert game.previous == {"min_players": None, "max_players": None, "rules": None}


async def test_change_in_the_last_three_hours_takes_no_seats(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office, starts_in=timedelta(hours=2, minutes=59))
    await pitch.fill(game_id, office, 1)
    await change(pitch, game_id, author, starts_at=pitch.at(hours=5))
    assert (await pitch.row(game_id)).confirm_deadline is None
    assert len(await pitch.notices(game_id, "changed")) == 2


async def test_maximum_cannot_drop_below_the_squad(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office, max_players=10)
    await pitch.fill(game_id, office, 3)
    with pytest.raises(Refusal, match=Reason.MAX_BELOW_SQUAD):
        await change(pitch, game_id, author, max_players=2)
    await change(pitch, game_id, author, max_players=3)


async def test_larger_maximum_lets_the_queue_in(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office, max_players=1)
    await pitch.fill(game_id, office, 1)
    waiting = await pitch.person()
    await pitch.services.signups.join_queue(await pitch.press(game_id, waiting, office))
    await change(pitch, game_id, author, max_players=None)
    assert len(await pitch.signups(game_id, SignupStatus.GOING)) == 2
    assert await pitch.signups(game_id, SignupStatus.WAITING) == []


async def test_only_the_author_changes_and_cancels(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office)
    (player,) = await pitch.fill(game_id, office, 1)
    terms = await pitch.services.games.terms(game_id, author.id)
    games = pitch.services.games
    with pytest.raises(Refusal, match=Reason.NOT_AUTHOR):
        await games.change(game_id, player.id, terms, replace(terms, place="Другое"))
    with pytest.raises(Refusal, match=Reason.NOT_AUTHOR):
        await games.cancel(game_id, player.id)
    with pytest.raises(Refusal, match=Reason.NOT_AUTHOR):
        await games.terms(game_id, player.id)


async def test_impossible_changes_are_refused(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office, min_players=5)
    for values, reason in (
        ({"starts_at": pitch.at(hours=-1)}, Reason.START_IN_PAST),
        ({"max_players": 4}, Reason.MIN_ABOVE_MAX),
        ({}, Reason.NOTHING_CHANGED),
        ({"ends_at": pitch.at(days=1)}, Reason.GAME_CHANGED),
    ):
        with pytest.raises(Refusal, match=reason):
            await change(pitch, game_id, author, **values)


async def test_cancel_tells_everyone_once_and_drops_other_notices(pitch: Field) -> None:
    author, office, dorm = await pitch.person(), await pitch.chat(), await pitch.chat()
    game_id = await pitch.game(author, office, max_players=2)
    await pitch.services.invites.invite(game_id, author.id, dorm.id)
    await pitch.join(game_id, author, office)
    (player,) = await pitch.fill(game_id, dorm, 1)
    waiting = await pitch.person()
    await pitch.services.signups.join_queue(await pitch.press(game_id, waiting, office))
    await change(pitch, game_id, author, starts_at=pitch.at(days=6))
    await pitch.services.games.cancel(game_id, author.id)

    notices = await pitch.notices(game_id, "cancelled")
    assert [notice.chat_id for notice in notices if notice.chat_id] == [office.id, dorm.id]
    assert [notice.user_id for notice in notices if notice.user_id] == [player.id, waiting.id]
    for kind in ("confirm_change", "confirm_last_call", "changed"):
        assert await pitch.notices(game_id, kind) == []
    with pytest.raises(Refusal, match=Reason.GAME_CANCELLED):
        await pitch.services.games.cancel(game_id, author.id)
