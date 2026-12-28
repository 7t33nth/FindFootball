import pytest

from app.db.models import GamePost
from app.services.errors import Reason, Refusal
from app.services.invites import InviteOutcome
from tests.integration.conftest import Field


async def test_author_publishes_at_once_and_others_ask(pitch: Field) -> None:
    author, player = await pitch.person(), await pitch.person()
    office, dorm, gym = await pitch.chat(), await pitch.chat(), await pitch.chat()
    invites = pitch.services.invites
    game_id = await pitch.game(author, office)
    published = await invites.invite(game_id, author.id, dorm.id)
    assert published.outcome is InviteOutcome.PUBLISHED
    assert (await invites.invite(game_id, player.id, gym.id)).outcome is InviteOutcome.ASKED_AUTHOR

    (request,) = await pitch.notices(game_id, "invite_request")
    assert request.user_id == author.id
    with pytest.raises(Refusal, match=Reason.NO_ACCESS):
        await pitch.join(game_id, player, gym)

    for chat, reason in ((dorm, Reason.INVITE_EXISTS), (gym, Reason.INVITE_PENDING)):
        with pytest.raises(Refusal, match=reason):
            await invites.invite(game_id, author.id, chat.id)


async def test_only_the_author_answers_and_only_once(pitch: Field) -> None:
    author, player = await pitch.person(), await pitch.person()
    office, dorm = await pitch.chat(), await pitch.chat()
    invites = pitch.services.invites
    game_id = await pitch.game(author, office)
    await invites.invite(game_id, player.id, dorm.id)
    (request,) = await pitch.notices(game_id, "invite_request")
    post_id = request.payload["post_id"]

    with pytest.raises(Refusal, match=Reason.NOT_AUTHOR):
        await invites.answer(post_id, player.id, approve=True)
    async with pitch.sessions() as session:
        assert (await session.get_one(GamePost, post_id)).invite_status == "pending"

    await invites.answer(post_id, author.id, approve=False)
    with pytest.raises(Refusal, match=Reason.INVITE_ANSWERED):
        await invites.answer(post_id, author.id, approve=True)
    with pytest.raises(Refusal, match=Reason.INVITE_REJECTED):
        await invites.invite(game_id, author.id, dorm.id)


async def test_five_chats_is_the_limit_and_rejected_ones_do_not_count(pitch: Field) -> None:
    author, player = await pitch.person(), await pitch.person()
    invites = pitch.services.invites
    game_id = await pitch.game(author, await pitch.chat())
    await invites.invite(game_id, player.id, (await pitch.chat()).id)
    (request,) = await pitch.notices(game_id, "invite_request")
    await invites.answer(request.payload["post_id"], author.id, approve=False)
    await pitch.services.games.open_in_private((await pitch.row(game_id)).public_code, player)

    for _ in range(4):
        await invites.invite(game_id, author.id, (await pitch.chat()).id)
    with pytest.raises(Refusal, match=Reason.TOO_MANY_CHATS):
        await invites.invite(game_id, author.id, (await pitch.chat()).id)
