"""«Назад» на каждом шаге: возвращает на шаг раньше и не теряет ответов."""

from aiogram.methods import AnswerCallbackQuery

from tests.e2e.world import Player, World


async def back(player: Player) -> None:
    await player.presses(player.dm, "Назад")


async def start_dialog(world: World) -> Player:
    vasya, office = world.person("Вася"), world.group("Офис")
    await vasya.writes("/creategame", office)
    await vasya.opens(world.telegram.last(office.id).url("Создать игру"))
    return vasya


async def test_author_walks_back_to_the_first_question_and_returns(world: World) -> None:
    vasya = await start_dialog(world)
    assert "Назад" not in vasya.dm.buttons  # раньше первого вопроса ничего нет
    await vasya.presses(vasya.dm, "Да, есть")
    for answer in ("10", "12", "пт, 15 января", "19:30"):
        await vasya.writes(answer)
    assert "0 из 12, минимум 10" in vasya.dm.text
    for question in ("Во сколько", "В какой день", "Максимум", "Минимум", "Поле уже есть"):
        await back(vasya)
        assert question in vasya.dm.text
    assert "Назад" not in vasya.dm.buttons

    # «Да, есть» и так среди ответов, второй кнопки с тем же смыслом нет
    assert vasya.dm.buttons == ["Да, есть", "Ещё ищем"]
    await vasya.presses(vasya.dm, "Да, есть")
    for kept in ("10", "12", "пт, 15 января", "19:30"):
        assert vasya.dm.text.endswith(f"Сейчас: <b>{kept}</b>")
        await vasya.presses(vasya.dm, "Оставить")
    assert "0 из 12, минимум 10" in vasya.dm.text
    assert "пт, 15 января, 19:30" in vasya.dm.text


async def test_answers_can_be_changed_on_the_way(world: World) -> None:
    vasya = await start_dialog(world)
    await vasya.presses(vasya.dm, "Да, есть")
    for answer in ("10", "12"):
        await vasya.writes(answer)
    await back(vasya)
    await back(vasya)
    # Прежний максимум меньше нового минимума: его нельзя оставить, но и минимум он не держит
    await vasya.writes("14")
    assert "Максимум" in vasya.dm.text
    assert not any("Оставить" in button for button in vasya.dm.buttons)
    await vasya.writes("16")
    await vasya.writes("15 января")
    await vasya.writes("19")
    assert "0 из 16, минимум 14" in vasya.dm.text


async def test_other_kind_of_game_asks_the_time_again(world: World) -> None:
    vasya = await start_dialog(world)
    await vasya.presses(vasya.dm, "Да, есть")
    for answer in ("10", "12", "15 января", "19"):
        await vasya.writes(answer)
    for _ in range(5):
        await back(vasya)
    await vasya.presses(vasya.dm, "Ещё ищем")
    for _ in range(3):
        await vasya.presses(vasya.dm, "Оставить")
    assert "Когда удобно" in vasya.dm.text
    await vasya.presses(vasya.dm, "19–22")
    assert "19:00–22:00" in vasya.dm.text
    await back(vasya)
    assert "Сейчас: <b>19:00–22:00</b>" in vasya.dm.text
    assert vasya.dm.buttons == ["18–21", "19–22", "20–23", "Другой день", "Назад"]


async def test_back_from_a_detail_leads_to_the_list(world: World) -> None:
    vasya = await start_dialog(world)
    await vasya.presses(vasya.dm, "Да, есть")
    for answer in ("10", "12", "15 января", "19"):
        await vasya.writes(answer)
    await vasya.presses(vasya.dm, "Детали")
    await vasya.presses(vasya.dm, "Место")
    await vasya.writes("Арена")
    assert "Где это на карте" in vasya.dm.text
    assert vasya.dm.buttons == ["Пропустить", "Назад"]
    await back(vasya)
    assert "Сейчас: <b>Арена</b>" in vasya.dm.text
    assert vasya.dm.buttons == ["Убрать", "Назад"]  # «Оставить» привело бы туда же, куда «Назад»
    await back(vasya)
    assert "Что добавим?" in vasya.dm.text
    await back(vasya)
    assert "📍 Арена" in vasya.dm.text
    await vasya.presses(vasya.dm, "Опубликовать")


