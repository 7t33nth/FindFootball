from sqlalchemy import select

from app.db.models import User
from tests.e2e.world import World


async def test_start_in_private_greets_and_allows_messages(world: World) -> None:
    vasya = world.person("Вася")
    await vasya.writes("/start")

    assert "Тестбот" in vasya.dm.text
    assert "/creategame@footbot" in vasya.dm.text
    async with world.sessions() as session:
        user = (await session.execute(select(User))).scalar_one()
    assert (user.telegram_id, user.first_name, user.can_dm) == (vasya.id, "Вася", True)


async def test_game_in_group_answers_with_private_link(world: World) -> None:
    vasya, office = world.person("Вася"), world.group("Офис")
    for command in ("/creategame", "/creategame@footbot"):
        await vasya.writes(command, office)
        answer = world.telegram.last(office.id)
        assert answer.url("Создать игру").startswith("https://t.me/footbot?start=n_0_")


async def test_game_for_another_bot_is_ignored(world: World) -> None:
    await world.person("Вася").writes("/creategame@otherbot", world.group("Офис"))
    assert world.telegram.messages == {}


async def test_game_from_anonymous_admin_asks_for_own_name(world: World) -> None:
    office = world.group("Офис")
    anonymous = world.person("Group", "GroupAnonymousBot")
    await anonymous.writes("/creategame", office, sender_chat=office.as_chat())

    assert "от своего имени" in world.telegram.last(office.id).text
    async with world.sessions() as session:
        assert (await session.scalars(select(User))).all() == []


async def test_chat_link_survives_restart(world: World) -> None:
    vasya, office = world.person("Вася"), world.group("Офис")
    await vasya.writes("/creategame", office)
    before = world.telegram.last(office.id).url("Создать игру")
    world.restart()
    await vasya.writes("/creategame", office)
    assert world.telegram.last(office.id).url("Создать игру") == before
