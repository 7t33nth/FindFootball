from datetime import timedelta

from app.db.models import SignupStatus
from app.services.booking import BookedField
from app.services.people import ChatInfo, Person
from scripts.metrics import NO_DATA, Part, collect
from tests.integration.conftest import Field


async def play(pitch: Field, game_id: int, author: Person) -> None:
    row = await pitch.row(game_id)
    assert row.starts_at is not None
    pitch.clock.set(row.starts_at)
    await pitch.services.attendance.finish(game_id, author.id)
    await pitch.services.attendance.close(game_id, author.id)


async def book(pitch: Field, game_id: int, player: Person, chat: ChatInfo) -> None:
    await pitch.services.booking.reserve(await pitch.press(game_id, player, chat))
    booked = BookedField(place="Арена", starts_at=pitch.at(days=1), ends_at=None, field_price=1000)
    await pitch.services.booking.complete(game_id, player.id, booked)


async def test_empty_database_has_no_zeros(pitch: Field) -> None:
    lines = (await collect(pitch.sessions, owner_telegram_id=1)).lines()
    assert len(lines) == 6
    assert all(line.endswith(NO_DATA) for line in lines)
    assert "0%" not in "".join(lines)


async def test_owner_is_unknown(pitch: Field) -> None:
    assert "ADMIN_TELEGRAM_ID" in (await collect(pitch.sessions, None)).lines()[-1]


async def test_current_games_do_not_spoil_shares(pitch: Field) -> None:
    """Игра ещё собирается: рано говорить, что минимум не набран."""
    author, chat = await pitch.person(), await pitch.chat()
    await pitch.game(author, chat, min_players=5)
    await pitch.gathering(author, chat, min_players=5)
    metrics = await collect(pitch.sessions, author.telegram_id)
    assert (metrics.reached_minimum.total, metrics.booked.total) == (0, 0)
    assert metrics.promoted == 0
    assert metrics.by_others == Part(0, 2)


async def test_all_numbers(pitch: Field) -> None:
    owner, other = await pitch.person(), await pitch.person()
    office, yard = await pitch.chat(), await pitch.chat()

    # Набрался минимум, состав из двух чатов, один не пришёл, один поднялся из листа
    soon = timedelta(hours=5)
    first = await pitch.game(owner, office, min_players=2, max_players=2, starts_in=soon)
    await pitch.services.invites.invite(first, owner.id, yard.id)
    [leaver] = await pitch.fill(first, office, 1)
    await pitch.fill(first, yard, 1)
    waiting = await pitch.person()
    await pitch.services.signups.join_queue(await pitch.press(first, waiting, office))
    await pitch.services.signups.decline(await pitch.press(first, leaver, office))
    row = await pitch.row(first)
    assert row.starts_at is not None
    pitch.clock.set(row.starts_at)
    await pitch.services.attendance.finish(first, owner.id)
    absent = (await pitch.signups(first, SignupStatus.GOING))[0]
    await pitch.services.attendance.toggle(absent.id, owner.id)
    await pitch.services.attendance.close(first, owner.id)

    # Минимум не набран, игра отменена
    second = await pitch.game(other, office, min_players=5)
    await pitch.services.games.cancel(second, other.id)
    # Минимум не задан: в долю набравших не входит, но прошла в одном чате
    third = await pitch.game(other, office, starts_in=soon)
    await pitch.fill(third, office, 2)
    await play(pitch, third, other)
    # «Сбор» дошёл до брони
    fourth = await pitch.gathering(other, office, min_players=1)
    [booker] = await pitch.fill(fourth, office, 1)
    await book(pitch, fourth, booker, office)
    await play(pitch, fourth, other)
    # «Сбор» отменили раньше
    fifth = await pitch.gathering(other, office, min_players=3)
    await pitch.services.games.cancel(fifth, other.id)

    metrics = await collect(pitch.sessions, owner.telegram_id)
    assert metrics.reached_minimum == Part(2, 4)
    assert metrics.several_chats == Part(1, 3)
    assert metrics.booked == Part(1, 2)
    assert metrics.attendance == Part(4, 5)
    assert metrics.promoted == 1
    assert metrics.by_others == Part(4, 5)
    assert "50% (2 из 4)" in metrics.lines()[0]
