"""Сбои базы и Telegram: бот отвечает, ждёт и продолжает работу."""

import pytest
from aiogram.methods import EditMessageText, SendMessage
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.db.models import SignupStatus
from app.db.session import create_engine
from tests.e2e.fake_telegram import forbidden, network_down, too_many
from tests.e2e.world import World
from tests.integration.conftest import Field

OWNER = 900


async def test_database_goes_away_and_comes_back(world: World, engine: AsyncEngine) -> None:
    beats: list[None] = []
    world.owner_id, world.alive = OWNER, lambda: beats.append(None)
    world.restart()
    petya, office = world.person("Петя"), world.group("Офис")
    card = await world.new_game(world.person("Вася"), office)
    nowhere = create_engine(
        make_url(str(engine.url)).set(host="127.0.0.1", port=1).render_as_string(False)
    )
    world.background = False

    world.sessions.configure(bind=nowhere)
    assert "Что-то сломалось" in await petya.presses(card, "Иду")
    await petya.writes("/activegames")
    assert "Что-то сломалось" in petya.dm.text
    await world.app.background.tick()
    assert beats == []
    assert world.telegram.screens(OWNER)

    world.sessions.configure(bind=engine)
    assert "Ты в составе" in await petya.presses(card, "Иду")
    await world.app.background.tick()
    assert beats == [None]
    await world.settle()
    assert "1. Петя" in card.text
    await nowhere.dispose()


async def test_broken_connections_are_replaced(world: World, database_url: str) -> None:
    petya, office = world.person("Петя"), world.group("Офис")
    card = await world.new_game(world.person("Вася"), office)
    other = create_engine(database_url)
    async with other.connect() as connection:
        await connection.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = current_database() AND pid <> pg_backend_pid()"
            )
        )
    await other.dispose()
    assert "Ты в составе" in await petya.presses(card, "Иду")


@pytest.mark.parametrize("failure", [network_down, too_many(5), too_many(600)])
@pytest.mark.parametrize("kind", [SendMessage, EditMessageText])
async def test_telegram_failure_only_delays(world: World, failure: object, kind: object) -> None:
    author, petya, office = world.person("Вася"), world.person("Петя"), world.group("Офис")
    card = await world.new_game(author, office)
    await petya.writes("/start")
    await petya.presses(card, "Иду")
    await author.presses(author.dm, "Отменить игру")
    await author.presses(author.dm, "Без причины")
    world.background = False
    await author.presses(author.dm, "Да, отменить")
    world.telegram.fail_once(kind, failure)  # type: ignore[arg-type]
    await world.settle()
    await world.wait(minutes=2)
    assert "Игра отменена" in card.text
    assert [screen.text for screen in world.telegram.screens(petya.id)].count(
        "🚫 Игра пт, 15 января, 19:00 отменена."
    ) == 1


async def test_chat_that_threw_the_bot_out_does_not_stop_the_others(world: World) -> None:
    author, office = world.person("Вася"), world.group("Офис")
    card = await world.new_game(author, office)
    pitch = Field(world.sessions, world.clock, world.app.services)
    game_id = int(card.callback("Иду").split(":")[2])
    other = await pitch.chat()
    row = await pitch.row(game_id)
    await world.app.services.invites.invite(game_id, row.author_id, other.id)
    await world.settle()
    twin = world.telegram.last(other.telegram_chat_id)

    world.telegram.fail_chat(office.id, forbidden)
    petya = world.person("Петя")
    await petya.presses(twin, "Иду")
    assert "1. Петя" in twin.text
    assert await world.app.services.cards.outdated() == []
    assert len(await pitch.signups(game_id, SignupStatus.GOING)) == 1
