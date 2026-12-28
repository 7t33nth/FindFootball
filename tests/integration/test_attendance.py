from datetime import timedelta

import pytest
from sqlalchemy import select

from app.db.models import Game, NoticeStatus, Notification, Signup, SignupStatus, User
from app.domain.status import GameStatus
from app.services.errors import Reason, Refusal
from app.services.people import ChatInfo, Person
from tests.integration.conftest import Field


async def finished(pitch: Field, game_id: int, author: Person) -> dict[int, bool | None]:
    """Игра началась и закрыта автором. Возвращает отметки по людям."""
    row = await pitch.row(game_id)
    assert row.starts_at is not None
    pitch.clock.set(max(pitch.clock.now(), row.starts_at))
    await pitch.services.attendance.finish(game_id, author.id)
    return await marks(pitch, game_id)


async def marks(pitch: Field, game_id: int) -> dict[int, bool | None]:
    return {
        signup.user_id: signup.attended
        for status in SignupStatus
        for signup in await pitch.signups(game_id, status)
    }


async def decline(pitch: Field, game_id: int, person: Person, chat: ChatInfo) -> None:
    await pitch.services.signups.decline(await pitch.press(game_id, person, chat))


async def test_late_refusal_counts_unless_someone_came_instead(pitch: Field) -> None:
    author, chat = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, chat, starts_in=timedelta(hours=10))
    early, replaced, absent, stayed = await pitch.fill(game_id, chat, 4)
    await decline(pitch, game_id, early, chat)
    pitch.clock.advance(hours=8)
    await decline(pitch, game_id, replaced, chat)
    [newcomer] = await pitch.fill(game_id, chat, 1)
    await decline(pitch, game_id, absent, chat)

    assert await finished(pitch, game_id, author) == {
        early.id: None,
        replaced.id: None,
        absent.id: False,
        stayed.id: True,
        newcomer.id: True,
    }


async def test_waiting_list_is_not_counted(pitch: Field) -> None:
    author, chat = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, chat, max_players=1)
    [playing] = await pitch.fill(game_id, chat, 1)
    waiting = await pitch.person()
    await pitch.services.signups.join_queue(await pitch.press(game_id, waiting, chat))
    assert await finished(pitch, game_id, author) == {playing.id: True, waiting.id: None}

    await pitch.services.attendance.close(game_id, author.id)
    assert await pitch.services.stats.of_person(waiting.id) is None


async def test_waiting_player_who_got_the_seat_replaces_late_refusal(pitch: Field) -> None:
    author, chat = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, chat, max_players=1, starts_in=timedelta(hours=10))
    [first] = await pitch.fill(game_id, chat, 1)
    second = await pitch.person()
    await pitch.services.signups.join_queue(await pitch.press(game_id, second, chat))
    pitch.clock.advance(hours=9)
    await decline(pitch, game_id, first, chat)
    assert await finished(pitch, game_id, author) == {first.id: None, second.id: True}


async def test_silent_author_forgives_late_refusals_too(pitch: Field) -> None:
    author, chat = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, chat, starts_in=timedelta(hours=2))
    late, stayed = await pitch.fill(game_id, chat, 2)
    pitch.clock.advance(minutes=1)
    await decline(pitch, game_id, late, chat)
    assert (await finished(pitch, game_id, author))[late.id] is False

    pitch.clock.advance(hours=23, minutes=59)
    await pitch.services.timekeeper.run_due()
    assert (await pitch.row(game_id)).attendance_closed_at is None
    pitch.clock.advance(minutes=1)
    await pitch.services.timekeeper.run_due()
    assert await marks(pitch, game_id) == {late.id: None, stayed.id: True}
    assert (await pitch.row(game_id)).attendance_closed_at == pitch.clock.now()


async def test_cancelled_game_is_not_counted(pitch: Field) -> None:
    author, chat = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, chat, starts_in=timedelta(hours=1))
    [player] = await pitch.fill(game_id, chat, 1)
    await pitch.services.games.cancel(game_id, author.id)
    pitch.clock.advance(days=3)
    await pitch.services.timekeeper.run_due()
    assert await pitch.services.stats.everywhere() == []
    assert await marks(pitch, game_id) == {player.id: None}


async def test_empty_game_asks_nothing(pitch: Field) -> None:
    author, chat = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, chat, starts_in=timedelta(hours=1))
    await finished(pitch, game_id, author)
    assert await pitch.notices(game_id, "attendance", status=None) == []
    assert (await pitch.row(game_id)).attendance_closed_at is not None


async def test_only_author_touches_attendance(pitch: Field) -> None:
    author, chat = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, chat, starts_in=timedelta(hours=1))
    [player] = await pitch.fill(game_id, chat, 1)
    await finished(pitch, game_id, author)
    [signup] = await pitch.signups(game_id, SignupStatus.GOING)
    attendance = pitch.services.attendance
    for forged in (
        attendance.toggle(signup.id, player.id),
        attendance.close(game_id, player.id),
        attendance.finish(game_id, player.id),
    ):
        with pytest.raises(Refusal) as refusal:
            await forged
        assert refusal.value.reason is Reason.NOT_AUTHOR
    with pytest.raises(Refusal):
        await attendance.toggle(signup.id + 100, author.id)


async def test_finished_game_drops_pending_messages(pitch: Field) -> None:
    author, chat = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, chat, starts_in=timedelta(hours=1))
    await pitch.fill(game_id, chat, 1)
    await finished(pitch, game_id, author)
    async with pitch.sessions() as session:
        pending = await session.scalars(
            select(Notification.kind).where(Notification.status == NoticeStatus.PENDING)
        )
        assert set(pending) == {"attendance"}


async def test_global_stats_show_twenty_most_active(pitch: Field) -> None:
    chat = await pitch.chat()
    async with pitch.sessions.begin() as session:
        people = [
            User(telegram_id=5000 + number, first_name=f"Игрок {number:02}") for number in range(25)
        ]
        session.add_all(people)
        await session.flush()
        for round_number in range(25):
            game = Game(
                public_code=f"code{round_number}",
                author_id=people[0].id,
                origin_chat_id=chat.id,
                status=GameStatus.FINISHED,
                has_field=True,
                created_at=pitch.at(days=-round_number - 2),
                starts_at=pitch.at(days=-round_number - 1),
                attendance_closed_at=pitch.clock.now(),
            )
            session.add(game)
            await session.flush()
            session.add_all(
                Signup(
                    game_id=game.id,
                    user_id=person.id,
                    source_chat_id=chat.id,
                    status=SignupStatus.GOING,
                    joined_at=pitch.at(days=-round_number - 2),
                    attended=True,
                )
                for person in people[round_number:]
            )
    lines = await pitch.services.stats.everywhere()
    assert [line.name for line in lines] == [f"Игрок {number:02}" for number in range(24, 4, -1)]
    assert (lines[0].came, lines[0].total) == (25, 25)
