from datetime import timedelta

import pytest

from app.db.models import NoticeStatus
from app.domain.status import GameStatus
from app.services.errors import Reason, Refusal
from tests.integration.conftest import Field


async def test_finished_game_drops_pending_messages(pitch: Field) -> None:
    author, chat = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, chat, starts_in=timedelta(hours=5))
    await pitch.fill(game_id, chat, 1)
    [reminder] = await pitch.notices(game_id, "reminder_soon")
    pitch.clock.advance(hours=5)
    await pitch.services.games.finish(game_id, author.id)
    row = await pitch.row(game_id)
    assert row.status is GameStatus.FINISHED
    assert row.finished_at == pitch.clock.now()
    [dropped] = await pitch.notices(game_id, "reminder_soon", status=None)
    assert (dropped.id, dropped.status) == (reminder.id, NoticeStatus.CANCELLED)


async def test_only_author_finishes_a_started_game(pitch: Field) -> None:
    author, chat = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, chat, starts_in=timedelta(hours=1))
    [player] = await pitch.fill(game_id, chat, 1)

    async def refused(user_id: int) -> Reason:
        with pytest.raises(Refusal) as refusal:
            await pitch.services.games.finish(game_id, user_id)
        return refusal.value.reason

    assert await refused(author.id) is Reason.GAME_NOT_STARTED
    pitch.clock.advance(hours=1)
    assert await refused(player.id) is Reason.NOT_AUTHOR
    await pitch.services.games.finish(game_id, author.id)
    assert await refused(author.id) is Reason.GAME_FINISHED
