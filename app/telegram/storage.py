"""Диалоги в PostgreSQL: незаконченное создание игры переживает перезапуск."""

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from aiogram.fsm.state import State
from aiogram.fsm.storage.base import BaseStorage, StateType, StorageKey
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from app import config
from app.db.models import Dialog
from app.db.session import Sessions
from app.domain.clock import Clock


class DialogStorage(BaseStorage):
    def __init__(self, sessions: Sessions, clock: Clock) -> None:
        self._sessions = sessions
        self._clock = clock

    async def set_state(self, key: StorageKey, state: StateType = None) -> None:
        await self._save(key, {"state": state.state if isinstance(state, State) else state})

    async def get_state(self, key: StorageKey) -> str | None:
        dialog = await self._load(key)
        return None if dialog is None else dialog.state

    async def set_data(self, key: StorageKey, data: Mapping[str, Any]) -> None:
        await self._save(key, {"data": dict(data)})

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        dialog = await self._load(key)
        return {} if dialog is None else dict(dialog.data)

    async def close(self) -> None:
        """Подключением владеет приложение, закрывать здесь нечего."""

    async def _load(self, key: StorageKey) -> Dialog | None:
        async with self._sessions() as session:
            return await session.scalar(
                select(Dialog).where(
                    Dialog.chat_id == key.chat_id,
                    Dialog.user_id == key.user_id,
                    Dialog.updated_at > self._oldest(),
                )
            )

    async def _save(self, key: StorageKey, values: dict[str, Any]) -> None:
        now = self._clock.now()
        own = (Dialog.chat_id == key.chat_id, Dialog.user_id == key.user_id)
        async with self._sessions.begin() as session:
            await session.execute(delete(Dialog).where(*own, Dialog.updated_at <= self._oldest()))
            await session.execute(
                insert(Dialog)
                .values(chat_id=key.chat_id, user_id=key.user_id, updated_at=now, **values)
                .on_conflict_do_update(
                    index_elements=[Dialog.chat_id, Dialog.user_id],
                    set_={**values, "updated_at": now},
                )
            )
            await session.execute(
                delete(Dialog).where(*own, Dialog.state.is_(None), Dialog.data == {})
            )

    def _oldest(self) -> datetime:
        return self._clock.now() - config.DIALOG_TTL