async def test_empty_detail_has_one_way_out(world: World) -> None:
    vasya = await start_dialog(world)
    await vasya.presses(vasya.dm, "Да, есть")
    for answer in ("10", "12", "15 января", "19"):
        await vasya.writes(answer)
    for detail in ("Место", "Цена поля", "Правила"):
        await vasya.presses(vasya.dm, "Детали")
        await vasya.presses(vasya.dm, detail)
        assert vasya.dm.buttons == ["Назад"]
        await back(vasya)
        await back(vasya)
    assert "0 из 12, минимум 10" in vasya.dm.text


async def test_wrong_time_does_not_trap_the_author(world: World) -> None:
    vasya = await start_dialog(world)
    await vasya.presses(vasya.dm, "Да, есть")
    for answer in ("10", "12", "сегодня", "11:00"):
        await vasya.writes(answer)
    assert "уже прошло" in vasya.dm.text
    await back(vasya)
    assert "В какой день" in vasya.dm.text
    await vasya.writes("завтра")
    await vasya.presses(vasya.dm, "Другой день")
    await back(vasya)
    assert "Во сколько" in vasya.dm.text


async def test_author_leaves_editing_without_changes(world: World) -> None:
    vasya, office = world.person("Вася"), world.group("Офис")
    card = await world.new_game(vasya, office)
    await vasya.presses(vasya.dm, "Изменить")
    await vasya.presses(vasya.dm, "Минимум")
    await back(vasya)
    assert "Что меняем?" in vasya.dm.text
    await back(vasya)
    assert any("Ссылка" in button for button in vasya.dm.buttons)
    await vasya.writes("10")
    assert "Не понял" in vasya.dm.text

    game_id = card.callback("Иду").split(":")[2]
    await vasya.sends_callback(vasya.dm, f"m:day:{game_id}")
    await back(vasya)
    assert any("Ссылка" in button for button in vasya.dm.buttons)


async def test_old_question_cannot_move_the_dialog(world: World) -> None:
    vasya = await start_dialog(world)
    await vasya.presses(vasya.dm, "Да, есть")
    old = vasya.dm
    await vasya.writes("10")
    await vasya.writes("12")
    assert "не актуален" in await vasya.presses(old, "Назад")
    assert "В какой день" in vasya.dm.text


async def test_chat_choice_can_be_closed_or_repeated(world: World) -> None:
    vasya, office = world.person("Вася"), world.group("Офис")
    await vasya.writes("/creategame")
    await vasya.shares_chat(-1, office)
    await back(vasya)
    assert "В каком чате" in vasya.dm.text
    assert vasya.dm.markup.keyboard[1][0].text == "⬅️ Назад"
    await vasya.writes("⬅️ Назад")
    assert vasya.dm.markup.remove_keyboard is True


async def test_booker_walks_back(world: World) -> None:
    petya, office = world.person("Петя"), world.group("Офис")
    card = await world.new_gathering(world.person("Вася"), office, minimum=1)
    await petya.presses(card, "Иду")
    await petya.presses(card, "Бронирую я")
    await petya.opens(world.telegram.of(AnswerCallbackQuery)[-1].url)
    for answer in ("Арена", "19:30", "15000"):
        await petya.writes(answer)
    await petya.presses(petya.dm, "Точка на карте")
    await petya.writes("Абая 10")
    await petya.presses(petya.dm, "До скольки")
    await back(petya)
    assert "Арена" in petya.dm.text
    for question, kept in (("стоит всё поле", "15 000 ₸"), ("Во сколько", "19:30")):
        await back(petya)
        assert question in petya.dm.text
        assert f"Сейчас: <b>{kept}</b>" in petya.dm.text
    await back(petya)
    await petya.presses(petya.dm, "Оставить")
    assert "Открыть на карте" in petya.dm.buttons

    # Другое место: остальные ответы на месте, а точка прежнего ему не подходит
    for _ in range(3):
        await back(petya)
    assert "Назад" not in petya.dm.buttons
    await petya.writes("Стадион")
    assert "Стадион" in petya.dm.text
    assert "15 000 ₸" in petya.dm.text
    assert "Открыть на карте" not in petya.dm.buttons
