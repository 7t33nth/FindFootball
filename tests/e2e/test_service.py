import pytest
from aiogram.types import BotCommandScopeAllGroupChats, BotCommandScopeAllPrivateChats
from sqlalchemy import select

from app.db.models import Chat, User
from app.handlers.common import set_commands
from tests.e2e.world import World


async def test_commands_are_registered_for_private_and_groups(world: World) -> None:
    await set_commands(world.app.bot)
    scopes = {type(call.scope): call.commands for call in world.telegram.calls}  # type: ignore[attr-defined]
    private = {command.command for command in scopes[BotCommandScopeAllPrivateChats]}
    group = {command.command for command in scopes[BotCommandScopeAllGroupChats]}
    assert {"game", "games", "stats", "globalstats", "reminders", "privacy", "delete_me"} < private
    assert {"game", "stats", "globalstats"} < group
    assert "delete_me" not in group


async def test_every_listed_command_answers(world: World) -> None:
    await set_commands(world.app.bot)
    listed = {command.command for call in world.telegram.calls for command in call.commands}  # type: ignore[attr-defined]
    petya, office = world.person("Петя"), world.group("Офис")
    for command in listed | {"start"}:
        await petya.writes(f"/{command}")
        assert "Не понял" not in petya.dm.text, command
        before = len(world.telegram.screens(office.id))
        await petya.writes(f"/{command}@footbot", office)
        assert len(world.telegram.screens(office.id)) == before + 1, command


async def test_bot_introduces_itself_and_survives_removal(world: World) -> None:
    author, petya = world.person("Вася"), world.person("Петя")
    office, yard = world.group("Офис"), world.group("Двор")
    await author.moves_bot(office, present=True)
    assert "/game@footbot" in world.telegram.last(office.id).text

    card = await world.new_game(author, office)
    await author.manages_game()
    await author.presses(author.dm, "Позвать другой чат")
    await author.shares_chat(int(card.callback("Иду").split(":")[2]), yard)
    yard_card = world.telegram.last(yard.id)
    await author.moves_bot(office, present=False)
    async with world.sessions() as session:
        chat = await session.scalar(select(Chat).where(Chat.telegram_chat_id == office.id))
        assert chat is not None and not chat.is_active

    edits = card.edits
    await petya.presses(yard_card, "Иду")
    assert "1. Петя" in yard_card.text
    assert card.edits == edits


async def test_group_becomes_supergroup(world: World) -> None:
    author, petya = world.person("Вася"), world.person("Петя")
    old, new = world.group("Офис"), world.group("Офис")
    card = await world.new_game(author, old)
    await world.feed(message=world.message(old.as_chat(), None, migrate_to_chat_id=new.id))
    moved = world.telegram.last(new.id)
    assert moved.text == card.text
    await petya.presses(moved, "Иду")
    assert "1. Петя" in moved.text
    assert "Петя" not in card.text


async def test_games_opens_a_card_in_private(world: World) -> None:
    author, petya, office = world.person("Вася"), world.person("Петя"), world.group("Офис")
    await petya.writes("/games")
    assert "Ближайших игр нет" in petya.dm.text
    card = await world.new_game(author, office, place="Арена")
    await petya.presses(card, "Иду")
    await petya.writes("/games")
    assert petya.dm.buttons == ["пт, 15 января, 19:00, Арена"]
    await petya.presses(petya.dm, "Арена")
    assert "1. Петя" in petya.dm.text
    assert "Не смогу" in petya.dm.buttons


async def test_private_commands_in_group_lead_to_private(world: World) -> None:
    petya, office = world.person("Петя"), world.group("Офис")
    expected = {
        "/games": "Ближайших игр нет",
        "/privacy": "Что я храню",
        "/delete_me": "Удалить твои данные",
        "/reminders": "апоминани",
    }
    for command, answer in expected.items():
        await petya.writes(command, office)
        await petya.opens(world.telegram.last(office.id).url("Открыть личку"))
        assert answer in petya.dm.text


async def test_unknown_words_get_a_hint_only_in_private(world: World) -> None:
    petya, office = world.person("Петя"), world.group("Офис")
    await petya.writes("привет")
    assert "/help" in petya.dm.text
    await petya.writes("привет", office)
    assert world.telegram.screens(office.id) == []


async def test_author_deletes_own_data(world: World) -> None:
    """Игра автора отменяется, из чужой он выходит, имя пропадает отовсюду."""
    author, petya = world.person("Вася", "vasya"), world.person("Петя")
    office = world.group("Офис")
    own = await world.new_game(author, office)
    await petya.presses(own, "Иду")
    other = await world.new_game(petya, office, day="2027-01-16")
    await author.presses(other, "Иду")
    await petya.writes("/start")

    await author.writes("/delete_me")
    await author.presses(author.dm, "Нет, оставить")
    assert "1. Вася" in other.text
    assert "отменена" not in own.text.lower()
    await author.writes("/delete_me")
    await author.presses(author.dm, "Да, удалить")

    assert "данные удалены" in author.dm.text
    assert "отменена" in own.text.lower()
    assert "отменена" in petya.dm.text.lower()
    assert not [screen for screen in (own, other) if "Вася" in screen.text]
    async with world.sessions() as session:
        people = (await session.scalars(select(User).order_by(User.id))).all()
    assert [(user.telegram_id, user.username) for user in people] == [
        (None, None),
        (petya.id, None),
    ]
    assert "Вася" not in {user.first_name for user in people}


async def test_past_games_stay_without_a_name(world: World) -> None:
    author, petya, office = world.person("Вася"), world.person("Петя"), world.group("Офис")
    card = await world.new_game(author, office)
    await petya.presses(card, "Иду")
    await world.wait(days=3)
    await author.presses(author.dm, "Готово")
    await petya.writes("/delete_me")
    await petya.presses(petya.dm, "Да, удалить")

    assert "1. Удалённый игрок" in card.text
    await author.writes("/stats", office)
    assert "нет ни одной" in world.telegram.last(office.id).text
    # Тот же человек вернулся: для бота это уже другой игрок
    await petya.writes("/stats")
    assert "нет ни одной" in petya.dm.text


@pytest.mark.parametrize("command", ["/start", "/privacy"])
async def test_shared_list_is_announced(world: World, command: str) -> None:
    petya = world.person("Петя")
    await petya.writes(command)
    assert "/globalstats" in petya.dm.text
    assert "Скрыть меня" in petya.dm.text


async def test_unread_attendance_question_comes_to_the_chat(world: World) -> None:
    """Личка автора закрыта: вопрос приходит в чат, но отвечает на него только автор."""
    author, petya = world.person("Вася"), world.person("Петя")
    office = world.group("Офис")
    card = await world.new_game(author, office)
    await petya.presses(card, "Иду")
    await author.moves_bot(None, present=False)
    world.clock.advance(days=3)
    await world.tick()
    question = world.telegram.last(office.id)
    assert "Кто был на игре" in question.text
    assert "только" in (await petya.presses(question, "Петя")).lower()
    assert question.buttons[0] == "✓ Петя"
    await author.presses(question, "Петя")
    assert question.buttons[0] == "✗ Петя"
