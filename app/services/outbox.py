"""Выдача уведомлений на отправку и запись результата.

Строка занимается на время отправки (`sending`, `locked_until`). Если процесс упал, срок
истечёт и её возьмут снова. Сбой ровно между отправкой и записью результата даёт повтор:
Telegram не позволяет проверить, дошло ли сообщение.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import batched
from typing import Any

from sqlalchemy import ColumnElement, and_, or_, select, true, update
from sqlalchemy.ext.asyncio import AsyncSession

from app import config
from app.db.models import (
    Chat,
    Game,
    GamePost,
    InviteStatus,
    NoticeStatus,
    Notification,
    Signup,
    SignupStatus,
    User,
)
from app.db.session import Sessions
from app.domain.clock import Clock
from app.domain.status import ACTIVE_STATUSES, GameStatus
from app.services.notices import Kind
from app.services.views import GameView, awaits_answer, build_view


@dataclass(frozen=True, slots=True)
class Mention:
    telegram_id: int
    name: str
    username: str | None


@dataclass(frozen=True, slots=True, kw_only=True)
class Delivery:
    """Одно сообщение: в чат, в личку или в чат с упоминанием тех, кому нельзя написать лично."""

    ids: tuple[int, ...]
    kind: Kind
    telegram_chat_id: int
    thread_id: int | None
    reply_to: int | None
    view: GameView
    payload: dict[str, Any]
    mentions: tuple[Mention, ...] = ()

    @property
    def is_private(self) -> bool:
        return self.telegram_chat_id > 0


class OutboxService:
    def __init__(self, sessions: Sessions, clock: Clock) -> None:
        self._sessions = sessions
        self._clock = clock

    async def claim(self) -> list[Delivery]:
        """Забирает готовые уведомления. Пустой список: отправлять нечего.

        Упоминания в чатах выдаются, когда личных сообщений не осталось: к этому времени
        известно, кому написать не удалось, и всех можно назвать одним сообщением.
        """
        now = self._clock.now()
        while True:
            async with self._sessions.begin() as session:
                rows = await _due_direct(session, now) or await _due_mentions(session, now)
                if not rows:
                    return []
                deliveries = await self._prepare(session, rows, now)
            if deliveries:
                return deliveries

    async def sent(self, ids: Sequence[int]) -> None:
        await self._finish(ids, NoticeStatus.SENT)

    async def failed(self, ids: Sequence[int]) -> None:
        """Отправить нельзя, и повтор не поможет."""
        await self._finish(ids, NoticeStatus.FAILED)

    async def retry(self, ids: Sequence[int]) -> None:
        """Временный сбой: попробовать позже, с каждым разом делая паузу длиннее."""
        async with self._sessions.begin() as session:
            for row in await _by_ids(session, ids):
                if row.attempts >= config.NOTICE_MAX_ATTEMPTS:
                    row.status = NoticeStatus.FAILED
                else:
                    row.status = NoticeStatus.PENDING
                    row.locked_until = self._clock.now() + config.NOTICE_RETRY_DELAY * row.attempts

    async def blocked(self, delivery: Delivery) -> None:
        """Telegram ответил 403: человек заблокировал бота или бота убрали из чата."""
        async with self._sessions.begin() as session:
            if not delivery.is_private:
                await session.execute(
                    update(Chat)
                    .where(Chat.telegram_chat_id == delivery.telegram_chat_id)
                    .values(is_active=False)
                )
                await _set_status(session, delivery.ids, NoticeStatus.FAILED)
                return
            await session.execute(
                update(User)
                .where(User.telegram_id == delivery.telegram_chat_id)
                .values(can_dm=False)
            )
            # Уведомление уйдёт упоминанием в чате
            await _set_status(session, delivery.ids, NoticeStatus.PENDING)

    async def _finish(self, ids: Sequence[int], status: NoticeStatus) -> None:
        async with self._sessions.begin() as session:
            await _set_status(session, ids, status)

    async def _prepare(
        self, session: AsyncSession, rows: Sequence[Notification], now: datetime
    ) -> list[Delivery]:
        views: dict[int, GameView] = {}
        groups: dict[tuple[object, ...], list[tuple[Notification, _Target]]] = defaultdict(list)
        for row in rows:
            game = await session.get_one(Game, row.game_id)
            if row.attempts >= config.NOTICE_MAX_ATTEMPTS:
                row.status = NoticeStatus.FAILED
                continue
            if not await _is_relevant(session, game, row, now):
                row.status = NoticeStatus.CANCELLED
                continue
            target = await _target(session, game, row)
            if target is None:
                row.status = NoticeStatus.FAILED
                continue
            row.status = NoticeStatus.SENDING
            row.locked_until = now + config.NOTICE_LOCK
            row.attempts += 1
            if game.id not in views:
                views[game.id] = await build_view(session, game)
            alone = None if target.mention is not None else row.id
            groups[game.id, row.kind, row.game_version, target.recipient, alone].append(
                (row, target)
            )
        return [
            Delivery(
                ids=tuple(row.id for row, _ in members),
                kind=Kind(members[0][0].kind),
                telegram_chat_id=members[0][1].telegram_chat_id,
                thread_id=members[0][1].thread_id,
                reply_to=members[0][1].reply_to,
                view=views[members[0][0].game_id],
                payload=await _payload(session, members[0][0]),
                mentions=tuple(target.mention for _, target in members if target.mention),
            )
            for group in groups.values()
            for members in batched(group, config.MENTIONS_PER_MESSAGE)
        ]


@dataclass(frozen=True, slots=True)
class _Target:
    recipient: int  # группа или человек, чтобы собрать упоминания одного чата вместе
    telegram_chat_id: int
    thread_id: int | None = None
    reply_to: int | None = None
    mention: Mention | None = None


def _is_due(now: datetime) -> ColumnElement[bool]:
    unlocked = or_(Notification.locked_until.is_(None), Notification.locked_until <= now)
    return and_(
        Notification.send_at <= now,
        Notification.status.in_([NoticeStatus.PENDING, NoticeStatus.SENDING]),
        unlocked,
        ~Game.is_demo,
    )


_REACHABLE = or_(
    Notification.chat_id.is_not(None), and_(User.can_dm, User.telegram_id.is_not(None))
)


async def _due(
    session: AsyncSession, now: datetime, *conditions: ColumnElement[bool], limit: int | None
) -> Sequence[Notification]:
    rows = await session.scalars(
        select(Notification)
        .join(Game, Game.id == Notification.game_id)
        .outerjoin(User, User.id == Notification.user_id)
        .where(_is_due(now), *conditions)
        .order_by(Notification.send_at, Notification.id)
        .limit(limit)
        .with_for_update(of=Notification, skip_locked=True)
    )
    return rows.all()


async def _due_direct(session: AsyncSession, now: datetime) -> Sequence[Notification]:
    return await _due(session, now, _REACHABLE, limit=config.NOTICE_BATCH)


async def _due_mentions(session: AsyncSession, now: datetime) -> Sequence[Notification]:
    """Все, кого надо упомянуть по одному и тому же поводу, без деления на порции."""
    unreachable = _REACHABLE.is_not(true())
    first = await _due(session, now, unreachable, limit=1)
    if not first:
        return []
    return await _due(
        session,
        now,
        unreachable,
        Notification.game_id == first[0].game_id,
        Notification.kind == first[0].kind,
        Notification.game_version == first[0].game_version,
        limit=None,
    )


async def _target(session: AsyncSession, game: Game, row: Notification) -> _Target | None:
    if row.chat_id is not None:
        return await _chat_target(session, game, row.chat_id)
    user = await session.get_one(User, row.user_id)
    if user.telegram_id is None:
        return None
    if user.can_dm:
        return _Target(user.id, user.telegram_id)
    signup = await _signup(session, game, user.id)
    chat_id = None if signup is None else signup.source_chat_id
    if chat_id is None and user.id == game.author_id:
        chat_id = game.origin_chat_id
    if chat_id is None:
        return None
    mention = Mention(user.telegram_id, user.first_name, user.username)
    return await _chat_target(session, game, chat_id, mention)


async def _chat_target(
    session: AsyncSession, game: Game, chat_id: int, mention: Mention | None = None
) -> _Target | None:
    chat = await session.get_one(Chat, chat_id)
    if not chat.is_active:
        return None
    post = await session.scalar(
        select(GamePost).where(GamePost.game_id == game.id, GamePost.chat_id == chat_id)
    )
    return _Target(
        chat.id,
        chat.telegram_chat_id,
        None if post is None else post.message_thread_id,
        None if post is None else post.message_id,
        mention,
    )


async def _signup(session: AsyncSession, game: Game, user_id: int) -> Signup | None:
    return await session.scalar(
        select(Signup).where(Signup.game_id == game.id, Signup.user_id == user_id)
    )


async def _is_relevant(session: AsyncSession, game: Game, row: Notification, now: datetime) -> bool:
    """Имеет ли уведомление смысл сейчас: пока оно ждало, всё могло измениться."""
    kind = Kind(row.kind)
    if kind is Kind.CANCELLED:
        return True
    if kind is Kind.ATTENDANCE:
        return game.status is GameStatus.FINISHED and game.attendance_closed_at is None
    if game.status not in ACTIVE_STATUSES:
        return False
    signup = None if row.user_id is None else await _signup(session, game, row.user_id)
    match kind:
        case Kind.GATHERED:
            return game.status is GameStatus.CONFIRMED
        case Kind.FIELD_FOUND | Kind.FIELD_LOST:
            return row.game_version == game.version
        case Kind.CONFIRM_SQUAD:
            return signup is not None and awaits_answer(game, signup)
        case Kind.BOOKING_OBJECTION:
            is_going = signup is not None and signup.status is SignupStatus.GOING
            return is_going and row.game_version == game.version
        case Kind.DEADLINE:
            return game.deadline_asked_at is not None and not game.has_field
        case Kind.PROMOTED:
            return signup is not None and signup.status is SignupStatus.GOING
        case Kind.CONFIRM_CHANGE | Kind.CONFIRM_LAST_CALL:
            return (
                signup is not None
                and awaits_answer(game, signup)
                and game.confirm_deadline is not None
                and now < game.confirm_deadline
            )
        case Kind.REMINDER_DAY | Kind.REMINDER_SOON:
            user = await session.get_one(User, row.user_id)
            is_going = signup is not None and signup.status is SignupStatus.GOING
            return is_going and user.reminders_enabled and _is_ahead(game, kind, now)
        case Kind.SHORTAGE_INVITE | Kind.SHORTAGE_NOTICE:
            is_short = game.status in (GameStatus.RECRUITING, GameStatus.GATHERING)
            return is_short and game.min_players is not None and _is_ahead(game, kind, now)
        case Kind.INVITE_REQUEST:
            post = await session.get(GamePost, row.payload["post_id"])
            return post is not None and post.invite_status is InviteStatus.PENDING
        case _:
            return True


def _is_ahead(game: Game, kind: Kind, now: datetime) -> bool:
    """Не опоздало ли сообщение: игра впереди и время следующего такого же ещё не пришло."""
    start = game.starts_at or game.window_start
    assert start is not None
    next_lead = {
        Kind.REMINDER_DAY: config.REMINDER_SOON,
        Kind.SHORTAGE_INVITE: config.SHORTAGE_NOTICE,
    }.get(kind, timedelta(0))
    return now < start - next_lead


async def _payload(session: AsyncSession, row: Notification) -> dict[str, Any]:
    """Дополняет данные уведомления именами: в самой очереди они не хранятся."""
    if row.kind != Kind.INVITE_REQUEST:
        return row.payload
    post = await session.get_one(GamePost, row.payload["post_id"])
    inviter = await session.get_one(User, post.invited_by)
    chat = await session.get_one(Chat, post.chat_id)
    return {**row.payload, "inviter": inviter.first_name, "chat": chat.title}


async def _by_ids(session: AsyncSession, ids: Sequence[int]) -> Sequence[Notification]:
    rows = await session.scalars(
        select(Notification).where(Notification.id.in_(ids)).with_for_update()
    )
    return rows.all()


async def _set_status(session: AsyncSession, ids: Sequence[int], status: NoticeStatus) -> None:
    """Меняет статус только у тех строк, которые заняты этой отправкой."""
    await session.execute(
        update(Notification)
        .where(Notification.id.in_(ids), Notification.status == NoticeStatus.SENDING)
        .values(status=status, locked_until=None)
    )
