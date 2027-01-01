from urllib.parse import unquote

from aiogram.methods import AnswerCallbackQuery

from tests.e2e.fake_telegram import Screen, forbidden
from tests.e2e.world import Group, Player, World


async def reserve(world: World, player: Player, card: Screen) -> None:
    await player.presses(card, "Бронирую я")
    await player.opens(world.telegram.of(AnswerCallbackQuery)[-1].url)


async def test_gathering_goes_all_the_way_to_the_game(world: World) -> None:
    author, petya, kolya = (world.person(name) for name in ("Вася", "Петя", "Коля"))
    office = world.group("Офис")
    card = await world.new_gathering(author, office, minimum=2, approx_price="2000")
    assert "Поле ищем" in card.text
    assert "Когда: пт, 15 января, с 19:00 до 22:00" in card.text
    assert "С человека: примерно 2 000 ₸" in card.text
    for player in (petya, kolya):
        await player.writes("/start")
        await player.presses(card, "Иду")

    assert "ищем поле" in card.text
    assert "1. Петя (не ответил)" in card.text
    assert "Точно идёшь?" in petya.dm.text
    await petya.presses(petya.dm, "Да")
    assert "1. Петя\n2. Коля (не ответил)" in card.text

    await reserve(world, petya, card)
    assert "Точно идут: Петя\nНе ответили: Коля" in petya.dm.text
    assert "Поле бронирует Петя, ждём до 12:30" in card.text
    assert "Бронирую я" not in card.buttons
    for answer in ("Арена", "20.30", "5000"):
        await petya.writes(answer)
    assert "Поле: 5 000 ₸, сейчас по 2 500 ₸ с человека" in petya.dm.text
    await petya.presses(petya.dm, "Указать, до скольки")
    await petya.writes("22")
    await petya.presses(petya.dm, "Сохранить")

    assert "Игра собралась" in card.text
    assert "Когда: пт, 15 января, 20:30" in card.text
    assert "До скольки: 22:00" in card.text
    assert "Поле: 5 000 ₸, сейчас по 2 500 ₸ с человека" in card.text
    found = world.telegram.last(office.id)
    assert "Поле найдено" in found.text
    assert found.reply_to == card.message_id
    assert "Выходит 2 500 ₸ с человека, а думали 2 000 ₸" in kolya.dm.text

    await world.person("Зоя").presses(card, "Иду")
    assert "сейчас по 1 667 ₸ с человека" in card.text
    objection = kolya.dm
    assert "не ждём" in await kolya.presses(objection, "Не подходит")
    assert "Отказались:\n• Коля" in card.text


async def test_second_booker_is_told_to_wait(world: World) -> None:
    petya, kolya, office = world.person("Петя"), world.person("Коля"), world.group("Офис")
    card = await world.new_gathering(world.person("Вася"), office, minimum=2)
    await petya.presses(card, "Иду")
    await kolya.presses(card, "Иду")
    stale = card.callback("Бронирую я")
    await petya.presses(card, "Бронирую я")
    assert "уже бронирует другой" in await kolya.sends_callback(card, stale)
    await world.wait(minutes=30)
    assert "Бронирую я" in card.buttons
    assert "Поле бронирует" not in card.text


async def test_booker_marks_the_field_on_the_map(world: World) -> None:
    petya, office = world.person("Петя"), world.group("Офис")
    card = await world.new_gathering(world.person("Вася"), office, minimum=1)
    await petya.presses(card, "Иду")
    await reserve(world, petya, card)
    for answer in ("Арена", "19:00", "15000"):
        await petya.writes(answer)
    await petya.presses(petya.dm, "Указать точку на карте")
    await petya.presses(petya.dm, "Не указывать")
    await petya.presses(petya.dm, "Указать точку на карте")
    await petya.writes("где-то там")
    assert "По этому карту не открыть" in petya.dm.text
    await petya.writes("Абая 10, зал 2")
    await petya.presses(petya.dm, "Сохранить")
    link = card.url("Открыть на карте")
    assert unquote(link).endswith("/map/#Абая 10, зал 2")
    await petya.presses(petya.dm, "Отказаться от брони")
    assert "Открыть на карте" not in card.buttons


