"""Отмена игры и её причина."""

from tests.e2e.fake_telegram import Screen
from tests.e2e.world import Group, Player, World


async def prepare(world: World) -> tuple[Player, Player, Group, Screen]:
    """Петя записан и получает сообщения, автор открыл отмену."""
    author, petya, office = world.person("Вася"), world.person("Петя"), world.group("Офис")
    card = await world.new_game(author, office)
    await petya.writes("/start")
    await petya.presses(card, "Иду")
    await author.presses(author.dm, "Отменить игру")
    return author, petya, office, card


async def test_everyone_sees_the_reason_the_author_wrote(world: World) -> None:
    author, petya, office, card = await prepare(world)
    await author.writes("Залило поле <совсем>")
    assert "Отменить игру пт, 15 января, 19:00?" in author.dm.text
    assert "Игра отменена" not in card.text
    await author.writes("Залило поле & раздевалку")
    await author.presses(author.dm, "Да, отменить")
    for screen in (petya.dm, world.telegram.last(office.id), card):
        assert "Залило поле &amp; раздевалку" in screen.text
        assert "совсем" not in screen.text
    # Отмена позади: следующее сообщение уже не причина
    await author.writes("Жаль")
    assert "Не понял" in author.dm.text


async def test_reason_can_be_chosen_or_skipped(world: World) -> None:
    author, petya, _, card = await prepare(world)
    await author.presses(author.dm, "Плохая погода")
    assert "Плохая погода" in author.dm.text
    await author.presses(author.dm, "Назад")
    await author.presses(author.dm, "Без причины")
    assert "погода" not in author.dm.text
    await author.presses(author.dm, "Да, отменить")
    assert "отменена" in petya.dm.text
    assert "ричина" not in petya.dm.text + card.text


async def test_author_changes_their_mind(world: World) -> None:
    author, _, _, card = await prepare(world)
    await author.writes("п" * 201)
    assert "не длиннее 200" in author.dm.text
    await author.presses(author.dm, "Назад")
    assert "Ссылка на игру" in " ".join(author.dm.buttons)
    await author.writes("Дождь")
    assert "Не понял" in author.dm.text
    assert "Игра отменена" not in card.text


async def test_written_reason_belongs_to_one_game(world: World) -> None:
    author, _, office, card = await prepare(world)
    await author.writes("Дождь")
    confirm = author.dm.callback("Да, отменить")
    other = await world.new_game(author, office, day="2027-01-16")
    await author.presses(author.dm, "Отменить игру")
    await author.writes("Заболел")
    assert "не актуален" in await author.sends_callback(author.dm, confirm)
    await author.presses(author.dm, "Да, отменить")
    assert "Заболел" in other.text
    assert "Игра отменена" not in card.text


async def test_author_without_private_chat_cancels_in_the_group(world: World) -> None:
    """Личка закрыта: вопрос задан в группе, и там хватает одних кнопок."""
    author, office = world.person("Вася"), world.group("Офис")
    card = await world.new_gathering(author, office, minimum=5)
    petya = world.person("Петя")
    await petya.writes("/start")
    await petya.presses(card, "Иду")
    await author.moves_bot(None, present=False)
    await world.wait(days=3)
    question = world.telegram.last(office.id)
    await author.presses(question, "Отменить игру")
    assert "Причину увидят все" in question.text
    assert "напиши" not in question.text
    await author.presses(question, "Мало людей")
    await author.presses(question, "Да, отменить")
    assert "Мало людей" in card.text
    assert "Мало людей" in petya.dm.text
