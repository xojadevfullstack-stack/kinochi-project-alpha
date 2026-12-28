"""create search_miss_logs table for zero-result search demand analytics

Revision ID: w3f4a5b6c7d8
Revises: v2e3f4a5b6c7
Create Date: 2026-12-28 13:55:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "w3f4a5b6c7d8"
down_revision: Union[str, None] = "v2e3f4a5b6c7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS search_miss_logs (
            id SERIAL PRIMARY KEY,
            query_norm VARCHAR(120) NOT NULL UNIQUE,
            query_display VARCHAR(120) NOT NULL,
            miss_count INTEGER NOT NULL DEFAULT 1,
            last_searched_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_search_miss_logs_query_norm ON search_miss_logs (query_norm)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_search_miss_logs_miss_count ON search_miss_logs (miss_count)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS search_miss_logs")
