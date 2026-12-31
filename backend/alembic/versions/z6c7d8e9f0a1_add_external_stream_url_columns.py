"""add external_stream_url column to movie_translations and episode_translations

Revision ID: z6c7d8e9f0a1
Revises: y5b6c7d8e9f0
Create Date: 2026-12-31 15:05:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "z6c7d8e9f0a1"
down_revision: Union[str, None] = "y5b6c7d8e9f0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for table in ("movie_translations", "episode_translations"):
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS external_stream_url VARCHAR(1024)")


def downgrade() -> None:
    for table in ("movie_translations", "episode_translations"):
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS external_stream_url")
