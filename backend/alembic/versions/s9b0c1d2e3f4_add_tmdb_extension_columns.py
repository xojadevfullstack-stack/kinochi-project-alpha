"""add tmdb extension metadata columns to movies and series

Revision ID: s9b0c1d2e3f4
Revises: r8a9b0c1d2e3
Create Date: 2026-12-27 19:28:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "s9b0c1d2e3f4"
down_revision: Union[str, None] = "r8a9b0c1d2e3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for table in ("movies", "series"):
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS logo_url VARCHAR(1024)")
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS backdrop_url VARCHAR(1024)")
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS age_rating VARCHAR(16)")
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS digital_release_date VARCHAR(32)")
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS imdb_id VARCHAR(32)")
        op.execute(f"CREATE INDEX IF NOT EXISTS ix_{table}_imdb_id ON {table} (imdb_id)")


def downgrade() -> None:
    for table in ("movies", "series"):
        op.execute(f"DROP INDEX IF EXISTS ix_{table}_imdb_id")
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS imdb_id")
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS digital_release_date")
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS age_rating")
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS backdrop_url")
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS logo_url")
