from sqlalchemy import func, select

from app.db.models import Chat, Game, NoticeStatus, Notification, Signup, User
from scripts import demo
from scripts.metrics import collect
from tests.integration.conftest import Field


async def test_demo_shows_four_different_games(pitch: Field) -> None:
    short, shared, gathering, played = await demo.fill(pitch.sessions, pitch.clock.now())
    for card in (short, shared, gathering, played):
        assert "(демо)" in card
    assert "6 из 12, минимум 10" in short
    assert "ЗАПОЛНЕНО" in shared
    assert "Лист ожидания" in shared
    assert "Поле бронирует" in gathering
    assert "Игра прошла" in played
    assert "В составе 9 человек" in played
    assert "Поле: 20 000 ₸, по 2 223 ₸ с человека" in played


async def test_demo_can_be_repeated_and_leaves_real_data_alone(pitch: Field) -> None:
    author, chat = await pitch.person(), await pitch.chat()
    game_id = await pitch.game(author, chat)
    await pitch.fill(game_id, chat, 2)
    models = (Game, User, Chat, Signup)

    async def sizes() -> list[int | None]:
        async with pitch.sessions() as session:
            return [
                await session.scalar(select(func.count()).select_from(model)) for model in models
            ]

    real = await sizes()
    await demo.fill(pitch.sessions, pitch.clock.now())
    once = await sizes()
    await demo.fill(pitch.sessions, pitch.clock.now())
    assert await sizes() == once != real
    await demo.clear(pitch.sessions)
    assert await sizes() == real
    assert await pitch.row(game_id) is not None


async def test_demo_sends_nothing_and_is_not_counted(pitch: Field) -> None:
    before = await collect(pitch.sessions, owner_telegram_id=1)
    await demo.fill(pitch.sessions, pitch.clock.now())
    for _ in range(3):
        assert await pitch.services.cards.outdated() == []
        assert await pitch.services.outbox.claim() == []
        pitch.clock.advance(days=2)
        await pitch.services.timekeeper.run_due()
    async with pitch.sessions() as session:
        pending = select(Notification.id).where(Notification.status == NoticeStatus.PENDING)
        assert (await session.scalars(pending)).all() == []
    assert await pitch.services.stats.everywhere() == []
    assert await collect(pitch.sessions, owner_telegram_id=1) == before


async def test_demo_appears_all_at_once(pitch: Field) -> None:
    """Сценарий работает на живой базе: недоделанное демо бот увидеть не должен."""
    engine = pitch.sessions.kw["bind"]
    async with engine.connect() as connection, connection.begin() as transaction:
        await demo.fill(demo.single_transaction(connection), pitch.clock.now())
        async with pitch.sessions() as session:
            assert (await session.scalars(select(Game))).all() == []
        await transaction.commit()
    async with pitch.sessions() as session:
        assert len((await session.scalars(select(Game).where(Game.is_demo))).all()) == 4
