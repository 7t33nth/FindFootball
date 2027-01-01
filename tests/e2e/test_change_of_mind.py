"""Отказ обратим: передумать можно под карточкой и под самим вопросом."""

import re

import pytest

from tests.e2e.fake_telegram import Screen
from tests.e2e.world import Player, World


async def asked(world: World, maximum: int) -> tuple[Screen, Player, Player]:
    """«Сбор» набрал минимум, и бот спросил каждого, точно ли он идёт."""
    petya, kolya = world.person("Петя"), world.person("Коля")
    card = await world.new_gathering(
        world.person("Вася"), world.group("Офис"), minimum=2, maximum=maximum
    )
    for player in (petya, kolya):
        await player.writes("/start")
        await player.presses(card, "Иду")
    assert "Точно идёшь?" in petya.dm.text
    return card, petya, kolya


@pytest.mark.parametrize("everyone", [False, True])
async def test_yes_after_no_returns_to_the_squad(world: World, everyone: bool) -> None:
    card, petya, kolya = await asked(world, maximum=3)
    question = petya.dm
    await petya.presses(question, "Не смогу")
    if everyone:
        await kolya.presses(kolya.dm, "Не смогу")
    assert "• Петя" in card.text
    await petya.presses(question, "Да")
    assert world.telegram.last_popup.startswith("✅ Ты в составе!")
    assert "• Петя" not in card.text
    assert re.search(r"\d\. Петя$", card.text, re.M)  # ответ уже есть, переспрашивать незачем
    assert "Точно идёшь?" in petya.dm.text
    assert len(world.telegram.screens(petya.id)) == 2


@pytest.mark.parametrize("everyone", [False, True])
async def test_card_button_after_no_returns_to_the_squad(world: World, everyone: bool) -> None:
    card, petya, kolya = await asked(world, maximum=3)
    await petya.presses(petya.dm, "Не смогу")
    if everyone:
        await kolya.presses(kolya.dm, "Не смогу")
    await petya.presses(card, "Иду")
    assert "• Петя" not in card.text
    assert "Петя" in card.text


async def test_reminder_answer_can_be_changed_both_ways(world: World) -> None:
    petya = world.person("Петя")
    card = await world.new_game(world.person("Вася"), world.group("Офис"))
    await petya.writes("/start")
    await petya.presses(card, "Иду")
    await world.wait(days=1, hours=8)
    reminder = petya.dm
    for _ in range(2):
        await petya.presses(reminder, "Не смогу")
        assert "• Петя" in card.text
        await petya.presses(reminder, "Буду")
        assert "1. Петя" in card.text
        assert "• Петя" not in card.text
    await world.wait(hours=22)
    assert "Будешь?" in petya.dm.text
    assert petya.dm is not reminder


async def test_taken_seat_means_the_waiting_list(world: World) -> None:
    card, petya, _ = await asked(world, maximum=2)
    await petya.presses(petya.dm, "Не смогу")
    await world.person("Зоя").presses(card, "Иду")
    assert "листе ожидания, номер 1" in await petya.presses(petya.dm, "Да")
    assert "Лист ожидания</b>:\n1. Петя" in card.text


async def test_old_question_does_not_return_to_a_changed_game(world: World) -> None:
    author, petya = world.person("Вася"), world.person("Петя")
    card = await world.new_game(author, world.group("Офис"))
    await petya.writes("/start")
    await petya.presses(card, "Иду")
    await world.wait(days=1, hours=8)
    await petya.presses(petya.dm, "Не смогу")
    await author.presses(author.dm, "Изменить")
    await author.presses(author.dm, "Время")
    await author.writes("21")
    await author.presses(author.dm, "Сохранить")
    assert "Условия изменились" in await petya.presses(petya.dm, "Буду")
    assert "• Петя" in card.text


async def test_private_card_shows_only_what_the_person_can_do(world: World) -> None:
    card, petya, _ = await asked(world, maximum=3)
    await petya.writes("/activegames")
    await petya.presses(petya.dm, "⚽")
    own = petya.dm
    assert own.buttons == ["Бронирую я", "Не смогу", "Гость", "Гость", "Позвать другой чат"]
    await petya.presses(own, "Не смогу")
    assert own.buttons == ["Иду", "Позвать другой чат"]
    await petya.presses(own, "Иду")
    assert "Не смогу" in own.buttons

    # Карточка в группе общая, поэтому кнопки там остаются, но отказ сам собой не снимается
    await petya.presses(card, "Не смогу")
    assert "нажми «Иду»" in await petya.presses(card, "➕ Гость")
    assert "• Петя" in card.text