async def test_booker_gives_up_from_private(world: World) -> None:
    petya, office = world.person("Петя"), world.group("Офис")
    card = await world.new_gathering(world.person("Вася"), office, minimum=1)
    await petya.presses(card, "Иду")
    await reserve(world, petya, card)
    for answer in ("Арена", "19:00", "дорого", "0"):
        await petya.writes(answer)
    await petya.presses(petya.dm, "Сохранить")
    assert "Игра собралась" in card.text
    await petya.presses(petya.dm, "Отказаться от брони")
    assert "ищем поле" in card.text
    assert "Арена" not in card.text
    assert "Бронь сорвалась" in world.telegram.last(office.id).text
    assert "Бронирую я" in card.buttons


async def test_booker_gives_up_when_people_are_missing(world: World) -> None:
    petya, kolya, office = world.person("Петя"), world.person("Коля"), world.group("Офис")
    card = await world.new_gathering(world.person("Вася"), office, minimum=2)
    await petya.presses(card, "Иду")
    await kolya.presses(card, "Иду")
    await reserve(world, petya, card)
    for answer in ("Арена", "19:00", "дорого", "0"):
        await petya.writes(answer)
    await petya.presses(petya.dm, "Сохранить")
    await kolya.presses(card, "Не смогу")
    assert "Арена" in card.text
    await petya.presses(petya.dm, "Отказаться от брони")
    assert "Бронь снята" in petya.dm.text
    assert "Арена" not in card.text
    assert "Сначала соберём людей" in world.telegram.last(office.id).text
    assert "Бронирую я" not in card.buttons


async def test_wrong_booking_input_is_repeated(world: World) -> None:
    petya, office = world.person("Петя"), world.group("Офис")
    card = await world.new_gathering(world.person("Вася"), office, minimum=1)
    await petya.presses(card, "Иду")
    await reserve(world, petya, card)
    await petya.writes("А" * 101)
    assert "не длиннее 100" in petya.dm.text
    await petya.writes("Арена")
    await petya.writes("вечером")
    assert "Не понял время" in petya.dm.text
    await petya.writes("19")
    await petya.writes("дорого")
    assert "Не понял сумму" in petya.dm.text
    await petya.writes("9000")
    assert "Проверь и сохрани" in petya.dm.text


async def test_author_moves_the_gathering_to_another_day(world: World) -> None:
    author, office = world.person("Вася"), world.group("Офис")
    card = await world.new_gathering(author, office)
    await world.wait(days=1, hours=7)
    assert "так и не нашли" in author.dm.text
    await author.presses(author.dm, "Другой день")
    await author.sends_callback(author.dm, "a:day:2027-01-20")
    await author.presses(author.dm, "Сохранить")
    await world.wait(hours=2)
    assert "ср, 20 января, с 19:00 до 22:00" in card.text
    assert "отменена" not in card.text


async def test_author_starts_the_search_when_minimum_does_not_matter(world: World) -> None:
    author, office = world.person("Вася"), world.group("Офис")
    card = await world.new_gathering(author, office)
    panel = author.dm
    await world.person("Петя").presses(card, "Иду")
    await author.presses(panel, "Пора искать поле")
    assert "Люди есть, ищем поле" in card.text
    assert "Пора искать поле" not in panel.buttons


async def test_author_with_closed_private_chat_is_sent_back_there(world: World) -> None:
    author: Player = world.person("Вася")
    office: Group = world.group("Офис")
    await world.new_gathering(author, office)
    world.telegram.fail_chat(author.id, forbidden)
    await world.wait(days=1, hours=7)
    question = world.telegram.last(office.id)
    assert "Вася</a>\n⏳ Поле на" in question.text
    world.telegram.recover()
    await author.presses(question, "Другой день")
    assert "start=g_" in world.telegram.of(AnswerCallbackQuery)[-1].url
