"""Права: любую кнопку можно подделать, поэтому каждая проверяется на сервере."""

import pkgutil
import re
from importlib import import_module
from pathlib import Path
from typing import Any

import pytest
from aiogram.filters.callback_data import CallbackData
from sqlalchemy import select

import app
from app import texts
from app.db.models import Game, GamePost, Notification, Signup, User
from tests.e2e.fake_telegram import Screen
from tests.e2e.world import Group, Player, World
from tests.integration.conftest import Field

CARD_ACTIONS = (
    "join", "queue", "decline", "confirm", "plus", "minus", "invite", "book", "object",
)  # fmt: skip
MANAGE_ACTIONS = (
    "menu", "edit", "day", "link", "invite", "search", "cancel", "finish",
)  # fmt: skip


def all_buttons(game_id: int, version: int, post_id: int) -> dict[str, list[str]]:
    """Все кнопки бота с правильными номерами чужой игры."""
    return {
        "g": [f"g:{action}:{game_id}:{version}" for action in CARD_ACTIONS],
        "m": [f"m:{action}:{game_id}" for action in MANAGE_ACTIONS],
        "b": [f"b:{game_id}"],
        "i": [f"i:{post_id}:1", f"i:{post_id}:0"],
        "c": [
            f"c:{game_id}:{reason}:{sure}"
            for reason in ("none", "weather", "own")
            for sure in (0, 1)
        ],
        "o": [f"o:{game_id}"],
        "a": ["a:day:2027-01-20", "a:has_field:yes", "a:has_field:back"],
        "t": ["t:place"],
        "d": ["d:publish", "d:change", "d:details", "d:drop", "d:save", "d:back"],
        "f": ["f:save", "f:end", "f:point", "f:no_point"],
        "s": ["s:start:0", "s:place:1", "s:ready:0"],
        # Эти кнопки действуют только на того, кто нажал
        "mute": ["mute"],
        "x": ["x:0"],
    }


async def snapshot(world: World) -> list[Any]:
    """Всё, что чужое нажатие не должно менять."""
    async with world.sessions() as session:
        return [
            (await session.execute(select(*model.__table__.columns).order_by(model.id))).all()
            for model in (Game, Signup, GamePost, Notification)
        ]


class Situation:
    """Поле ищут, Петя его бронирует, приглашение ещё одного чата ждёт автора."""

    author: Player
    petya: Player
    office: Group
    card: Screen
    data: dict[str, list[str]]


async def prepare(world: World, *, played: bool) -> Situation:
    situation = Situation()
    situation.author, situation.petya = world.person("Вася"), world.person("Петя")
    situation.office = world.group("Офис")
    if played:
        situation.card = await world.new_game(situation.author, situation.office, day="2027-01-14")
    else:
        situation.card = await world.new_gathering(situation.author, situation.office, minimum=1)
    await situation.petya.presses(situation.card, "Иду")
    game_id = int(situation.card.callback("Иду").split(":")[2])
    pitch = Field(world.sessions, world.clock, world.app.services)
    other = await pitch.chat()
    async with world.sessions() as session:
        petya_id = await session.scalar(
            select(User.id).where(User.telegram_id == situation.petya.id)
        )
    assert petya_id is not None
    await world.app.services.invites.invite(game_id, petya_id, other.id)
    if played:
        await world.wait(days=1, hours=8)
        await situation.author.manages_game()
        await situation.author.presses(situation.author.dm, "Закончили")
    else:
        await situation.petya.presses(situation.card, "Бронирую я")
    async with world.sessions() as session:
        version = await session.scalar(select(Game.version))
        post_id = await session.scalar(select(GamePost.id).order_by(GamePost.id.desc()))
    assert version is not None and post_id is not None
    situation.data = all_buttons(game_id, version, post_id)
    await world.settle()
    return situation


def test_list_of_buttons_is_complete() -> None:
    for module in pkgutil.walk_packages(app.__path__, "app."):
        import_module(module.name)
    prefixes = {button.__prefix__ for button in CallbackData.__subclasses__()}
    assert prefixes == set(all_buttons(1, 1, 1))
    handlers = "".join(file.read_text("utf-8") for file in Path("app/handlers").glob("*.py"))
    named = set(re.findall(r'F\.action == "(\w+)"', handlers))
    known = {
        data.split(":")[1]
        for group in all_buttons(1, 1, 1).values()
        for data in group
        if ":" in data
    }
    assert named <= known


@pytest.mark.parametrize("played", [False, True])
async def test_stranger_cannot_touch_someone_elses_game(world: World, played: bool) -> None:
    situation = await prepare(world, played=played)
    stranger, yard = world.person("Чужой"), world.group("Двор")
    await stranger.writes("/start")
    await stranger.writes("/start", yard)
    before = await snapshot(world)
    for group in situation.data.values():
        for data in group:
            for place in (stranger.id, yard.id):
                await stranger.sends_callback(Screen(place, 1, ""), data)
                assert await snapshot(world) == before, data
    for screen in world.telegram.screens(stranger.id):
        assert "Петя" not in screen.text


@pytest.mark.parametrize("played", [False, True])
async def test_player_cannot_act_for_the_author(world: World, played: bool) -> None:
    situation = await prepare(world, played=played)
    petya, card = situation.petya, situation.card
    await petya.writes("/start")
    before = await snapshot(world)
    author_only = [data for data in situation.data["m"] if ":invite:" not in data]
    for data in [*author_only, *situation.data["i"], *situation.data["c"]]:
        for screen in (card, petya.dm):
            answer = await petya.sends_callback(screen, data)
            assert answer in {*texts.REFUSALS.values(), texts.OLD_QUESTION}, data
            assert await snapshot(world) == before, data


async def test_player_cannot_act_for_the_booker(world: World) -> None:
    situation = await prepare(world, played=False)
    kolya = world.person("Коля")
    await kolya.presses(situation.card, "Иду")
    await kolya.writes("/start")
    before = await snapshot(world)
    assert "бронирует другой" in await kolya.sends_callback(
        situation.card, situation.data["g"][CARD_ACTIONS.index("book")]
    )
    await kolya.sends_callback(situation.card, situation.data["b"][0])
    async with world.sessions() as session:
        code = await session.scalar(select(Game.public_code))
    await kolya.opens(f"https://t.me/footbot?start=b_{code}")
    await kolya.writes("Моя арена")
    assert await snapshot(world) == before


async def test_commands_show_only_own_things(world: World) -> None:
    await prepare(world, played=True)
    stranger, yard = world.person("Чужой"), world.group("Двор")
    for command in ("/activegames", "/reminders", "/privacy", "/start"):
        await stranger.writes(command)
        assert "Петя" not in stranger.dm.text
        await stranger.writes(command, yard)
        assert "Петя" not in world.telegram.last(yard.id).text


async def test_someone_elses_dialog_buttons_do_nothing(world: World) -> None:
    """Предпросмотр чужой игры: нажатие другого человека его не публикует."""
    author, office, stranger = world.person("Вася"), world.group("Офис"), world.person("Чужой")
    await author.writes("/creategame", office)
    await author.opens(world.telegram.last(office.id).url("Создать игру"))
    await author.presses(author.dm, "Да, есть")
    before = len(world.telegram.screens(office.id))
    for data in all_buttons(1, 1, 1)["a"] + all_buttons(1, 1, 1)["d"]:
        await stranger.sends_callback(author.dm, data)
    assert "минимум" in author.dm.text
    assert len(world.telegram.screens(office.id)) == before
