from tests.e2e.world import World


async def test_open_ended_game_takes_people_after_the_start(world: World) -> None:
    author, petya, kolya = (world.person(name) for name in ("Вася", "Петя", "Коля"))
    card = await world.new_game(author, world.group("Офис"))
    await petya.presses(card, "Иду")
    await world.wait(days=2, hours=8)

    await kolya.presses(card, "Иду")
    assert "2. Коля" in card.text

    await world.wait(hours=6)
    assert "Иду" in card.buttons
    await world.wait(hours=9)
    assert "Игра прошла" in card.text
    assert card.buttons == []


async def test_author_finishes_the_game(world: World) -> None:
    author, petya = world.person("Вася"), world.person("Петя")
    card = await world.new_game(author, world.group("Офис"))
    await petya.presses(card, "Иду")
    await author.manages_game()
    assert not any("Закончили" in button for button in author.dm.buttons)
    link = next(button for button in author.dm.buttons if "Ссылка" in button)
    forged = author.dm.callback(link).replace(":link:", ":finish:")
    assert "ещё не началась" in await author.sends_callback(author.dm, forged)
    assert "Иду" in card.buttons

    await world.wait(days=2, hours=8)
    await author.manages_game()
    await author.presses(author.dm, "Закончили")
    assert "Игра прошла" in card.text
    assert "1. Петя" in card.text
