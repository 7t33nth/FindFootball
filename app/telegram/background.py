"""Фоновая работа: карточки и уведомления."""

import asyncio
import logging
from collections.abc import Awaitable, Callable

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app import config
from app.services.timekeeper import Timekeeper
from app.telegram.cards import CardUpdater
from app.telegram.outbox import OutboxWorker

logger = logging.getLogger(__name__)


class Background:
    """Одна задача по расписанию забирает всё, чему пришло время.

    После каждого действия людей `wake` запускает отправку сразу, не дожидаясь расписания.
    """

    def __init__(self, timekeeper: Timekeeper, cards: CardUpdater, outbox: OutboxWorker) -> None:
        self._timekeeper = timekeeper
        self._cards = cards
        self._outbox = outbox
        self._cards_wanted = asyncio.Event()
        self._outbox_wanted = asyncio.Event()
        self._loops: list[asyncio.Task[None]] = []
        self._scheduler = AsyncIOScheduler(timezone="UTC")

    def start(self) -> None:
        self._scheduler.add_job(
            self.tick,
            "interval",
            seconds=config.TICK_SECONDS,
            max_instances=1,
            coalesce=True,
        )
        self._scheduler.start()
        self._loops = [
            asyncio.create_task(self._loop(self._cards_wanted, self._update_cards)),
            asyncio.create_task(self._loop(self._outbox_wanted, self._send_notices)),
        ]
        self.wake()

    async def stop(self) -> None:
        self._scheduler.shutdown(wait=False)
        for loop in self._loops:
            loop.cancel()
        await asyncio.gather(*self._loops, return_exceptions=True)
        await self._cards.stop()

    def wake(self) -> None:
        self._cards_wanted.set()
        self._outbox_wanted.set()

    async def tick(self) -> None:
        """Раз в 30 секунд: сначала сроки, потом всё, что из них следует."""
        try:
            await self._timekeeper.run_due()
        finally:
            self.wake()

    async def _update_cards(self) -> None:
        await self._cards.start_updates(self._cards_wanted)

    async def _send_notices(self) -> None:
        await self._outbox.deliver_due()

    async def _loop(self, wanted: asyncio.Event, work: Callable[[], Awaitable[None]]) -> None:
        while True:
            await wanted.wait()
            wanted.clear()
            try:
                await work()
            except Exception:
                # База могла быть недоступна. Следующая попытка будет по расписанию
                logger.exception("Фоновая работа прервана")
