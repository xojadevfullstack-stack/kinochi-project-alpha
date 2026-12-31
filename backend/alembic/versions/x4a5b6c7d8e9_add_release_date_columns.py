"""add release_date DATE columns and indexes to movies and series

Revision ID: x4a5b6c7d8e9
Revises: w3f4a5b6c7d8
Create Date: 2026-12-31 13:05:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "x4a5b6c7d8e9"
down_revision: Union[str, None] = "w3f4a5b6c7d8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for table in ("movies", "series"):
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS release_date DATE")
        op.execute(f"CREATE INDEX IF NOT EXISTS ix_{table}_release_date ON {table} (release_date)")


def downgrade() -> None:
    for table in ("movies", "series"):
        op.execute(f"DROP INDEX IF EXISTS ix_{table}_release_date")
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS release_date")
