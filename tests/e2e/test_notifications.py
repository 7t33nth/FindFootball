from aiogram.methods import SendMessage

from tests.e2e.fake_telegram import forbidden, network_down
from tests.e2e.world import World


async def test_reminder_survives_a_restart_and_comes_once(world: World) -> None:
    petya, office = world.person("Петя"), world.group("Офис")
    card = await world.new_game(world.person("Вася"), office, place="Арена", field_price="9000")
    await petya.writes("/start")
    await petya.presses(card, "Иду")

    world.restart()
    await world.wait(days=1, hours=8)
    reminders = [s for s in world.telegram.screens(petya.id) if "Напоминаю" in s.text]
    assert len(reminders) == 1
    assert "игра пт, 15 января, 19:00" in reminders[0].text
    assert "Место: Арена" in reminders[0].text
    assert "с человека" not in reminders[0].text

    world.restart()
    await world.tick()
    assert len([s for s in world.telegram.screens(petya.id) if "Напоминаю" in s.text]) == 1

    await world.wait(hours=22)
    assert "Поле: 9 000 ₸, сейчас по 9 000 ₸ с человека" in petya.dm.text
    assert await petya.presses(petya.dm, "Буду") == "Отлично, ждём тебя!"
    await petya.presses(petya.dm, "Не смогу")
    assert "Отказались:\n• Петя" in card.text


async def test_players_who_never_wrote_to_the_bot_are_reminded_together(world: World) -> None:
    office = world.group("Офис")
    card = await world.new_game(world.person("Вася"), office)
    for name in ("Петя", "Коля", "Зоя"):
        await world.person(name).presses(card, "Иду")
    before = len(world.telegram.screens(office.id))
    await world.wait(days=1, hours=8)
    messages = world.telegram.screens(office.id)[before:]
    assert len(messages) == 1
    assert all(name in messages[0].text for name in ("Петя", "Коля", "Зоя"))
    assert messages[0].reply_to == card.message_id


async def test_blocked_bot_switches_the_reminder_to_a_mention(world: World) -> None:
    petya, office = world.person("Петя", "petya"), world.group("Офис")
    card = await world.new_game(world.person("Вася"), office)
    await petya.writes("/start")
    await petya.presses(card, "Иду")
    world.telegram.fail_chat(petya.id, forbidden)
    await world.wait(days=1, hours=8)
    assert world.telegram.last(office.id).text.startswith("@petya\n⏰ Напоминаю")


async def test_reminders_are_muted_in_one_tap_and_return_by_command(world: World) -> None:
    petya, office = world.person("Петя"), world.group("Офис")
    card = await world.new_game(world.person("Вася"), office)
    await petya.writes("/start")
    await petya.presses(card, "Иду")
    await world.wait(days=1, hours=8)
    assert "выключены" in await petya.presses(petya.dm, "Не напоминать")
    await world.wait(hours=22)
    assert len([s for s in world.telegram.screens(petya.id) if "Напоминаю" in s.text]) == 1
    await petya.writes("/reminders")
    assert "включены" in petya.dm.text


async def test_gathered_game_is_announced_once(world: World) -> None:
    petya, office = world.person("Петя"), world.group("Офис")
    card = await world.new_game(world.person("Вася"), office, minimum=1)
    for _ in range(2):
        await petya.presses(card, "Иду")
        await petya.presses(card, "Не смогу")
    news = [s for s in world.telegram.screens(office.id) if "Игра собралась!" in s.text]
    assert len(news) == 1
    assert news[0].reply_to == card.message_id


async def test_author_can_cancel_right_from_the_shortage_message(world: World) -> None:
    author, office = world.person("Вася"), world.group("Офис")
    card = await world.new_game(author, office, minimum=10)
    await world.wait(days=1, hours=8)
    assert "набралось 0 из 10 нужных" in author.dm.text
    await world.wait(hours=21)
    assert author.dm.buttons == ["Позвать ещё", "Отменить игру"]
    await author.presses(author.dm, "Отменить игру")
    await author.presses(author.dm, "Без причины")
    await author.presses(author.dm, "Да, отменить")
    assert "Игра отменена" in card.text


async def test_notice_waits_out_a_network_failure(world: World) -> None:
    author, office = world.person("Вася"), world.group("Офис")
    await world.new_game(author, office)
    await author.presses(author.dm, "Отменить игру")
    await author.presses(author.dm, "Без причины")
    world.telegram.fail_once(SendMessage, network_down)
    await author.presses(author.dm, "Да, отменить")
    news = "Игра пт, 15 января, 19:00 отменена."
    assert world.telegram.last(office.id).text != news
    await world.wait(minutes=1)
    assert world.telegram.last(office.id).text == news
