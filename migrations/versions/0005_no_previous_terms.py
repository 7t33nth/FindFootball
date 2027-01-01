"""Прежние условия больше не показываются

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("games", "previous")


def downgrade() -> None:
    op.add_column(
        "games", sa.Column("previous", postgresql.JSONB(astext_type=sa.Text()), nullable=True)
    )
