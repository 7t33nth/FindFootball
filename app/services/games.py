"""Игры: создание, изменение, отмена, завершение, карточка в личке."""

from dataclasses import dataclass, fields, replace
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Chat, Game, GamePost, InviteStatus, Signup, SignupStatus
from app.db.session import Sessions
from app.domain import schedule
from app.domain.clock import Clock
from app.domain.status import (
    ACTIVE_STATUSES,
    Actor,
    GameStatus,
    initial_status,
)
from app.domain.terms import Terms
from app.services.errors import Reason, Refusal
from app.services.lifecycle import (
    Roster,
    ensure_access,
    ensure_active,
    ensure_author,
    load_roster,
    lock_game,
    log_event,
    move,
    release_booking,
    settle,
    touch_cards,
)
from app.services.notices import Kind, notify_chats, notify_people, withdraw
from app.services.people import Person, new_code
from app.services.planning import plan_all
from app.services.views import GameView, build_view, dump_terms

# Об этих изменениях бот пишет сообщением, остальные видны на карточке
ANNOUNCED_TERMS = frozenset(
    {
        "starts_at",
        "ends_at",
        "window_start",
        "window_end",
        "place",
        "district",
        "field_price",
        "approx_price",
    }
)


@dataclass(frozen=True, slots=True)
class CreatedGame:
    id: int
    code: str
    chat_title: str


@dataclass(frozen=True, slots=True)
class UpcomingGame:
    id: int
    when: datetime
    place: str | None


def terms_of(game: Game) -> Terms:
    return Terms(**{field.name: getattr(game, field.name) for field in fields(Terms)})


