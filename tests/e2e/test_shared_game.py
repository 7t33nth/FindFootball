import re

from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendMessage

from tests.e2e.fake_telegram import forbidden, network_down, too_many
from tests.e2e.world import Group, Player, World


async def invite(world: World, player: Player, card_chat: Group, target: Group) -> None:
    """«Позвать другой чат» под карточкой и выбор чата системной кнопкой."""
    card = next(s for s in world.telegram.screens(card_chat.id) if "Иду" in s.buttons)
    await player.presses(card, "Позвать другой чат")
    await player.opens(world.telegram.of(AnswerCallbackQuery)[-1].url)
    request = player.dm.markup.keyboard[0][0].request_chat
    assert request.bot_is_member is True
    await player.shares_chat(request.request_id, target)


async def test_signup_in_one_chat_updates_the_card_in_another(world: World) -> None:
    author, petya = world.person("Вася"), world.person("Петя")
    office, dorm = world.group("Офис"), world.group("Общага")
    card = await world.new_game(author, office, maximum=12)
    await invite(world, author, office, dorm)
    twin = world.telegram.last(dorm.id)
    assert twin.text == card.text

    assert await petya.presses(twin, "Иду") == "✅ Ты в составе! Сейчас 1 из 12."
    assert "1. Петя" in card.text
    assert "1. Петя" in twin.text
    await petya.presses(card, "➕ Гость")
    assert "1. Петя +1" in twin.text
    assert "2 из 12" in card.text


async def test_invite_from_a_player_waits_for_the_author(world: World) -> None:
    author, petya, stranger = world.person("Вася"), world.person("Петя"), world.person("Зоя")
    office, dorm = world.group("Офис"), world.group("Общага")
    await world.new_game(author, office)
    await invite(world, petya, office, dorm)

    assert "Если согласится" in petya.dm.text
    assert world.telegram.screens(dorm.id) == []
    request = author.dm
    assert "Петя зовёт на твою игру" in request.text
    assert "«Общага»" in request.text

    refusal = await stranger.sends_callback(request, request.callback("Разрешить"))
    assert refusal == "🔒 Это может только автор игры."
    assert world.telegram.screens(dorm.id) == []

    await author.presses(request, "Разрешить")
    assert "Набираем состав" in world.telegram.last(dorm.id).text


async def test_rejected_chat_stays_without_a_card(world: World) -> None:
    author, petya = world.person("Вася"), world.person("Петя")
    office, dorm = world.group("Офис"), world.group("Общага")
    await world.new_game(author, office)
    await invite(world, petya, office, dorm)
    await author.presses(author.dm, "Отклонить")
    assert world.telegram.screens(dorm.id) == []
    await invite(world, petya, office, dorm)
    assert petya.dm.text == "❌ Автор уже отказал этому чату."


async def test_game_link_opens_a_card_in_private(world: World) -> None:
    author, guest = world.person("Вася"), world.person("Гость")
    card = await world.new_game(author, world.group("Офис"))
    await author.presses(author.dm, "Ссылка")
    found = re.search(r"https://t\.me/footbot\?start=g_[A-Za-z0-9_-]{22}", author.dm.text)
    assert found is not None
    await guest.opens(found[0])
    assert guest.dm.text == card.text
    await guest.presses(guest.dm, "Иду")
    assert "1. Гость" in card.text
    assert "1. Гость" in guest.dm.text
    assert "Управлять игрой" not in guest.dm.buttons

    await guest.opens("https://t.me/footbot?start=g_wrong")
    assert "Такой игры нет" in guest.dm.text
    await author.presses(author.dm, "Отменить игру")
    await author.presses(author.dm, "Без причины")
    await author.presses(author.dm, "Да, отменить")
    await guest.opens(found[0])
    assert "отменили" in guest.dm.text


async def test_full_game_offers_the_queue(world: World) -> None:
    author, petya, kolya = (world.person(name) for name in ("Вася", "Петя", "Коля"))
    office = world.group("Офис")
    card = await world.new_game(author, office, maximum=1)
    stale = card.callback("Иду")
    await petya.presses(card, "Иду")
    assert "ЗАПОЛНЕНО" in card.text
    assert card.buttons[0] == "В лист ожидания"

    assert "Заполнено" in await kolya.sends_callback(card, stale)
    assert "Лист ожидания" not in card.text
    assert "номер 1" in await kolya.presses(card, "В лист ожидания")
    assert "Лист ожидания</b>:\n1. Коля" in card.text

    await petya.presses(card, "Не смогу")
    assert "Лист ожидания" not in card.text
    assert "1. Коля" in card.text
    mention = world.telegram.last(office.id)
    assert mention.text.startswith(f'<a href="tg://user?id={kolya.id}">Коля</a>\n🎉')
    assert mention.reply_to == card.message_id


