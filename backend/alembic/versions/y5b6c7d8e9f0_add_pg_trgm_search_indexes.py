"""add pg_trgm extension and GIN trigram search indexes on movies and series

Revision ID: y5b6c7d8e9f0
Revises: x4a5b6c7d8e9
Create Date: 2026-12-31 14:00:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "y5b6c7d8e9f0"
down_revision: Union[str, None] = "x4a5b6c7d8e9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_SEARCH_COLS = ("title", "original_title", "title_ru", "title_en", "search_aliases")
_TABLES = ("movies", "series")


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    for table in _TABLES:
        for col in _SEARCH_COLS:
            op.execute(
                f"CREATE INDEX IF NOT EXISTS ix_{table}_{col}_trgm "
                f"ON {table} USING gin ({col} gin_trgm_ops)"
            )


def downgrade() -> None:
    for table in _TABLES:
        for col in _SEARCH_COLS:
            op.execute(f"DROP INDEX IF EXISTS ix_{table}_{col}_trgm")