class GameService:
    def __init__(self, sessions: Sessions, clock: Clock) -> None:
        self._sessions = sessions
        self._clock = clock

    async def create(
        self, author_id: int, chat_code: str, thread_id: int | None, terms: Terms
    ) -> CreatedGame:
        now = self._clock.now()
        problem = terms.problem(now)
        if problem is not None:
            raise Refusal(Reason(problem))
        async with self._sessions.begin() as session:
            chat = await session.scalar(select(Chat).where(Chat.code == chat_code, Chat.is_active))
            if chat is None:
                raise Refusal(Reason.CHAT_NOT_FOUND)
            game = Game(
                public_code=new_code(),
                origin_chat_id=chat.id,
                author_id=author_id,
                status=initial_status(terms.has_field),
                version=1,
                created_at=now,
                **{field.name: getattr(terms, field.name) for field in fields(terms)},
            )
            if terms.window_start is not None:
                game.deadline_at = schedule.gathering_deadline(terms.window_start, now)
            session.add(game)
            await session.flush()
            session.add(
                GamePost(
                    game_id=game.id,
                    chat_id=chat.id,
                    message_thread_id=thread_id,
                    invited_by=author_id,
                    invite_status=InviteStatus.APPROVED,
                    needs_update=True,
                )
            )
            await plan_all(session, game, [], now)
            log_event(session, game, "created", now, author_id)
            return CreatedGame(game.id, game.public_code, chat.title)

    async def visible(self, game_id: int, user_id: int, telegram_chat_id: int) -> GameView:
        """Игра, под карточкой которой человек нажал кнопку."""
        async with self._sessions() as session:
            game = await _by_id(session, game_id)
            await ensure_access(session, game, user_id, telegram_chat_id)
            ensure_active(game)
            return await build_view(session, game)

    async def find(self, code: str) -> GameView:
        """Игра по коду из ссылки. Закончившаяся и отменённая игра уже недоступна."""
        async with self._sessions() as session:
            game = await _by_code(session, code)
            ensure_active(game)
            return await build_view(session, game)

    async def open_in_private(self, code: str, person: Person) -> None:
        """Ставит в очередь новую карточку в личке. Она обновляется вместе с остальными."""
        async with self._sessions.begin() as session:
            game = await _by_code(session, code)
            ensure_active(game)
            chat = await session.scalar(
                select(Chat).where(Chat.telegram_chat_id == person.telegram_id)
            )
            if chat is None:
                chat = Chat(telegram_chat_id=person.telegram_id, title="", code=new_code())
                session.add(chat)
                await session.flush()
            chat.is_active = True
            statement = insert(GamePost).values(
                game_id=game.id,
                chat_id=chat.id,
                invited_by=person.id,
                invite_status=InviteStatus.APPROVED,
                needs_update=True,
            )
            await session.execute(
                statement.on_conflict_do_update(
                    index_elements=[GamePost.game_id, GamePost.chat_id],
                    set_={
                        "message_id": None,
                        "needs_update": True,
                        "revision": GamePost.revision + 1,
                    },
                )
            )

    async def open_by_id(self, game_id: int, person: Person) -> None:
        """Карточка из списка «мои игры»."""
        view = await self.visible(game_id, person.id, person.telegram_id)
        await self.open_in_private(view.code, person)

    async def upcoming(self, user_id: int) -> list[UpcomingGame]:
        """Игры, в которых человек записан или которые он собирает, по времени."""
        async with self._sessions() as session:
            games = await session.scalars(
                select(Game)
                .outerjoin(
                    Signup,
                    (Signup.game_id == Game.id)
                    & (Signup.user_id == user_id)
                    & (Signup.status != SignupStatus.DECLINED),
                )
                .where(
                    Game.status.in_(ACTIVE_STATUSES),
                    ~Game.is_demo,
                    (Game.author_id == user_id) | Signup.id.is_not(None),
                )
            )
            result = [UpcomingGame(game.id, _when(game), game.place) for game in games]
        return sorted(result, key=lambda item: item.when)

    async def managed(self, game_id: int, user_id: int) -> GameView:
        """Игра для панели управления: только для автора и только пока она не закончилась."""
        async with self._sessions() as session:
            game = await _by_id(session, game_id)
            ensure_author(game, user_id)
            ensure_active(game)
            return await build_view(session, game)

    async def terms(self, game_id: int, user_id: int) -> Terms:
        async with self._sessions() as session:
            game = await _by_id(session, game_id)
            ensure_author(game, user_id)
            ensure_active(game)
            return terms_of(game)

    async def change(self, game_id: int, user_id: int, before: Terms, after: Terms) -> GameView:
        """Сохраняет изменения автора: только те поля, которые он поменял."""
        changes = after.changed_from(before)
        if not changes:
            raise Refusal(Reason.NOTHING_CHANGED)
        now = self._clock.now()
        async with self._sessions.begin() as session:
            game = await lock_game(session, game_id)
            ensure_author(game, user_id)
            ensure_active(game)
            roster = await load_roster(session, game)
            old = terms_of(game)
            if old.has_field != before.has_field:
                raise Refusal(Reason.GAME_CHANGED)
            new = replace(old, **changes)
            changes = new.changed_from(old)
            if not changes:
                raise Refusal(Reason.NOTHING_CHANGED)
            _ensure_acceptable(new, old, roster, now)
            await _apply_change(session, game, roster, old, changes, user_id, now)
            await settle(session, game, roster, now)
            return await build_view(session, game)

    async def cancel(self, game_id: int, user_id: int, reason: str | None = None) -> None:
        """`reason` увидят все: она остаётся на карточке и попадает в сообщение об отмене."""
        async with self._sessions.begin() as session:
            game = await lock_game(session, game_id)
            ensure_author(game, user_id)
            ensure_active(game)
            game.cancel_reason = reason
            await cancel_game(session, game, Actor.AUTHOR, self._clock.now(), user_id)

    async def finish(self, game_id: int, user_id: int) -> None:
        """«Закончили»: автор закрывает игру раньше, чем это сделает бот."""
        now = self._clock.now()
        async with self._sessions.begin() as session:
            game = await lock_game(session, game_id)
            ensure_author(game, user_id)
            ensure_active(game)
            if game.starts_at is None or game.starts_at > now:
                raise Refusal(Reason.GAME_NOT_STARTED)
            await finish_game(session, game, Actor.AUTHOR, now, user_id)


async def cancel_game(
    session: AsyncSession, game: Game, actor: Actor, now: datetime, actor_id: int | None = None
) -> None:
    """Отменяет игру, снимает всё запланированное и сообщает об отмене всем."""
    move(session, game, GameStatus.CANCELLED, actor, now, actor_id)
    game.finished_at = now
    if game.booking_expires_at is not None:
        release_booking(game)
    game.confirm_deadline = None
    await withdraw(session, game.id)
    roster = await load_roster(session, game)
    await notify_chats(session, game, Kind.CANCELLED, now)
    people = [signup.user_id for signup in (*roster.going, *roster.waiting)]
    if actor is Actor.BOT and game.author_id not in people:
        people.append(game.author_id)
    others = [user_id for user_id in people if user_id != actor_id]
    await notify_people(session, game, Kind.CANCELLED, now, others)
    await session.flush()
    await touch_cards(session, game)


