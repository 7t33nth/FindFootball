from tests.e2e.world import World


async def test_game_is_created_in_a_dialog_and_shown_in_the_chat(world: World) -> None:
    vasya, office = world.person("Вася"), world.group("Офис")
    await vasya.writes("/game", office)
    await vasya.opens(world.telegram.last(office.id).url("Создать игру"))
    assert "Поле уже есть?" in vasya.dm.text
    await vasya.presses(vasya.dm, "Да, есть")
    await vasya.presses(vasya.dm, "10")
    await vasya.presses(vasya.dm, "12")
    assert len(vasya.dm.buttons) == 14
    await vasya.presses(vasya.dm, "пт, 15 января")
    await vasya.presses(vasya.dm, "19:00")

    preview = vasya.dm
    assert preview.buttons == ["Опубликовать", "Добавить детали", "Изменить", "Отмена"]
    assert "пт, 15 января, 19:00" in preview.text
    await vasya.presses(preview, "Опубликовать")

    card = world.telegram.last(office.id)
    assert "Набираем состав" in card.text
    assert "Когда: пт, 15 января, 19:00" in card.text
    assert "До скольки: как пойдёт" in card.text
    assert "0 из 12, минимум 10" in card.text
    assert card.buttons == ["Иду", "Не смогу", "+1", "−1", "Позвать из другого чата"]
    assert "чате «Офис»" in vasya.dm.text


async def test_details_are_shown_on_the_card(world: World) -> None:
    card = await world.new_game(
        world.person("Вася"),
        world.group("Офис"),
        place="Арена <у дома> & Co",
        field_price="15 000 тг",
        end="01:00",
        rules="Без шипов",
    )
    assert "Место: Арена &lt;у дома&gt; &amp; Co" in card.text
    assert "Поле: 15 000 ₸" in card.text
    assert "До скольки: 01:00" in card.text
    assert "Правила: Без шипов" in card.text


async def test_wrong_answer_is_explained_and_nothing_is_lost(world: World) -> None:
    vasya, office = world.person("Вася"), world.group("Офис")
    await vasya.writes("/game", office)
    await vasya.opens(world.telegram.last(office.id).url("Создать игру"))
    await vasya.presses(vasya.dm, "Да, есть")
    await vasya.writes("много")
    assert "целое число" in vasya.dm.text
    await vasya.writes("10")
    await vasya.writes("8")
    assert "Минимум не может быть больше максимума" in vasya.dm.text
    await vasya.writes("12")
    await vasya.writes("завтра")
    assert "Выбери день кнопкой" in vasya.dm.text
    await vasya.sends_callback(vasya.dm, "a:day:2027-01-13")
    await vasya.writes("11:00")
    assert "Это время уже прошло" in vasya.dm.text
    await vasya.presses(vasya.dm, "Другой день")
    await vasya.sends_callback(vasya.dm, "a:day:2027-01-14")
    await vasya.writes("1130")
    assert "чт, 14 января, 11:30" in vasya.dm.text
    assert "0 из 12, минимум 10" in vasya.dm.text


async def test_dialog_survives_restart_and_expires_in_a_day(world: World) -> None:
    vasya, office = world.person("Вася"), world.group("Офис")
    await vasya.writes("/game", office)
    await vasya.opens(world.telegram.last(office.id).url("Создать игру"))
    await vasya.presses(vasya.dm, "Да, есть")
    world.restart()
    await vasya.writes("10")
    assert "максимум" in vasya.dm.text

    world.clock.advance(hours=24)
    screen, sent = vasya.dm, len(world.telegram.screens(vasya.id))
    assert "не актуален" in await vasya.presses(screen, "12")
    await vasya.writes("12")
    assert len(world.telegram.screens(vasya.id)) == sent


async def test_double_press_publishes_one_game(world: World) -> None:
    vasya, office = world.person("Вася"), world.group("Офис")
    await vasya.writes("/game", office)
    await vasya.opens(world.telegram.last(office.id).url("Создать игру"))
    await vasya.presses(vasya.dm, "Да, есть")
    for answer in ("10", "12"):
        await vasya.writes(answer)
    await vasya.sends_callback(vasya.dm, "a:day:2027-01-15")
    await vasya.writes("19")
    publish = vasya.dm.callback("Опубликовать")
    await vasya.sends_callback(vasya.dm, publish)
    await vasya.sends_callback(vasya.dm, publish)
    cards = [screen for screen in world.telegram.screens(office.id) if "Набираем" in screen.text]
    assert len(cards) == 1


async def test_preview_can_be_changed_or_dropped(world: World) -> None:
    vasya, office = world.person("Вася"), world.group("Офис")
    await vasya.writes("/game", office)
    await vasya.opens(world.telegram.last(office.id).url("Создать игру"))
    await vasya.presses(vasya.dm, "Да, есть")
    for _ in range(2):
        await vasya.presses(vasya.dm, "Не имеет значения")
    await vasya.sends_callback(vasya.dm, "a:day:2027-01-15")
    await vasya.writes("19.00")
    await vasya.presses(vasya.dm, "Изменить")
    await vasya.presses(vasya.dm, "Поле есть или нет")
    await vasya.presses(vasya.dm, "Нет, ещё ищем")
    await vasya.writes("с 20 до 23")
    assert "Поле ищем" in vasya.dm.text
    assert "пт, 15 января, с 20:00 до 23:00" in vasya.dm.text
    await vasya.presses(vasya.dm, "Отмена")
    assert "не публикуем" in vasya.dm.text
    assert len(world.telegram.screens(office.id)) == 1


async def test_game_from_private_uses_system_chat_picker(world: World) -> None:
    vasya, office = world.person("Вася"), world.group("Офис")
    await vasya.writes("/game")
    request = vasya.dm.markup.keyboard[0][0].request_chat
    assert request.bot_is_member is True
    await vasya.shares_chat(request.request_id, office)
    assert "Поле уже есть?" in vasya.dm.text


async def test_card_is_posted_in_the_topic_where_the_command_was_called(world: World) -> None:
    card = await world.new_game(world.person("Вася"), world.group("Офис"), thread_id=77)
    assert card.thread_id == 77


async def test_gathering_needs_three_hours_before_the_window(world: World) -> None:
    vasya, office = world.person("Вася"), world.group("Офис")
    await vasya.writes("/game", office)
    await vasya.opens(world.telegram.last(office.id).url("Создать игру"))
    await vasya.presses(vasya.dm, "Нет, ещё ищем")
    for _ in range(2):
        await vasya.presses(vasya.dm, "Не имеет значения")
    await vasya.sends_callback(vasya.dm, "a:day:2027-01-13")
    await vasya.writes("14:59-17:00")
    assert "меньше 3 часов" in vasya.dm.text
    await vasya.writes("15:00-17:00")
    assert "Публикуем?" in vasya.dm.text
