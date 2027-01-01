"""Жизнь процесса: фоновая работа, остановка, сообщения о сбоях."""

import asyncio
import logging
import os
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from aiogram.methods import SendMessage
from sqlalchemy import select

from app import config, health
from app.db.models import NoticeStatus, Notification
from app.domain.schedule import auto_finish_at
from app.services import timekeeper
from tests.e2e.fake_telegram import forbidden
from tests.e2e.world import World

OWNER = 900


async def until(condition: Callable[[], bool]) -> None:
    """Ждёт настоящую фоновую работу, а не поддельные часы."""
    async with asyncio.timeout(5):
        while not condition():  # noqa: ASYNC110
            await asyncio.sleep(0.01)


async def test_background_delivers_without_waiting_for_the_schedule(world: World) -> None:
    author, office = world.person("Вася"), world.group("Офис")
    card = await world.new_game(author, office)
    world.background = False
    world.app.background.start()
    await world.person("Петя").presses(card, "Иду")
    await until(lambda: "1. Петя" in card.text)
    await world.app.background.stop()


async def test_stop_lets_started_sends_finish(world: World) -> None:
    author, petya, office = world.person("Вася"), world.person("Петя"), world.group("Офис")
    card = await world.new_game(author, office)
    await petya.presses(card, "Иду")
    await petya.writes("/start")
    await author.manages_game()
    world.background = False
    await author.presses(author.dm, "Отменить игру")
    await author.presses(author.dm, "Без причины")
    await author.presses(author.dm, "Да, отменить")

    world.telegram.gate = asyncio.Event()
    world.app.background.start()
    await until(lambda: world.telegram.waiting >= 2)
    stopping = asyncio.create_task(world.app.background.stop())
    await asyncio.sleep(0.05)
    assert not stopping.done()
    world.telegram.gate.set()
    await stopping

    assert "отменена" in petya.dm.text.lower()
    async with world.sessions() as session:
        statuses = {
            notice.status
            for notice in await session.scalars(
                select(Notification).where(Notification.kind == "cancelled")
            )
        }
    assert NoticeStatus.SENDING not in statuses


async def test_owner_hears_about_a_failure_once_and_without_names(
    world: World, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def broken(*_: object) -> None:
        raise RuntimeError("Секретный Вася")

    world.owner_id = OWNER
    world.restart()
    monkeypatch.setattr(world.app.services.games, "upcoming", broken)
    petya = world.person("Петя")
    with caplog.at_level(logging.INFO):
        for _ in range(3):
            await petya.writes("/activegames")

    assert "Что-то сломалось" in petya.dm.text
    [alert] = world.telegram.screens(OWNER)
    assert "RuntimeError, app/handlers/common.py" in alert.text
    assert "RuntimeError" in caplog.text
    for secret in ("Секретный", "Вася", "Петя"):
        assert secret not in alert.text
        assert secret not in caplog.text


async def test_unreachable_owner_does_not_break_the_answer(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(*_: object) -> None:
        raise RuntimeError

    world.owner_id = OWNER
    world.restart()
    world.telegram.fail_chat(OWNER, forbidden)
    monkeypatch.setattr(world.app.services.games, "upcoming", broken)
    petya = world.person("Петя")
    await petya.writes("/activegames")
    assert "Что-то сломалось" in petya.dm.text


async def test_heartbeat_needs_a_working_database(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    beats: list[None] = []
    world.alive = lambda: beats.append(None)
    world.restart()
    await world.app.background.tick()
    assert len(beats) == 1

    async def no_database() -> None:
        raise ConnectionError

    monkeypatch.setattr(world.app.services.timekeeper, "run_due", no_database)
    await world.app.background.tick()
    assert len(beats) == 1


def test_health_looks_at_the_age_of_the_last_beat(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    file = tmp_path / "alive"
    monkeypatch.setattr(config, "HEARTBEAT_FILE", file)
    assert not health.is_alive()
    health.beat()
    assert health.is_alive()
    old = time.time() - config.HEARTBEAT_SECONDS - 1
    os.utime(file, (old, old))
    assert not health.is_alive()


async def test_one_broken_game_does_not_stop_the_others(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    author, office = world.person("Вася"), world.group("Офис")
    broken = await world.new_game(author, office)
    healthy = await world.new_game(author, office, start="20:00")
    calls = iter([True])

    def fail_first(*arguments: object) -> object:
        if next(calls, False):
            raise RuntimeError
        return auto_finish_at(*arguments)  # type: ignore[arg-type]

    monkeypatch.setattr(timekeeper, "auto_finish_at", fail_first)
    world.clock.advance(days=5)
    await world.app.background.tick()
    await world.settle()
    assert "прошла" not in broken.text
    assert "прошла" in healthy.text
    await world.app.background.tick()
    await world.settle()
    assert "прошла" in broken.text


async def test_sending_stops_between_batches(world: World) -> None:
    world.app.outbox.stop()
    assert await world.app.outbox.deliver_due() == 0
    assert world.telegram.of(SendMessage) == []
