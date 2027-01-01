"""Таблицы. Правила целостности проверяет сама база."""

import enum
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    MetaData,
    String,
    UniqueConstraint,
    false,
    func,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.domain.status import GameStatus


class InviteStatus(enum.StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class SignupStatus(enum.StrEnum):
    GOING = "going"
    WAITING = "waiting"
    DECLINED = "declined"


class NoticeStatus(enum.StrEnum):
    PENDING = "pending"
    SENDING = "sending"
    SENT = "sent"
    CANCELLED = "cancelled"
    FAILED = "failed"


def _enum(kind: type[enum.StrEnum], name: str) -> Enum:
    """Строка с проверкой допустимых значений: её проще менять, чем тип ENUM."""
    return Enum(
        kind,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=16,
        values_callable=lambda members: [member.value for member in members],
    )


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {  # noqa: RUF012
        datetime: DateTime(timezone=True),
        dict[str, Any]: JSONB,
    }


class Chat(Base):
    """Группа с ботом или личка, в которой открыта карточка игры."""

    __tablename__ = "chats"

    id: Mapped[int] = mapped_column(primary_key=True)
    telegram_chat_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    title: Mapped[str] = mapped_column(String(255))
    code: Mapped[str] = mapped_column(String(32), unique=True)  # для ссылки «создать игру здесь»
    is_active: Mapped[bool] = mapped_column(server_default=true(), default=True)
    added_at: Mapped[datetime] = mapped_column(server_default=func.now())

    @property
    def is_group(self) -> bool:
        return self.telegram_chat_id < 0


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Пусто после /delete_me
    telegram_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    first_name: Mapped[str] = mapped_column(String(255))
    username: Mapped[str | None] = mapped_column(String(64))
    can_dm: Mapped[bool] = mapped_column(server_default=false(), default=False)
    reminders_enabled: Mapped[bool] = mapped_column(server_default=true(), default=True)
    hidden_in_globalstats: Mapped[bool] = mapped_column(server_default=false(), default=False)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Game(Base):
    __tablename__ = "games"
    __table_args__ = (
        CheckConstraint("min_players > 0", name="min_players_positive"),
        CheckConstraint("max_players > 0", name="max_players_positive"),
        CheckConstraint("min_players <= max_players", name="min_not_above_max"),
        CheckConstraint("NOT has_field OR starts_at IS NOT NULL", name="field_has_start"),
        CheckConstraint("has_field OR window_start IS NOT NULL", name="search_has_window"),
        CheckConstraint(
            "(window_start IS NULL) = (window_end IS NULL) AND window_start < window_end",
            name="window_order",
        ),
        CheckConstraint("starts_at < ends_at", name="ends_after_start"),
        CheckConstraint("field_price >= 0 AND approx_price >= 0", name="prices_not_negative"),
        Index("ix_games_status", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    public_code: Mapped[str] = mapped_column(String(32), unique=True)
    origin_chat_id: Mapped[int] = mapped_column(ForeignKey("chats.id"))
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[GameStatus] = mapped_column(_enum(GameStatus, "status"))
    version: Mapped[int] = mapped_column(server_default=text("1"), default=1)

    has_field: Mapped[bool]
    starts_at: Mapped[datetime | None]
    ends_at: Mapped[datetime | None]
    # Промежуток есть только у игр, начатых со «Сбора», и остаётся после брони
    window_start: Mapped[datetime | None]
    window_end: Mapped[datetime | None]
    place: Mapped[str | None] = mapped_column(String(255))
    map_point: Mapped[str | None] = mapped_column(String(1000))  # ссылка, координаты или адрес
    district: Mapped[str | None] = mapped_column(String(255))
    approx_price: Mapped[int | None]  # примерно с человека
    field_price: Mapped[int | None]  # за всё поле
    min_players: Mapped[int | None]
    max_players: Mapped[int | None]
    rules: Mapped[str | None] = mapped_column(String(1000))

    # Прежние значения полей из последнего изменения, для «было / стало» на карточке
    previous: Mapped[dict[str, Any] | None]
    # Версия, на которую нужно согласие записавшихся. Без срока молчание ничего не отнимает
    confirm_version: Mapped[int | None]
    confirm_deadline: Mapped[datetime | None]

    booker_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    booking_expires_at: Mapped[datetime | None]
    deadline_at: Mapped[datetime | None]
    deadline_asked_at: Mapped[datetime | None]

    is_demo: Mapped[bool] = mapped_column(server_default=false(), default=False)
    created_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]
    attendance_closed_at: Mapped[datetime | None]


class GamePost(Base):
    """Карточка игры в одном чате."""

    __tablename__ = "game_posts"
    __table_args__ = (
        UniqueConstraint("game_id", "chat_id"),
        Index("ix_game_posts_dirty", "id", postgresql_where=text("needs_update")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"))
    chat_id: Mapped[int] = mapped_column(ForeignKey("chats.id"), index=True)
    message_id: Mapped[int | None] = mapped_column(BigInteger)
    message_thread_id: Mapped[int | None] = mapped_column(BigInteger)
    invited_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    invite_status: Mapped[InviteStatus] = mapped_column(_enum(InviteStatus, "invite_status"))
    needs_update: Mapped[bool] = mapped_column(server_default=false(), default=False)
    # Растёт с каждым изменением: по нему видно, что карточка успела устареть, пока отправлялась
    revision: Mapped[int] = mapped_column(server_default=text("0"), default=0)


class Signup(Base):
    __tablename__ = "signups"
    __table_args__ = (
        UniqueConstraint("game_id", "user_id"),
        CheckConstraint("guests >= 0", name="guests_not_negative"),
        CheckConstraint("status <> 'going' OR joined_at IS NOT NULL", name="going_has_joined_at"),
        CheckConstraint(
            "(status = 'waiting') = (queue_position IS NOT NULL)", name="queue_only_when_waiting"
        ),
        CheckConstraint("status = 'going' OR guests = 0", name="guests_only_when_going"),
        Index(
            "uq_signups_queue",
            "game_id",
            "queue_position",
            unique=True,
            postgresql_where=text("status = 'waiting'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[SignupStatus] = mapped_column(_enum(SignupStatus, "status"))
    guests: Mapped[int] = mapped_column(server_default=text("0"), default=0)
    # Пусто, если человек пришёл по ссылке
    source_chat_id: Mapped[int | None] = mapped_column(ForeignKey("chats.id"), index=True)
    queue_position: Mapped[int | None]
    confirmed_version: Mapped[int] = mapped_column(server_default=text("0"), default=0)
    # Когда занял место в составе. После отказа хранится, чтобы посчитать поздние отказы
    joined_at: Mapped[datetime | None]
    declined_at: Mapped[datetime | None]
    attended: Mapped[bool | None]


class Notification(Base):
    """Очередь исходящих уведомлений и напоминаний."""

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint("(user_id IS NULL) <> (chat_id IS NULL)", name="one_recipient"),
        Index(
            "ix_notifications_due",
            "send_at",
            postgresql_where=text("status IN ('pending', 'sending')"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    chat_id: Mapped[int | None] = mapped_column(ForeignKey("chats.id"))
    kind: Mapped[str] = mapped_column(String(32))
    game_version: Mapped[int]
    dedupe_key: Mapped[str] = mapped_column(String(128), unique=True)
    payload: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'"), default=dict)
    send_at: Mapped[datetime]
    status: Mapped[NoticeStatus] = mapped_column(
        _enum(NoticeStatus, "status"), default=NoticeStatus.PENDING
    )
    attempts: Mapped[int] = mapped_column(server_default=text("0"), default=0)
    # Пока отправляется: до какого времени строка занята. После сбоя: когда пробовать снова
    locked_until: Mapped[datetime | None]


class GameEvent(Base):
    """Журнал для метрик. Имён и текстов здесь нет."""

    __tablename__ = "game_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    payload: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'"), default=dict)
    created_at: Mapped[datetime]


class Dialog(Base):
    """Незаконченный диалог в личке: создание, изменение, бронь."""

    __tablename__ = "dialogs"

    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    state: Mapped[str | None] = mapped_column(String(64))
    data: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'"), default=dict)
    updated_at: Mapped[datetime]
