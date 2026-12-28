"""Очередь уведомлений: что, кому и когда отправить.

Строки добавляются в той же транзакции, что и само событие, поэтому уведомление не может
потеряться или уйти о том, чего не случилось. Отправкой занимается `app.telegram.outbox`.
"""

from collections.abc import Iterable
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Chat,
    Game,
    GamePost,
    InviteStatus,
    NoticeStatus,
    Notification,
)


class Kind(StrEnum):
    # Во все чаты с карточкой
    GATHERED = "gathered"
    FIELD_FOUND = "field_found"
    FIELD_LOST = "field_lost"
    # Во все чаты и лично каждому записанному
    CHANGED = "changed"
    CANCELLED = "cancelled"
    # Лично
    CONFIRM_CHANGE = "confirm_change"
    CONFIRM_LAST_CALL = "confirm_last_call"
    SEAT_LOST = "seat_lost"
    PROMOTED = "promoted"
    CONFIRM_SQUAD = "confirm_squad"
    BOOKING_OBJECTION = "booking_objection"
    REMINDER_DAY = "reminder_day"
    REMINDER_SOON = "reminder_soon"
    # Автору
    INVITE_REQUEST = "invite_request"
    SHORTAGE_INVITE = "shortage_invite"
    SHORTAGE_NOTICE = "shortage_notice"
    DEADLINE = "deadline"
    ATTENDANCE = "attendance"


# То, что касается места в составе. Ушёл из состава: такие уведомления больше не нужны
SEAT_KINDS = frozenset(
    {
        Kind.CONFIRM_CHANGE,
        Kind.CONFIRM_LAST_CALL,
        Kind.PROMOTED,
        Kind.CONFIRM_SQUAD,
        Kind.BOOKING_OBJECTION,
        Kind.REMINDER_DAY,
        Kind.REMINDER_SOON,
    }
)


async def notify(
    session: AsyncSession,
    game: Game,
    kind: Kind,
    now: datetime,
    *,
    user_id: int | None = None,
    chat_id: int | None = None,
    send_at: datetime | None = None,
    payload: dict[str, Any] | None = None,
    event: object = None,
    once_per_game: bool = False,
) -> None:
    """Ставит уведомление в очередь. Повтор с тем же ключом ничего не добавляет.

    `event` отличает события, которые могут случиться с одной версией игры несколько раз.
    `once_per_game`: после изменения условий такое же уведомление второй раз не нужно.
    """
    recipient = f"u{user_id}" if user_id is not None else f"c{chat_id}"
    key = f"{game.id}:{recipient}:{kind}:{'any' if once_per_game else game.version}"
    if event is not None:
        key += f":{event}"
    values = {
        "game_id": game.id,
        "user_id": user_id,
        "chat_id": chat_id,
        "kind": kind,
        "game_version": game.version,
        "dedupe_key": key,
        "payload": payload or {},
        "send_at": send_at or now,
        "status": NoticeStatus.PENDING,
    }
    statement = insert(Notification).values(**values)
    await session.execute(
        # Снятое, но не отправленное уведомление можно поставить снова
        statement.on_conflict_do_update(
            index_elements=[Notification.dedupe_key],
            set_={
                "status": NoticeStatus.PENDING,
                "send_at": statement.excluded.send_at,
                "payload": statement.excluded.payload,
            },
            where=Notification.status == NoticeStatus.CANCELLED,
        )
    )


async def notify_people(
    session: AsyncSession,
    game: Game,
    kind: Kind,
    now: datetime,
    user_ids: Iterable[int],
    *,
    send_at: datetime | None = None,
    payload: dict[str, Any] | None = None,
) -> None:
    for user_id in user_ids:
        await notify(session, game, kind, now, user_id=user_id, send_at=send_at, payload=payload)


async def notify_chats(
    session: AsyncSession,
    game: Game,
    kind: Kind,
    now: datetime,
    *,
    payload: dict[str, Any] | None = None,
) -> None:
    """Во все группы, где есть карточка игры. В личке то же самое приходит лично."""
    chat_ids = await session.scalars(
        select(Chat.id)
        .join(GamePost, GamePost.chat_id == Chat.id)
        .where(
            GamePost.game_id == game.id,
            GamePost.invite_status == InviteStatus.APPROVED,
            Chat.is_active,
            Chat.telegram_chat_id < 0,
        )
        .order_by(Chat.id)
    )
    for chat_id in chat_ids.all():
        await notify(session, game, kind, now, chat_id=chat_id, payload=payload)


async def withdraw(
    session: AsyncSession,
    game_id: int,
    *,
    kinds: Iterable[Kind] | None = None,
    user_id: int | None = None,
) -> None:
    """Снимает ещё не отправленные уведомления."""
    statement = update(Notification).where(
        Notification.game_id == game_id, Notification.status == NoticeStatus.PENDING
    )
    if kinds is not None:
        statement = statement.where(Notification.kind.in_(list(kinds)))
    if user_id is not None:
        statement = statement.where(Notification.user_id == user_id)
    await session.execute(statement.values(status=NoticeStatus.CANCELLED))
