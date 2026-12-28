"""Карточки, которые пора отправить или обновить."""

from dataclasses import dataclass

from sqlalchemy import select, update

from app.db.models import Chat, Game, GamePost, InviteStatus, User
from app.db.session import Sessions
from app.services.views import GameView, build_view


@dataclass(frozen=True, slots=True)
class Card:
    """Карточка одного чата и то, что на ней должно быть сейчас."""

    post_id: int
    revision: int
    telegram_chat_id: int
    message_id: int | None
    thread_id: int | None
    view: GameView
    viewer_id: int | None  # в личке известно, кто смотрит


class CardService:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def outdated(self) -> list[int]:
        """Карточки, которые отстали от игры. Демо и чаты без бота не трогаем."""
        async with self._sessions() as session:
            posts = await session.scalars(
                select(GamePost.id)
                .join(Chat, Chat.id == GamePost.chat_id)
                .join(Game, Game.id == GamePost.game_id)
                .where(
                    GamePost.needs_update,
                    GamePost.invite_status == InviteStatus.APPROVED,
                    Chat.is_active,
                    ~Game.is_demo,
                )
                .order_by(GamePost.id)
            )
            return list(posts.all())

    async def load(self, post_id: int) -> Card | None:
        async with self._sessions() as session:
            row = (
                await session.execute(
                    select(GamePost, Chat, Game)
                    .join(Chat, Chat.id == GamePost.chat_id)
                    .join(Game, Game.id == GamePost.game_id)
                    .where(GamePost.id == post_id, GamePost.needs_update, Chat.is_active)
                )
            ).one_or_none()
            if row is None:
                return None
            post, chat, game = row
            viewer_id = None
            if not chat.is_group:
                viewer_id = await session.scalar(
                    select(User.id).where(User.telegram_id == chat.telegram_chat_id)
                )
            return Card(
                post_id=post.id,
                revision=post.revision,
                telegram_chat_id=chat.telegram_chat_id,
                message_id=post.message_id,
                thread_id=post.message_thread_id,
                view=await build_view(session, game),
                viewer_id=viewer_id,
            )

    async def shown(self, card: Card, message_id: int | None) -> None:
        """Запоминает отправленную карточку.

        Если игра успела измениться, номер правки уже другой и карточка остаётся в очереди.
        """
        async with self._sessions.begin() as session:
            if card.message_id is None:
                await session.execute(
                    update(GamePost)
                    .where(GamePost.id == card.post_id, GamePost.message_id.is_(None))
                    .values(message_id=message_id)
                )
            await session.execute(
                update(GamePost)
                .where(GamePost.id == card.post_id, GamePost.revision == card.revision)
                .values(needs_update=False)
            )
