from tests.e2e.fake_telegram import Screen
from tests.e2e.world import Group, Player, World


async def play(world: World, author: Player, group: Group, *players: Player) -> Screen:
    """Игра сыграна, автор ещё не отметил явку."""
    card = await world.new_game(author, group)
    for player in players:
        await player.presses(card, "Иду")
    await world.wait(days=2, hours=8)
    await finish(author)
    return card


async def finish(author: Player) -> None:
    await author.manages_game()
    await author.presses(author.dm, "Закончили")


async def test_open_ended_game_takes_people_after_the_start(world: World) -> None:
    author, petya, kolya = (world.person(name) for name in ("Вася", "Петя", "Коля"))
    card = await world.new_game(author, world.group("Офис"))
    await petya.presses(card, "Иду")
    await world.wait(days=2, hours=8)

    assert "Записаться" not in card.text
    await kolya.presses(card, "Иду")
    assert "2. Коля" in card.text

    await world.wait(hours=6)
    assert "Кто был" not in author.dm.text
    await world.wait(hours=9)
    assert "Кто был на игре пт, 15 января, 19:00?" in author.dm.text
    assert author.dm.buttons == ["✓ Петя", "✓ Коля", "Готово"]
    assert "Иду" not in card.buttons


async def test_author_marks_who_was_absent(world: World) -> None:
    author, petya, kolya = (world.person(name) for name in ("Вася", "Петя", "Коля"))
    office = world.group("Офис")
    await play(world, author, office, petya, kolya)
    question = author.dm

    await author.presses(question, "Петя")
    assert question.buttons == ["✗ Петя", "✓ Коля", "Готово"]
    await author.presses(question, "Петя")
    await author.presses(question, "Коля")
    assert question.buttons == ["✓ Петя", "✗ Коля", "Готово"]
    marks = question.callback("Коля")
    await author.presses(question, "Готово")
    assert "записал" in question.text

    assert "уже записана" in await author.sends_callback(question, marks)
    await author.writes("/stats", office)
    stats = world.telegram.last(office.id).text
    assert "1. Петя: 1 из 1 игры\n2. Коля: 0 из 1 игры" in stats


async def test_game_cannot_be_finished_before_it_starts(world: World) -> None:
    author, petya = world.person("Вася"), world.person("Петя")
    card = await world.new_game(author, world.group("Офис"))
    await petya.presses(card, "Иду")
    await author.manages_game()
    assert not any("Закончили" in button for button in author.dm.buttons)

    link = next(button for button in author.dm.buttons if "Ссылка" in button)
    forged = author.dm.callback(link).replace(":link:", ":finish:")
    assert "ещё не началась" in await author.sends_callback(author.dm, forged)
    assert "Иду" in card.buttons


async def test_silent_author_means_nobody_was_absent(world: World) -> None:
    author, petya = world.person("Вася"), world.person("Петя")
    office = world.group("Офис")
    await play(world, author, office, petya)
    await author.presses(author.dm, "Петя")
    await author.writes("/stats", office)
    assert "Петя" not in world.telegram.last(office.id).text

    await world.wait(hours=24)
    await author.writes("/stats", office)
    assert "Петя: 1 из 1 игры" in world.telegram.last(office.id).text


async def test_chat_stats_hide_people_from_other_chats(world: World) -> None:
    author, petya, zoya = (world.person(name) for name in ("Вася", "Петя", "Зоя"))
    office, yard = world.group("Офис"), world.group("Двор")
    card = await world.new_game(author, office)
    await author.manages_game()
    await author.presses(author.dm, "Позвать другой чат")
    game_id = int(card.callback("Иду").split(":")[2])
    await author.shares_chat(game_id, yard)
    yard_card = world.telegram.last(yard.id)
    await petya.presses(card, "Иду")
    await zoya.presses(yard_card, "Иду")
    await world.wait(days=2, hours=8)
    await finish(author)
    await author.presses(author.dm, "Готово")

    await petya.writes("/stats", office)
    assert "Петя" in world.telegram.last(office.id).text
    assert "Зоя" not in world.telegram.last(office.id).text
    await petya.writes("/stats", yard)
    assert "Зоя" in world.telegram.last(yard.id).text
    assert "Петя" not in world.telegram.last(yard.id).text


async def test_hidden_player_stays_in_own_chat_only(world: World) -> None:
    author, petya, kolya = (world.person(name) for name in ("Вася", "Петя", "Коля"))
    office = world.group("Офис")
    await play(world, author, office, petya, kolya)
    await author.presses(author.dm, "Готово")

    await kolya.writes("/globalstats", office)
    table = world.telegram.last(office.id)
    assert "Петя: 1 из 1 игры" in table.text
    assert "Офис" not in table.text

    # Кнопка под чужим сообщением действует на того, кто нажал
    assert "больше нет" in await petya.presses(table, "Скрыть меня")
    assert "Петя" not in table.text
    assert "Коля" in table.text
    await petya.writes("/globalstats")
    assert "Петя" not in petya.dm.text
    await kolya.writes("/stats", office)
    assert "Петя: 1 из 1 игры" in world.telegram.last(office.id).text
    await petya.writes("/stats")
    assert "Твоя явка: 1 из 1 игры" in petya.dm.text

    assert "снова" in await petya.presses(table, "Показать меня")
    assert "Петя" in table.text


async def test_stats_before_the_first_game(world: World) -> None:
    petya, office = world.person("Петя"), world.group("Офис")
    for command in ("/stats", "/globalstats"):
        await petya.writes(command, office)
        assert "нет ни одной" in world.telegram.last(office.id).text
        await petya.writes(command)
        assert "нет ни одной" in petya.dm.text


async def test_huge_squad_fits_the_keyboard(world: World) -> None:
    author, office = world.person("Вася"), world.group("Офис")
    card = await world.new_game(author, office)
    people = [world.person(f"Игрок {number}") for number in range(105)]
    world.background = False
    for player in people:
        await player.presses(card, "Иду")
    world.background = True
    await world.wait(days=2, hours=8)
    await finish(author)
    assert len(author.dm.buttons) == 99
    await author.presses(author.dm, "Готово")
    await author.writes("/stats", office)
    assert "105. " in world.telegram.last(office.id).text
