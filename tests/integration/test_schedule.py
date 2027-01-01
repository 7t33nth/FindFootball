"""Напоминания, недобор и сроки подтверждения."""

from dataclasses import replace
from datetime import timedelta

from app.db.models import NoticeStatus, SignupStatus
from app.domain.status import GameStatus
from app.services.notices import Kind
from tests.integration.conftest import Field


async def deliver(pitch: Field) -> list[tuple[Kind, int]]:
    """Отправляет всё, чему пришло время, и возвращает, что и куда ушло."""
    sent = []
    while deliveries := await pitch.services.outbox.claim():
        for delivery in deliveries:
            await pitch.services.outbox.sent(delivery.ids)
            sent.append((delivery.kind, delivery.telegram_chat_id))
    return sent


async def test_reminders_come_a_day_and_two_hours_before(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office, starts_in=timedelta(days=3))
    (player,) = await pitch.fill(game_id, office, 1)

    pitch.clock.advance(days=1, hours=23, minutes=59)
    assert await deliver(pitch) == []
    pitch.clock.advance(minutes=1)
    assert await deliver(pitch) == [(Kind.REMINDER_DAY, player.telegram_id)]
    pitch.clock.advance(hours=22)
    assert await deliver(pitch) == [(Kind.REMINDER_SOON, player.telegram_id)]
    pitch.clock.advance(hours=1)
    assert await deliver(pitch) == []


async def test_moved_game_drops_old_reminders_and_plans_new_ones(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office, starts_in=timedelta(days=3))
    await pitch.join(game_id, author, office)
    old_start = pitch.at(days=3)
    before = await pitch.services.games.terms(game_id, author.id)
    after = replace(before, starts_at=old_start + timedelta(days=2))
    await pitch.services.games.change(game_id, author.id, before, after)

    cancelled = await pitch.notices(game_id, "reminder_day", NoticeStatus.CANCELLED)
    assert [notice.send_at for notice in cancelled] == [old_start - timedelta(days=1)]
    planned = await pitch.notices(game_id, "reminder_day")
    assert [notice.send_at for notice in planned] == [old_start + timedelta(days=1)]
    planned = await pitch.notices(game_id, "reminder_soon")
    assert [notice.send_at for notice in planned] == [old_start + timedelta(hours=46)]


async def test_player_who_left_is_not_reminded_until_he_is_back(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office, starts_in=timedelta(days=3))
    (player,) = await pitch.fill(game_id, office, 1)
    await pitch.services.signups.decline(await pitch.press(game_id, player, office))
    assert await pitch.notices(game_id, "reminder_day") == []
    await pitch.join(game_id, player, office)
    assert len(await pitch.notices(game_id, "reminder_day")) == 1


async def test_after_downtime_only_the_nearest_reminder_is_sent(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office, starts_in=timedelta(days=3))
    (player,) = await pitch.fill(game_id, office, 1)
    pitch.clock.advance(days=2, hours=23)
    assert await deliver(pitch) == [(Kind.REMINDER_SOON, player.telegram_id)]


async def test_nothing_is_sent_after_the_start(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office, starts_in=timedelta(days=3), min_players=5)
    await pitch.fill(game_id, office, 1)
    pitch.clock.advance(days=3)
    assert await deliver(pitch) == []


async def test_muted_player_gets_no_reminders_but_hears_about_changes(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office, starts_in=timedelta(days=3))
    (player,) = await pitch.fill(game_id, office, 1)
    await pitch.services.people.set_reminders(player, enabled=False)
    pitch.clock.advance(days=2)
    assert await deliver(pitch) == []
    await pitch.services.games.cancel(game_id, author.id)
    assert (Kind.CANCELLED, player.telegram_id) in await deliver(pitch)


