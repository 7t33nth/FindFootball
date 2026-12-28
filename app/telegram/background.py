"""Фоновая работа: карточки и уведомления."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app import config
from app.services.timekeeper import Timekeeper
from app.telegram.alerts import Alerts
from app.telegram.cards import CardUpdater
from app.telegram.outbox import OutboxWorker


class Background:
    """Одна задача по расписанию забирает всё, чему пришло время.

    После каждого действия людей `wake` запускает отправку сразу, не дожидаясь расписания.
    """

    def __init__(
        self,
        timekeeper: Timekeeper,
        cards: CardUpdater,
        outbox: OutboxWorker,
        alerts: Alerts,
        alive: Callable[[], None],
    ) -> None:
        self._timekeeper = timekeeper
        self._cards = cards
        self._outbox = outbox
        self._alerts = alerts
        self._alive = alive
        self._stopping = False
        self._cards_wanted = asyncio.Event()
        self._outbox_wanted = asyncio.Event()
        self._loops: list[asyncio.Task[None]] = []
        self._scheduler = AsyncIOScheduler(timezone="UTC")

    def start(self) -> None:
        self._scheduler.add_job(
            self.tick,
            "interval",
            seconds=config.TICK_SECONDS,
            next_run_time=datetime.now(UTC),  # пока бот не работал, что-то могло наступить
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
        """Новое не начинает, а сообщения, которые уже в пути, отпускает.

        Оборванная отправка опасна повтором: Telegram мог принять сообщение, а база об этом
        не узнала бы.
        """
        self._scheduler.shutdown(wait=False)
        self._stopping = True
        self._outbox.stop()
        self.wake()
        cards = asyncio.create_task(self._cards.finish())
        _, late = await asyncio.wait([*self._loops, cards], timeout=config.SHUTDOWN_SECONDS)
        for task in late:
            task.cancel()
        await asyncio.gather(*late, return_exceptions=True)

    def wake(self) -> None:
        self._cards_wanted.set()
        self._outbox_wanted.set()

    async def tick(self) -> None:
        """Раз в 30 секунд: сначала сроки, потом всё, что из них следует."""
        try:
            await self._timekeeper.run_due()
        except ExceptionGroup as group:
            for error in group.exceptions:
                await self._alerts.report(error)
        except Exception as error:
            # База недоступна. Отметки о жизни нет, следующая попытка будет по расписанию
            await self._alerts.report(error)
            return
        self._alive()
        self.wake()

    async def _update_cards(self) -> None:
        await self._cards.start_updates(self._cards_wanted)

    async def _send_notices(self) -> None:
        await self._outbox.deliver_due()

    async def _loop(self, wanted: asyncio.Event, work: Callable[[], Awaitable[None]]) -> None:
        while True:
            await wanted.wait()
            if self._stopping:
                return
            wanted.clear()
            try:
                await work()
            except Exception as error:
                await self._alerts.report(error)
