"""Много игр и нажатий сразу: лимиты Telegram целы, на карточках последнее состояние."""

import asyncio
import random
from bisect import bisect_left
from collections import defaultdict
from heapq import heappop, heappush
from itertools import count
from typing import Any

from aiogram.methods import EditMessageText, SendMessage, TelegramMethod
from sqlalchemy import select

from app.db.models import Chat, Game, GamePost
from app.services.views import build_view
from app.telegram.card import card_text
from tests.e2e.world import World
from tests.integration.conftest import Field

GAMES, CHATS, PRESSES, PEOPLE = 20, 5, 200, 40
OWNER = 900


class VirtualTime:
    """Время, которое перескакивает к ближайшему ожиданию: минуты лимитов проходят за секунды."""

    def __init__(self) -> None:
        self.now = 0.0
        self._sleepers: list[tuple[float, int, asyncio.Future[None]]] = []
        self._order = count()

    async def sleep(self, seconds: float) -> None:
        awake = asyncio.get_running_loop().create_future()
        heappush(self._sleepers, (self.now + seconds, next(self._order), awake))
        await awake

    async def run(self) -> None:
        while True:
            await asyncio.sleep(0.002)  # за это время проснувшиеся успевают поработать с базой
            if self._sleepers:
                self.now = max(self.now, self._sleepers[0][0])
            while self._sleepers and self._sleepers[0][0] <= self.now:
                awake = heappop(self._sleepers)[2]
                if not awake.done():
                    awake.set_result(None)


def busiest(moments: list[float], seconds: float) -> int:
    ordered = sorted(moments)
    return max(bisect_left(ordered, start + seconds) - index for index, start in enumerate(ordered))


async def test_twenty_games_in_five_chats(world: World) -> None:
    clock = VirtualTime()
    sent: list[tuple[float, int]] = []

    def record(method: TelegramMethod[Any]) -> Exception | None:
        if isinstance(method, SendMessage | EditMessageText):
            sent.append((clock.now, int(method.chat_id or 0)))
        return None

    world.monotonic = lambda: clock.now
    world.pause = clock.sleep
    world.background = False
    world.telegram.failures.append(record)
    world.owner_id = OWNER
    world.restart()

    # Худший случай: все игры в одних и тех же чатах
    pitch = Field(world.sessions, world.clock, world.app.services)
    author = await pitch.person()
    chats = [await pitch.chat() for _ in range(CHATS)]
    games = []
    for _ in range(GAMES):
        games.append(await pitch.game(author, chats[0], min_players=5, max_players=12))
        for chat in chats[1:]:
            await world.app.services.invites.invite(games[-1], author.id, chat.id)

    ticking = asyncio.create_task(clock.run())
    world.app.background.start()
    dice, people = random.Random(1), [world.person(f"Игрок {n}") for n in range(PEOPLE)]
    gate = asyncio.Semaphore(10)

    async def press() -> None:
        player, chat, game_id = dice.choice(people), dice.choice(chats), dice.choice(games)
        action = dice.choice(["join", "join", "join", "queue", "decline", "plus", "minus"])
        async with gate:
            version = (await pitch.row(game_id)).version
            await player.presses_card(chat.telegram_chat_id, f"g:{action}:{game_id}:{version}")

    await asyncio.gather(*(press() for _ in range(PRESSES)))
    async with asyncio.timeout(60):
        while not await everything_is_shown(world):  # noqa: ASYNC110
            await asyncio.sleep(0.05)
    await world.app.background.stop()
    ticking.cancel()

    assert world.telegram.screens(OWNER) == [], "под нагрузкой что-то сломалось"
    by_chat = defaultdict(list)
    for moment, chat_id in sent:
        by_chat[chat_id].append(moment)
    assert busiest([moment for moment, _ in sent], 1) <= 30
    for chat in chats:
        assert busiest(by_chat[chat.telegram_chat_id], 1) == 1
        assert busiest(by_chat[chat.telegram_chat_id], 60) <= 20
    await assert_cards_are_true(world)


async def everything_is_shown(world: World) -> bool:
    return (
        not await world.app.services.cards.outdated() and not await world.app.outbox.deliver_due()
    )


async def assert_cards_are_true(world: World) -> None:
    async with world.sessions() as session:
        rows = (
            await session.execute(
                select(GamePost, Chat, Game)
                .join(Chat, Chat.id == GamePost.chat_id)
                .join(Game, Game.id == GamePost.game_id)
            )
        ).all()
        assert len(rows) == GAMES * CHATS
        for post, chat, game in rows:
            assert post.message_id is not None
            screen = world.telegram.messages[chat.telegram_chat_id, post.message_id]
            assert screen.text == card_text(await build_view(session, game))
    cards = [screen for screen in world.telegram.messages.values() if "Иду" in screen.buttons]
    assert len([card for card in cards if card.chat_id < 0]) <= GAMES * CHATS
