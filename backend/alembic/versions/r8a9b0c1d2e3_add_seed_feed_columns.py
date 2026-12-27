"""add discovery feed columns to seed_candidates

Revision ID: r8a9b0c1d2e3
Revises: q7f8a9b0c1d2
Create Date: 2026-12-27 11:46:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "r8a9b0c1d2e3"
down_revision: Union[str, None] = "q7f8a9b0c1d2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE seed_candidates ADD COLUMN IF NOT EXISTS source_feed VARCHAR(40)")
    op.execute("ALTER TABLE seed_candidates ADD COLUMN IF NOT EXISTS next_retry_at TIMESTAMPTZ")
    op.execute(
        "ALTER TABLE seed_candidates ADD COLUMN IF NOT EXISTS discovery_meta JSONB NOT NULL DEFAULT '{}'::jsonb"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_seed_candidates_next_retry_at ON seed_candidates (next_retry_at)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_seed_candidates_next_retry_at")
    op.execute("ALTER TABLE seed_candidates DROP COLUMN IF EXISTS discovery_meta")
    op.execute("ALTER TABLE seed_candidates DROP COLUMN IF EXISTS next_retry_at")
    op.execute("ALTER TABLE seed_candidates DROP COLUMN IF EXISTS source_feed")