async def test_shortage_is_reported_to_the_author_twice(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    await pitch.game(author, office, starts_in=timedelta(days=3), min_players=2)
    pitch.clock.advance(days=2)
    assert await deliver(pitch) == [(Kind.SHORTAGE_INVITE, author.telegram_id)]
    pitch.clock.advance(hours=21)
    assert await deliver(pitch) == [(Kind.SHORTAGE_NOTICE, author.telegram_id)]


async def test_gathering_reports_shortage_two_days_before(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    await pitch.gathering(author, office, starts_in=timedelta(days=3), min_players=2)
    pitch.clock.advance(days=1)
    assert await deliver(pitch) == [(Kind.SHORTAGE_INVITE, author.telegram_id)]


async def test_no_shortage_message_when_it_is_not_needed(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    soon = timedelta(hours=2)
    late_id = await pitch.game(author, office, starts_in=soon, min_players=5)
    any_id = await pitch.game(author, office, starts_in=timedelta(hours=25))
    enough_id = await pitch.game(author, office, starts_in=timedelta(hours=25), min_players=1)
    await pitch.fill(enough_id, office, 1)
    assert await pitch.notices(late_id, "shortage_invite") == []
    pitch.clock.advance(hours=22, minutes=1)
    kinds = [kind for kind, _ in await deliver(pitch)]
    assert Kind.SHORTAGE_INVITE not in kinds
    assert Kind.SHORTAGE_NOTICE not in kinds
    assert (await pitch.row(any_id)).status is GameStatus.RECRUITING


async def test_silent_players_lose_seats_to_the_queue(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office, max_players=2)
    agreed, silent = await pitch.fill(game_id, office, 2)
    waiting = await pitch.person()
    await pitch.services.signups.join_queue(await pitch.press(game_id, waiting, office))
    before = await pitch.services.games.terms(game_id, author.id)
    after = replace(before, starts_at=pitch.at(days=6))
    await pitch.services.games.change(game_id, author.id, before, after)
    await pitch.services.signups.confirm(await pitch.press(game_id, agreed, None))
    await deliver(pitch)

    pitch.clock.advance(hours=22)
    assert await deliver(pitch) == [(Kind.CONFIRM_LAST_CALL, silent.telegram_id)]
    pitch.clock.advance(hours=1, minutes=59)
    await pitch.services.timekeeper.run_due()
    assert len(await pitch.signups(game_id, SignupStatus.WAITING)) == 1

    pitch.clock.advance(minutes=1)
    await pitch.services.timekeeper.run_due()
    going = {signup.user_id for signup in await pitch.signups(game_id, SignupStatus.GOING)}
    assert going == {agreed.id, waiting.id}
    (lost,) = await pitch.signups(game_id, SignupStatus.DECLINED)
    assert lost.user_id == silent.id
    # Промолчал, а не отказался: на карточке в «Отказались» его нет
    assert (await pitch.services.games.managed(game_id, author.id)).declined == ()
    assert sorted(await deliver(pitch)) == [
        (Kind.PROMOTED, waiting.telegram_id),
        (Kind.SEAT_LOST, silent.telegram_id),
    ]
    await pitch.services.timekeeper.run_due()
    assert await deliver(pitch) == []


async def test_crash_while_sending_does_not_lose_the_notice(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office)
    await pitch.services.games.cancel(game_id, author.id)
    (taken,) = await pitch.services.outbox.claim()
    assert await pitch.services.outbox.claim() == []
    pitch.clock.advance(minutes=5)
    (again,) = await pitch.services.outbox.claim()
    assert again.ids == taken.ids


async def test_temporary_failures_are_retried_with_growing_pauses(pitch: Field) -> None:
    author, office = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, office)
    await pitch.services.games.cancel(game_id, author.id)
    for attempt in range(1, 6):
        (delivery,) = await pitch.services.outbox.claim()
        await pitch.services.outbox.retry(delivery.ids)
        assert await pitch.services.outbox.claim() == []
        pitch.clock.advance(minutes=attempt)
    assert await pitch.services.outbox.claim() == []
    assert len(await pitch.notices(game_id, "cancelled", NoticeStatus.FAILED)) == 1
