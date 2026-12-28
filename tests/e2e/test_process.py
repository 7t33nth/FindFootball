"""Настоящий процесс бота: запуск, остановка и внезапная смерть."""

import asyncio
import os
import signal
import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from sqlalchemy import func, select, update

from app.db.models import NoticeStatus, Notification
from app.db.session import Sessions
from app.domain.clock import SystemClock
from app.services.container import build_services
from app.services.people import ChatInfo, Person
from tests.e2e.telegram_server import TelegramServer
from tests.integration.conftest import Field


class Process:
    """Бот в отдельном процессе с той же тестовой базой."""

    def __init__(self, database_url: str, temporary: Path) -> None:
        self.telegram = TelegramServer()
        self._environment = {
            **os.environ,
            "DATABASE_URL": database_url,
            "BOT_TOKEN": "42:TEST",
            "ADMIN_TELEGRAM_ID": "",
            "TMPDIR": str(temporary),
            "TEMP": str(temporary),
        }
        self._process: asyncio.subprocess.Process | None = None

    @asynccontextmanager
    async def running(self) -> AsyncIterator[asyncio.subprocess.Process]:
        url = await self.telegram.start()
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            *("-m", "tests.e2e.run_bot", url),
            env=self._environment,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            yield process
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
            await self.telegram.stop()


@pytest.fixture
def bot(database_url: str, tmp_path: Path) -> Process:
    return Process(database_url, tmp_path)


@pytest.fixture
def real_time(sessions: Sessions) -> Field:
    """Процесс живёт по настоящим часам, поэтому и данные готовим по ним."""
    clock = SystemClock()
    return Field(sessions, clock, build_services(sessions, clock))  # type: ignore[arg-type]


async def until(condition: Callable[[], Awaitable[bool]]) -> None:
    async with asyncio.timeout(20):
        while not await condition():  # noqa: ASYNC110
            await asyncio.sleep(0.05)


async def cancelled_game(pitch: Field) -> tuple[ChatInfo, Person]:
    """Отменённая игра: чату и игроку пора сообщить об этом."""
    author, player, chat = await pitch.person(), await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, chat)
    await pitch.join(game_id, player, chat)
    await pitch.services.games.cancel(game_id, author.id)
    return chat, player


async def left_to_send(sessions: Sessions) -> int:
    async with sessions() as session:
        return (
            await session.scalar(
                select(func.count())
                .select_from(Notification)
                .where(Notification.status.in_([NoticeStatus.PENDING, NoticeStatus.SENDING]))
            )
        ) or 0


async def test_bot_starts_answers_and_sends(
    bot: Process, real_time: Field, sessions: Sessions, tmp_path: Path
) -> None:
    author, player, chat = (
        await real_time.person(),
        await real_time.person(),
        await real_time.chat(),
    )
    game_id = await real_time.game(author, chat)
    async with bot.running():
        bot.telegram.press(player.telegram_id, chat.telegram_chat_id, f"g:join:{game_id}:1")

        async def answered() -> bool:
            return bot.telegram.calls["answerCallbackQuery"] == 1 and bool(bot.telegram.sent)

        await until(answered)
        assert bot.telegram.sent[0][0] == chat.telegram_chat_id
        assert bot.telegram.calls["setMyCommands"] == 2
        assert (tmp_path / "findfootball.alive").exists()
    assert len(await real_time.signups(game_id, "going")) == 1  # type: ignore[arg-type]


async def test_death_in_the_middle_of_sending_loses_nothing(
    bot: Process, real_time: Field, sessions: Sessions
) -> None:
    chat, player = await cancelled_game(real_time)
    bot.telegram.silent.clear()
    async with bot.running() as process:

        async def both_are_on_the_way() -> bool:
            return {chat_id for chat_id, _ in bot.telegram.sent} >= {
                chat.telegram_chat_id,
                player.telegram_id,
            }

        await until(both_are_on_the_way)
        process.kill()
        await process.wait()
    assert await left_to_send(sessions) == 2

    # Занятые строки освобождаются через несколько минут, здесь это время уже прошло
    async with sessions.begin() as session:
        await session.execute(update(Notification).values(locked_until=None))
    async with bot.running():

        async def all_sent() -> bool:
            return await left_to_send(sessions) == 0

        await until(all_sent)
    to_player = [text for chat_id, text in bot.telegram.sent if chat_id == player.telegram_id]
    # Telegram принял сообщение, но бот умер, не узнав об этом: повтор здесь неизбежен
    assert len(to_player) == 2
    assert len(set(to_player)) == 1


@pytest.mark.skipif(sys.platform == "win32", reason="в Windows нет SIGTERM, бот там не служба")
async def test_ordinary_stop_waits_for_the_answer_of_telegram(
    bot: Process, real_time: Field, sessions: Sessions
) -> None:
    await cancelled_game(real_time)
    bot.telegram.silent.clear()
    async with bot.running() as process:

        async def something_is_on_the_way() -> bool:
            return len(bot.telegram.sent) >= 2

        await until(something_is_on_the_way)
        process.send_signal(signal.SIGTERM)
        await asyncio.sleep(0.3)
        assert process.returncode is None
        bot.telegram.silent.set()
        async with asyncio.timeout(10):
            assert await process.wait() == 0
    async with sessions() as session:
        sending = select(Notification.id).where(Notification.status == NoticeStatus.SENDING)
        assert (await session.scalars(sending)).all() == []
