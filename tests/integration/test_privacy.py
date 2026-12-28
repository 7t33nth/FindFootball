from datetime import timedelta

from app.db.models import SignupStatus
from app.domain.status import GameStatus
from tests.integration.conftest import Field


async def test_forgotten_player_frees_the_seat_for_the_queue(pitch: Field) -> None:
    author, chat = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, chat, max_players=1, starts_in=timedelta(hours=1))
    [first] = await pitch.fill(game_id, chat, 1)
    second = await pitch.person()
    await pitch.services.signups.join_queue(await pitch.press(game_id, second, chat))
    await pitch.services.privacy.forget(first)
    [going] = await pitch.signups(game_id, SignupStatus.GOING)
    assert going.user_id == second.id


async def test_forgotten_booker_returns_the_game_to_search(pitch: Field) -> None:
    author, chat = await pitch.person(), await pitch.chat()
    game_id = await pitch.gathering(author, chat, min_players=1)
    [player] = await pitch.fill(game_id, chat, 1)
    assert (await pitch.row(game_id)).status is GameStatus.FIELD_SEARCH
    await pitch.services.booking.reserve(await pitch.press(game_id, player, chat))
    await pitch.services.privacy.forget(player)
    row = await pitch.row(game_id)
    assert row.booker_id is None
    assert row.status is GameStatus.GATHERING


async def test_forgotten_author_closes_open_attendance(pitch: Field) -> None:
    author, chat = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, chat, starts_in=timedelta(hours=1))
    await pitch.fill(game_id, chat, 1)
    pitch.clock.advance(hours=1)
    await pitch.services.attendance.finish(game_id, author.id)
    await pitch.services.privacy.forget(author)
    row = await pitch.row(game_id)
    assert row.attendance_closed_at is not None
    assert row.status is GameStatus.FINISHED


async def test_migrated_chat_keeps_its_games(pitch: Field) -> None:
    """Из новой супергруппы успели написать раньше, чем пришло сообщение о переезде."""
    author, old = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, old)
    new = await pitch.chat()
    await pitch.services.people.migrate_chat(old.telegram_chat_id, new.telegram_chat_id)
    await pitch.services.people.migrate_chat(old.telegram_chat_id, new.telegram_chat_id)
    moved = await pitch.services.people.find_chat(old.code)
    assert moved is not None and moved.telegram_chat_id == new.telegram_chat_id
    assert await pitch.services.people.find_chat(new.code) is None
    await pitch.fill(game_id, new, 1)
