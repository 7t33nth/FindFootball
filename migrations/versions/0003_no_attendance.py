"""Без явки и статистики

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Бот больше не знает такого уведомления и не сможет его отправить
    op.execute("DELETE FROM notifications WHERE kind = 'attendance'")
    op.drop_column("signups", "attended")
    op.drop_column("games", "attendance_closed_at")
    op.drop_column("users", "hidden_in_globalstats")


def downgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "hidden_in_globalstats", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )
    op.add_column(
        "games", sa.Column("attendance_closed_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("signups", sa.Column("attended", sa.Boolean(), nullable=True))