async def test_change_shows_old_and_new_and_reaches_every_chat(world: World) -> None:
    author, petya = world.person("Вася"), world.person("Петя")
    office, dorm = world.group("Офис"), world.group("Общага")
    card = await world.new_game(author, office, place="Арена")
    await author.writes("/start")
    await invite(world, author, office, dorm)
    await petya.writes("/start")
    await petya.presses(world.telegram.last(dorm.id), "Иду")

    await author.opens(await game_link(world, author))
    await author.presses(author.dm, "Управлять игрой")
    await author.presses(author.dm, "Изменить")
    await author.presses(author.dm, "Место")
    await author.writes("Стадион")
    await author.presses(author.dm, "Пропустить")
    assert "Сохраняем?" in author.dm.text
    await author.presses(author.dm, "Изменить")
    await author.presses(author.dm, "Время")
    await author.writes("20:00")
    assert "📍 <s>Арена</s> → Стадион" in author.dm.text
    await author.presses(author.dm, "Сохранить")

    # Что на что поменялось, пишет сообщение, а на карточке только то, что действует
    assert "📍 Стадион" in card.text
    assert "🗓 пт, 15 января, 20:00" in card.text
    assert "<s>" not in card.text
    assert "1. Петя 🤔 ждём ответа" in card.text
    for group in (office, dorm):
        message = world.telegram.last(group.id)
        assert "Игра изменилась" in message.text
        assert "<s>Арена</s> → <b>Стадион</b>" in message.text
        assert message.reply_to is not None
    assert "Ответь до чт, 14 января, 12:00" in petya.dm.text
    assert await petya.presses(petya.dm, "Буду") == "🙌 Отлично, ждём тебя!"
    assert "не ответил" not in card.text


async def game_link(world: World, author: Player) -> str:
    panel = next(s for s in world.telegram.screens(author.id) if "Ссылка" in s.buttons)
    await author.presses(panel, "Ссылка")
    found = re.search(r"https://\S+", panel.text)
    assert found is not None
    return found[0]


async def test_cancel_reaches_every_chat_and_every_player_once(world: World) -> None:
    author, petya, kolya = (world.person(name) for name in ("Вася", "Петя", "Коля"))
    office, dorm = world.group("Офис"), world.group("Общага")
    card = await world.new_game(author, office)
    panel = author.dm
    await invite(world, author, office, dorm)
    await petya.writes("/start")
    await petya.presses(card, "Иду")
    await kolya.presses(world.telegram.last(dorm.id), "Иду")

    await author.presses(panel, "Отменить игру")
    await author.presses(panel, "Без причины")
    assert "Отменить игру пт, 15 января, 19:00?" in panel.text
    await author.presses(panel, "Да, отменить")

    assert "Игра отменена" in card.text
    assert card.buttons == []
    assert petya.dm.text == "🚫 Игра пт, 15 января, 19:00 отменена."
    office_news = [s.text for s in world.telegram.screens(office.id) if "отменена." in s.text]
    dorm_news = [s.text for s in world.telegram.screens(dorm.id) if "отменена." in s.text]
    assert len(office_news) == 1
    assert len(dorm_news) == 2  # общее сообщение и упоминание Коли, который боту не писал
    assert sum("Коля" in text for text in dorm_news) == 1


async def test_markup_in_names_does_not_break_the_card(world: World) -> None:
    office = world.group("Офис")
    card = await world.new_game(world.person("Вася"), office, maximum=1)
    evil = world.person("<b>Вася</b> & Co")
    await evil.presses(card, "Иду")
    assert "1. &lt;b&gt;Вася&lt;/b&gt; &amp; Co" in card.text


async def test_long_squad_fits_into_one_message(world: World) -> None:
    author, office = world.person("Вася"), world.group("Офис")
    card = await world.new_game(author, office)
    world.background = False
    for number in range(210):
        answer = "Иду" if number < 150 else "Не смогу"
        await world.person(f"Игрок с длинным именем номер {number}").presses(card, answer)
    await world.settle()
    assert "Идут: 150" in card.text
    going, declined = card.text.split("\n\n❌")
    assert going.count("\n") > 60
    assert declined.count("•") > 10
    for people in (going, declined):
        assert re.search(r"\nи ещё \d+$", people)

    # Предпросмотр изменений стоит над такой же длинной карточкой
    await author.presses(author.dm, "Изменить")
    await author.presses(author.dm, "Правила")
    await author.writes("п" * 500)
    assert author.dm.text.startswith("👀 Так будет после изменений")


