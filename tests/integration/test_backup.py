"""Копия и восстановление на отдельной временной базе."""

import os
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import create_async_engine

from app.db.models import SignupStatus
from app.db.session import create_engine, create_sessions
from app.services.container import build_services
from scripts.postgres import DatabaseToolError, backup, restore
from tests.integration.conftest import Field

TEMPORARY = "football_restore_test"


@pytest.fixture
async def empty_database(database_url: str) -> AsyncIterator[str]:
    admin = create_async_engine(database_url, isolation_level="AUTOCOMMIT")
    async with admin.connect() as connection:
        await connection.execute(text(f"DROP DATABASE IF EXISTS {TEMPORARY}"))
        await connection.execute(text(f"CREATE DATABASE {TEMPORARY}"))
    url = make_url(database_url).set(database=TEMPORARY)
    yield url.render_as_string(hide_password=False)
    async with admin.connect() as connection:
        await connection.execute(text(f"DROP DATABASE {TEMPORARY} WITH (FORCE)"))
    await admin.dispose()


async def names(url: str) -> list[str]:
    engine = create_engine(url)
    async with engine.connect() as connection:
        rows = await connection.scalars(text("SELECT first_name FROM users ORDER BY id"))
        result = list(rows)
    await engine.dispose()
    return result


async def test_backup_restores_into_empty_and_used_database(
    pitch: Field, database_url: str, empty_database: str, tmp_path: Path
) -> None:
    author, chat = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, chat, max_players=1)
    await pitch.fill(game_id, chat, 1)
    copy = backup(database_url, tmp_path)
    restore(empty_database, copy)
    assert await names(empty_database) == ["Игрок 1", "Игрок 3"]
    before = copy.read_bytes()
    assert backup(empty_database, tmp_path, prefix="before-restore") != copy
    assert copy.read_bytes() == before

    # Восстановленная база рабочая: в ней есть и ограничения, и счётчики номеров
    engine = create_engine(empty_database)
    sessions = create_sessions(engine)
    restored = Field(sessions, pitch.clock, build_services(sessions, pitch.clock))
    newcomer = await restored.services.people.remember_user(7, "Новичок", None)
    where = await restored.services.people.remember_chat(chat.telegram_chat_id, chat.title)
    await restored.services.signups.join_queue(await restored.press(game_id, newcomer, where))
    assert len(await restored.signups(game_id, SignupStatus.WAITING)) == 1
    await engine.dispose()

    # Повторное восстановление убирает всё, что появилось после копии
    restore(empty_database, copy)
    assert await names(empty_database) == ["Игрок 1", "Игрок 3"]


async def test_broken_copy_changes_nothing(
    pitch: Field, database_url: str, empty_database: str, tmp_path: Path
) -> None:
    await pitch.person()
    copy = backup(database_url, tmp_path)
    restore(empty_database, copy)
    data = copy.read_bytes()

    copy.write_bytes(data[: len(data) // 2])
    with pytest.raises(DatabaseToolError, match="неполная"):
        restore(empty_database, copy)
    copy.write_bytes(data.replace(b"CREATE TABLE public.users", b"CREATE TABEL public.users"))
    with pytest.raises(DatabaseToolError, match="syntax error"):
        restore(empty_database, copy)
    assert await names(empty_database) == ["Игрок 1"]


async def test_failed_backup_leaves_no_file(database_url: str, tmp_path: Path) -> None:
    missing = make_url(database_url).set(database="no_such_base")
    with pytest.raises(DatabaseToolError, match="no_such_base"):
        backup(missing.render_as_string(hide_password=False), tmp_path)
    assert os.listdir(tmp_path) == []