async def finish_game(
    session: AsyncSession, game: Game, actor: Actor, now: datetime, actor_id: int | None = None
) -> None:
    """Игра прошла: закрывает запись и снимает всё запланированное."""
    move(session, game, GameStatus.FINISHED, actor, now, actor_id)
    game.finished_at = now
    game.confirm_deadline = None
    await withdraw(session, game.id)
    await session.flush()
    await touch_cards(session, game)


def _ensure_acceptable(new: Terms, old: Terms, roster: Roster, now: datetime) -> None:
    problem = new.problem(now, before=old)
    if problem is not None:
        raise Refusal(Reason(problem))
    if new.starts_at and new.ends_at and new.ends_at <= new.starts_at:
        # Начало или окончание тем временем поменяли в другом диалоге
        raise Refusal(Reason.GAME_CHANGED)
    if new.max_players is not None and new.max_players < roster.people:
        raise Refusal(Reason.MAX_BELOW_SQUAD)


async def _apply_change(
    session: AsyncSession,
    game: Game,
    roster: Roster,
    old: Terms,
    changes: dict[str, Any],
    user_id: int,
    now: datetime,
) -> None:
    previous = {name: getattr(old, name) for name in changes}
    for name, value in changes.items():
        setattr(game, name, value)
    game.previous = dump_terms(previous)
    game.version += 1
    log_event(session, game, "changed", now, user_id, fields=sorted(changes))
    if "window_start" in changes and game.window_start is not None and not game.has_field:
        game.deadline_at = schedule.gathering_deadline(game.window_start, now)
        game.deadline_asked_at = None
    await plan_all(session, game, [signup.user_id for signup in roster.going], now)

    announced = ANNOUNCED_TERMS.intersection(changes)
    if not announced:
        return
    payload = {
        "old": dump_terms({name: previous[name] for name in announced}),
        "new": dump_terms({name: changes[name] for name in announced}),
    }
    await notify_chats(session, game, Kind.CHANGED, now, payload=payload)

    if _needs_consent(old, changes):
        assert old.starts_at is not None and game.starts_at is not None
        # Прошлый вопрос о согласии больше не действует: условия снова другие
        await withdraw(session, game.id, kinds=[Kind.CONFIRM_CHANGE, Kind.CONFIRM_LAST_CALL])
        game.confirm_deadline = schedule.confirm_deadline(now, old.starts_at, game.starts_at)
    asks_consent = _needs_consent(old, changes) and game.confirm_deadline is not None
    others = [signup.user_id for signup in roster.going if signup.user_id != user_id]
    if asks_consent:
        await _ask_consent(session, game, roster, others, user_id, now, payload)
    else:
        await notify_people(session, game, Kind.CHANGED, now, others, payload=payload)
    waiting = [signup.user_id for signup in roster.waiting if signup.user_id != user_id]
    await notify_people(session, game, Kind.CHANGED, now, waiting, payload=payload)


def _needs_consent(old: Terms, changes: dict[str, Any]) -> bool:
    """Новое начало, другое место или подорожание поля требуют согласия записавшихся.

    Место и цена, указанные впервые, никого не подводят, поэтому о них бот только сообщает.
    """
    if not old.has_field:
        return False
    new_place = changes.get("place") is not None and old.place is not None
    new_price = changes.get("field_price")
    dearer = new_price is not None and old.field_price is not None and new_price > old.field_price
    return "starts_at" in changes or new_place or dearer


async def _ask_consent(
    session: AsyncSession,
    game: Game,
    roster: Roster,
    others: list[int],
    author_id: int,
    now: datetime,
    payload: dict[str, Any],
) -> None:
    assert game.confirm_deadline is not None
    game.confirm_version = game.version
    author = roster.of(author_id)
    if author is not None:
        author.confirmed_version = game.version
    await notify_people(session, game, Kind.CONFIRM_CHANGE, now, others, payload=payload)
    await notify_people(
        session,
        game,
        Kind.CONFIRM_LAST_CALL,
        now,
        others,
        send_at=schedule.last_call_at(now, game.confirm_deadline),
    )


def _when(game: Game) -> datetime:
    when = game.starts_at or game.window_start
    assert when is not None
    return when


async def _by_id(session: AsyncSession, game_id: int) -> Game:
    game = await session.get(Game, game_id)
    if game is None:
        raise Refusal(Reason.GAME_NOT_FOUND)
    return game


async def _by_code(session: AsyncSession, code: str) -> Game:
    game = await session.scalar(select(Game).where(Game.public_code == code))
    if game is None:
        raise Refusal(Reason.GAME_NOT_FOUND)
    return game