async def test_declined_are_listed_below_the_squad(world: World) -> None:
    author, petya, kolya, zoya = (world.person(name) for name in ("Вася", "Петя", "Коля", "Зоя"))
    card = await world.new_game(author, world.group("Офис"), maximum=1)
    await petya.presses(card, "Иду")
    await kolya.presses(card, "В лист ожидания")
    await zoya.presses(card, "Не смогу")
    assert card.text.endswith(
        "1. Петя\n\n⏳ <b>Лист ожидания</b>:\n1. Коля\n\n❌ <b>Отказались</b>:\n• Зоя"
    )
    world.clock.advance(minutes=1)
    await petya.presses(card, "Не смогу")
    assert card.text.endswith("1. Коля\n\n❌ <b>Отказались</b>:\n• Зоя\n• Петя")
    world.clock.advance(minutes=1)
    await kolya.presses(card, "Не смогу")
    await zoya.presses(card, "Иду")
    assert card.text.endswith("1. Зоя\n\n❌ <b>Отказались</b>:\n• Петя\n• Коля")


async def test_ordinary_presses_send_no_messages(world: World) -> None:
    """Запись, гости и отказ видны на карточке, отдельных сообщений о них нет."""
    author, petya, office = world.person("Вася"), world.person("Петя"), world.group("Офис")
    card = await world.new_game(author, office, field_price="6000")
    await petya.writes("/start")
    sent = len(world.telegram.messages)
    await petya.presses(card, "Иду")
    await petya.presses(card, "➕ Гость")
    await petya.presses(card, "➕ Гость")
    assert "1. Петя +2" in card.text
    assert "сейчас по 2 000 ₸ с человека" in card.text
    await petya.presses(card, "➖ Гость")
    assert "сейчас по 3 000 ₸ с человека" in card.text
    await petya.presses(card, "Не смогу")
    assert "Пока никто не записался" in card.text
    assert len(world.telegram.messages) == sent


async def test_same_card_is_not_an_error(world: World) -> None:
    """Правка без изменений: Telegram отвечает «message is not modified»."""
    author, petya, office = world.person("Вася"), world.person("Петя"), world.group("Офис")
    card = await world.new_game(author, office)
    await petya.presses(card, "Иду")
    edits = card.edits
    world.background = False
    await petya.presses(card, "➕ Гость")
    await petya.presses(card, "➖ Гость")
    await world.settle()
    assert await world.app.services.cards.outdated() == []
    assert card.edits == edits


async def test_deleted_card_does_not_stop_the_others(world: World) -> None:
    author, petya = world.person("Вася"), world.person("Петя")
    office, dorm = world.group("Офис"), world.group("Общага")
    card = await world.new_game(author, office)
    await invite(world, author, office, dorm)
    twin = world.telegram.last(dorm.id)
    card.deleted = True
    await petya.presses(twin, "Иду")
    assert "1. Петя" in twin.text


async def test_card_catches_up_after_a_network_failure(world: World) -> None:
    petya, office = world.person("Петя"), world.group("Офис")
    card = await world.new_game(world.person("Вася"), office)
    world.telegram.fail_once(EditMessageText, network_down)
    await petya.presses(card, "Иду")
    await world.settle()
    assert "1. Петя" in card.text


async def test_flood_control_is_waited_out(world: World) -> None:
    petya, office = world.person("Петя"), world.group("Офис")
    card = await world.new_game(world.person("Вася"), office)
    world.telegram.fail_once(EditMessageText, too_many(5))
    await petya.presses(card, "Иду")
    assert "1. Петя" in card.text


async def test_blocked_players_are_mentioned_in_one_message(world: World) -> None:
    author, office = world.person("Вася"), world.group("Офис")
    card = await world.new_game(author, office)
    players = [world.person("Петя"), world.person("Коля", "kolya")]
    for player in players:
        await player.writes("/start")
        await player.presses(card, "Иду")
        world.telegram.fail_chat(player.id, forbidden)
    await author.presses(author.dm, "Отменить игру")
    await author.presses(author.dm, "Без причины")
    await author.presses(author.dm, "Да, отменить")
    mentions = [
        call.text
        for call in world.telegram.of(SendMessage)
        if call.chat_id == office.id and "@kolya" in call.text
    ]
    assert len(mentions) == 1
    assert "Петя</a>, @kolya\n🚫 Игра" in mentions[0]


async def test_card_shows_only_current_limits(world: World) -> None:
    author, office = world.person("Вася"), world.group("Офис")
    card = await world.new_game(author, office, minimum=2)
    await author.presses(author.dm, "Изменить")
    rows = [[button.text for button in row] for row in author.dm.markup.inline_keyboard]
    assert rows[0] == ["👥 Минимум", "👥 Максимум"]
    await author.presses(author.dm, "Максимум")
    await author.writes("3")
    assert "было: максимум не важен" in author.dm.text
    await author.presses(author.dm, "Сохранить")
    assert "<b>Идут: 0 из 3, минимум 2</b>" in card.text
    assert "было" not in card.text
