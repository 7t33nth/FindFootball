"""Точка на карте

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("games", sa.Column("map_point", sa.String(length=1000), nullable=True))


def downgrade() -> None:
    op.drop_column("games", "map_point")
