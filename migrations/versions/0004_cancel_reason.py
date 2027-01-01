"""Причина отмены

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("games", sa.Column("cancel_reason", sa.String(length=200), nullable=True))


def downgrade() -> None:
    op.drop_column("games", "cancel_reason")
