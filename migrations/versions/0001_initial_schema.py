"""Исходная схема

Revision ID: 0001
Revises: -
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "chats",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("telegram_chat_id", sa.BigInteger(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "added_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chats")),
        sa.UniqueConstraint("code", name=op.f("uq_chats_code")),
        sa.UniqueConstraint("telegram_chat_id", name=op.f("uq_chats_telegram_chat_id")),
    )
    op.create_table(
        "dialogs",
        sa.Column("chat_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("state", sa.String(length=64), nullable=True),
        sa.Column(
            "data",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("chat_id", "user_id", name=op.f("pk_dialogs")),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("telegram_id", sa.BigInteger(), nullable=True),
        sa.Column("first_name", sa.String(length=255), nullable=False),
        sa.Column("username", sa.String(length=64), nullable=True),
        sa.Column("can_dm", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "reminders_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column(
            "hidden_in_globalstats", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("telegram_id", name=op.f("uq_users_telegram_id")),
    )
    op.create_table(
        "games",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("public_code", sa.String(length=32), nullable=False),
        sa.Column("origin_chat_id", sa.Integer(), nullable=False),
        sa.Column("author_id", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "recruiting",
                "gathering",
                "field_search",
                "confirmed",
                "finished",
                "cancelled",
                name="status",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("has_field", sa.Boolean(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("place", sa.String(length=255), nullable=True),
        sa.Column("district", sa.String(length=255), nullable=True),
        sa.Column("approx_price", sa.Integer(), nullable=True),
        sa.Column("field_price", sa.Integer(), nullable=True),
        sa.Column("min_players", sa.Integer(), nullable=True),
        sa.Column("max_players", sa.Integer(), nullable=True),
        sa.Column("rules", sa.String(length=1000), nullable=True),
        sa.Column("previous", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("confirm_version", sa.Integer(), nullable=True),
        sa.Column("confirm_deadline", sa.DateTime(timezone=True), nullable=True),
        sa.Column("booker_id", sa.Integer(), nullable=True),
        sa.Column("booking_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deadline_asked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attendance_closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(window_start IS NULL) = (window_end IS NULL) AND window_start < window_end",
            name=op.f("ck_games_window_order"),
        ),
        sa.CheckConstraint(
            "NOT has_field OR starts_at IS NOT NULL", name=op.f("ck_games_field_has_start")
        ),
        sa.CheckConstraint(
            "field_price >= 0 AND approx_price >= 0", name=op.f("ck_games_prices_not_negative")
        ),
        sa.CheckConstraint(
            "has_field OR window_start IS NOT NULL", name=op.f("ck_games_search_has_window")
        ),
        sa.CheckConstraint("max_players > 0", name=op.f("ck_games_max_players_positive")),
        sa.CheckConstraint("min_players <= max_players", name=op.f("ck_games_min_not_above_max")),
        sa.CheckConstraint("min_players > 0", name=op.f("ck_games_min_players_positive")),
        sa.CheckConstraint("starts_at < ends_at", name=op.f("ck_games_ends_after_start")),
        sa.ForeignKeyConstraint(["author_id"], ["users.id"], name=op.f("fk_games_author_id")),
        sa.ForeignKeyConstraint(["booker_id"], ["users.id"], name=op.f("fk_games_booker_id")),
        sa.ForeignKeyConstraint(
            ["origin_chat_id"], ["chats.id"], name=op.f("fk_games_origin_chat_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_games")),
        sa.UniqueConstraint("public_code", name=op.f("uq_games_public_code")),
    )
    op.create_index(op.f("ix_games_author_id"), "games", ["author_id"], unique=False)
    op.create_index("ix_games_status", "games", ["status"], unique=False)
    op.create_table(
        "game_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("game_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("actor_id", sa.Integer(), nullable=True),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], name=op.f("fk_game_events_actor_id")),
        sa.ForeignKeyConstraint(
            ["game_id"], ["games.id"], name=op.f("fk_game_events_game_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_game_events")),
    )
    op.create_index(op.f("ix_game_events_game_id"), "game_events", ["game_id"], unique=False)
    op.create_table(
        "game_posts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("game_id", sa.Integer(), nullable=False),
        sa.Column("chat_id", sa.Integer(), nullable=False),
        sa.Column("message_id", sa.BigInteger(), nullable=True),
        sa.Column("message_thread_id", sa.BigInteger(), nullable=True),
        sa.Column("invited_by", sa.Integer(), nullable=True),
        sa.Column(
            "invite_status",
            sa.Enum(
                "pending",
                "approved",
                "rejected",
                name="invite_status",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("needs_update", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("revision", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.ForeignKeyConstraint(["chat_id"], ["chats.id"], name=op.f("fk_game_posts_chat_id")),
        sa.ForeignKeyConstraint(
            ["game_id"], ["games.id"], name=op.f("fk_game_posts_game_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["invited_by"], ["users.id"], name=op.f("fk_game_posts_invited_by")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_game_posts")),
        sa.UniqueConstraint("game_id", "chat_id", name=op.f("uq_game_posts_game_id_chat_id")),
    )
    op.create_index(op.f("ix_game_posts_chat_id"), "game_posts", ["chat_id"], unique=False)
    op.create_index(
        "ix_game_posts_dirty",
        "game_posts",
        ["id"],
        unique=False,
        postgresql_where=sa.text("needs_update"),
    )
    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("game_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("chat_id", sa.Integer(), nullable=True),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("game_version", sa.Integer(), nullable=False),
        sa.Column("dedupe_key", sa.String(length=128), nullable=False),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("send_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "pending",
                "sending",
                "sent",
                "cancelled",
                "failed",
                name="status",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(user_id IS NULL) <> (chat_id IS NULL)", name=op.f("ck_notifications_one_recipient")
        ),
        sa.ForeignKeyConstraint(["chat_id"], ["chats.id"], name=op.f("fk_notifications_chat_id")),
        sa.ForeignKeyConstraint(
            ["game_id"], ["games.id"], name=op.f("fk_notifications_game_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_notifications_user_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notifications")),
        sa.UniqueConstraint("dedupe_key", name=op.f("uq_notifications_dedupe_key")),
    )
    op.create_index(
        "ix_notifications_due",
        "notifications",
        ["send_at"],
        unique=False,
        postgresql_where=sa.text("status IN ('pending', 'sending')"),
    )
    op.create_index(op.f("ix_notifications_game_id"), "notifications", ["game_id"], unique=False)
    op.create_index(op.f("ix_notifications_user_id"), "notifications", ["user_id"], unique=False)
    op.create_table(
        "signups",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("game_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "going",
                "waiting",
                "declined",
                name="status",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("guests", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("source_chat_id", sa.Integer(), nullable=True),
        sa.Column("queue_position", sa.Integer(), nullable=True),
        sa.Column("confirmed_version", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("declined_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attended", sa.Boolean(), nullable=True),
        sa.CheckConstraint(
            "(status = 'waiting') = (queue_position IS NOT NULL)",
            name=op.f("ck_signups_queue_only_when_waiting"),
        ),
        sa.CheckConstraint(
            "status <> 'going' OR joined_at IS NOT NULL",
            name=op.f("ck_signups_going_has_joined_at"),
        ),
        sa.CheckConstraint(
            "status = 'going' OR guests = 0", name=op.f("ck_signups_guests_only_when_going")
        ),
        sa.CheckConstraint("guests >= 0", name=op.f("ck_signups_guests_not_negative")),
        sa.ForeignKeyConstraint(
            ["game_id"], ["games.id"], name=op.f("fk_signups_game_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["source_chat_id"], ["chats.id"], name=op.f("fk_signups_source_chat_id")
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_signups_user_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signups")),
        sa.UniqueConstraint("game_id", "user_id", name=op.f("uq_signups_game_id_user_id")),
    )
    op.create_index(op.f("ix_signups_source_chat_id"), "signups", ["source_chat_id"], unique=False)
    op.create_index(op.f("ix_signups_user_id"), "signups", ["user_id"], unique=False)
    op.create_index(
        "uq_signups_queue",
        "signups",
        ["game_id", "queue_position"],
        unique=True,
        postgresql_where=sa.text("status = 'waiting'"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_signups_queue", table_name="signups", postgresql_where=sa.text("status = 'waiting'")
    )
    op.drop_index(op.f("ix_signups_user_id"), table_name="signups")
    op.drop_index(op.f("ix_signups_source_chat_id"), table_name="signups")
    op.drop_table("signups")
    op.drop_index(op.f("ix_notifications_user_id"), table_name="notifications")
    op.drop_index(op.f("ix_notifications_game_id"), table_name="notifications")
    op.drop_index(
        "ix_notifications_due",
        table_name="notifications",
        postgresql_where=sa.text("status IN ('pending', 'sending')"),
    )
    op.drop_table("notifications")
    op.drop_index(
        "ix_game_posts_dirty", table_name="game_posts", postgresql_where=sa.text("needs_update")
    )
    op.drop_index(op.f("ix_game_posts_chat_id"), table_name="game_posts")
    op.drop_table("game_posts")
    op.drop_index(op.f("ix_game_events_game_id"), table_name="game_events")
    op.drop_table("game_events")
    op.drop_index("ix_games_status", table_name="games")
    op.drop_index(op.f("ix_games_author_id"), table_name="games")
    op.drop_table("games")
    op.drop_table("users")
    op.drop_table("dialogs")
    op.drop_table("chats")
