"""/delete_me: человек уходит, прошедшие игры остаются без его имени."""

from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Chat,
    Dialog,
    Game,
    GamePost,
    NoticeStatus,
    Notification,
    Signup,
    SignupStatus,
    User,
)
from app.db.session import Sessions
from app.domain.clock import Clock
from app.domain.status import ACTIVE_STATUSES, Actor, GameStatus
from app.services.attendance import close_without_absences
from app.services.games import cancel_game
from app.services.lifecycle import (
    free_seat,
    load_roster,
    lock_game,
    log_event,
    settle,
    touch_cards,
)
from app.services.people import Person

FORGOTTEN_NAME = "Удалённый игрок"


class PrivacyService:
    def __init__(self, sessions: Sessions, clock: Clock) -> None:
        self._sessions = sessions
        self._clock = clock

    async def forget(self, person: Person) -> None:
        """Одна транзакция: либо человек удалён отовсюду, либо ничего не изменилось."""
        now = self._clock.now()
        async with self._sessions.begin() as session:
            user = await session.get_one(User, person.id)
            user.first_name = FORGOTTEN_NAME
            user.username = None
            user.telegram_id = None
            user.can_dm = False
            await session.flush()
            for game_id in await _games_of(session, person.id):
                await _leave_game(session, await lock_game(session, game_id), person.id, now)
            await _erase_private_data(session, person)


async def _games_of(session: AsyncSession, user_id: int) -> list[int]:
    """Все игры человека по возрастанию номера: блокировки берутся в одном порядке."""
    signed = select(Signup.game_id).where(Signup.user_id == user_id)
    games = await session.scalars(
        select(Game.id).where((Game.author_id == user_id) | Game.id.in_(signed)).order_by(Game.id)
    )
    return list(games)


async def _leave_game(session: AsyncSession, game: Game, user_id: int, now: datetime) -> None:
    if game.status not in ACTIVE_STATUSES:
        if (
            game.author_id == user_id
            and game.status is GameStatus.FINISHED
            and game.attendance_closed_at is None
        ):
            await close_without_absences(session, game, now)
        # Имя пропадёт и с карточек прошедших игр
        await touch_cards(session, game)
        return
    roster = await load_roster(session, game)
    signup = roster.of(user_id)
    if signup is not None and signup.status is not SignupStatus.DECLINED:
        free_seat(signup, now, blameless=True)
        log_event(session, game, "declined", now, user_id)
        await session.flush()
    if game.author_id == user_id:
        await cancel_game(session, game, Actor.AUTHOR, now, user_id)
    else:
        await settle(session, game, roster, now)


async def _erase_private_data(session: AsyncSession, person: Person) -> None:
    """Личка с ботом: карточки в ней, незаконченный диалог и неотправленные сообщения."""
    private_chat = select(Chat.id).where(Chat.telegram_chat_id == person.telegram_id)
    await session.execute(delete(GamePost).where(GamePost.chat_id.in_(private_chat)))
    await session.execute(delete(Chat).where(Chat.telegram_chat_id == person.telegram_id))
    await session.execute(delete(Dialog).where(Dialog.user_id == person.telegram_id))
    await session.execute(
        update(Notification)
        .where(Notification.user_id == person.id, Notification.status == NoticeStatus.PENDING)
        .values(status=NoticeStatus.CANCELLED)
    )
