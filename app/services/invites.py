"""Одна игра в нескольких чатах: кто позвал и что решил автор."""

from dataclasses import dataclass
from enum import StrEnum

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import config
from app.db.models import Chat, Game, GamePost, InviteStatus
from app.db.session import Sessions
from app.domain.clock import Clock
from app.services.errors import Reason, Refusal
from app.services.lifecycle import ensure_active, ensure_author, lock_game, log_event
from app.services.notices import Kind, notify


class InviteOutcome(StrEnum):
    PUBLISHED = "published"
    ASKED_AUTHOR = "asked_author"


@dataclass(frozen=True, slots=True)
class InviteResult:
    outcome: InviteOutcome
    chat_title: str


class InviteService:
    def __init__(self, sessions: Sessions, clock: Clock) -> None:
        self._sessions = sessions
        self._clock = clock

    async def invite(self, game_id: int, user_id: int, chat_id: int) -> InviteResult:
        """Зовёт чат на игру. Чат, который позвал не автор, сначала одобряет автор."""
        now = self._clock.now()
        async with self._sessions.begin() as session:
            game = await lock_game(session, game_id)
            ensure_active(game)
            chat = await session.get_one(Chat, chat_id)
            existing = await session.scalar(
                select(GamePost).where(GamePost.game_id == game.id, GamePost.chat_id == chat.id)
            )
            if existing is not None:
                raise Refusal(
                    {
                        InviteStatus.APPROVED: Reason.INVITE_EXISTS,
                        InviteStatus.PENDING: Reason.INVITE_PENDING,
                        InviteStatus.REJECTED: Reason.INVITE_REJECTED,
                    }[existing.invite_status]
                )
            if await _chats_count(session, game) >= config.MAX_CHATS_PER_GAME:
                raise Refusal(Reason.TOO_MANY_CHATS)
            by_author = game.author_id == user_id
            post = GamePost(
                game_id=game.id,
                chat_id=chat.id,
                invited_by=user_id,
                invite_status=InviteStatus.APPROVED if by_author else InviteStatus.PENDING,
                needs_update=by_author,
            )
            session.add(post)
            await session.flush()
            log_event(session, game, "invited", now, user_id, approved=by_author)
            if by_author:
                return InviteResult(InviteOutcome.PUBLISHED, chat.title)
            await notify(
                session,
                game,
                Kind.INVITE_REQUEST,
                now,
                user_id=game.author_id,
                payload={"post_id": post.id},
                event=post.id,
            )
            return InviteResult(InviteOutcome.ASKED_AUTHOR, chat.title)

    async def answer(self, post_id: int, user_id: int, *, approve: bool) -> str:
        """Решение автора. Возвращает название чата."""
        async with self._sessions.begin() as session:
            post = await session.get(GamePost, post_id)
            if post is None:
                raise Refusal(Reason.GAME_NOT_FOUND)
            game = await lock_game(session, post.game_id)
            ensure_author(game, user_id)
            ensure_active(game)
            await session.refresh(post)
            if post.invite_status is not InviteStatus.PENDING:
                raise Refusal(Reason.INVITE_ANSWERED)
            post.invite_status = InviteStatus.APPROVED if approve else InviteStatus.REJECTED
            post.needs_update = approve
            log_event(
                session, game, "invite_answered", self._clock.now(), user_id, approved=approve
            )
            return (await session.get_one(Chat, post.chat_id)).title


async def _chats_count(session: AsyncSession, game: Game) -> int:
    """Чаты с карточкой и те, что ждут ответа. Личка и отказы в предел не входят."""
    count = await session.scalar(
        select(func.count())
        .select_from(GamePost)
        .join(Chat, Chat.id == GamePost.chat_id)
        .where(
            GamePost.game_id == game.id,
            GamePost.invite_status != InviteStatus.REJECTED,
            Chat.telegram_chat_id < 0,
        )
    )
    return count or 0
