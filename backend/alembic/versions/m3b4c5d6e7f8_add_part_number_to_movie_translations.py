"""add part_number to movie_translations

Revision ID: m3b4c5d6e7f8
Revises: l2a3b4c5d6e7
Create Date: 2026-12-16 05:30:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "m3b4c5d6e7f8"
down_revision: Union[str, None] = "l2a3b4c5d6e7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE movie_translations ADD COLUMN IF NOT EXISTS part_number INTEGER")


def downgrade() -> None:
    op.execute("ALTER TABLE movie_translations DROP COLUMN IF EXISTS part_number")
