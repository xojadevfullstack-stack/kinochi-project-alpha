"""create featured_slots table for Hero Banner and Top 10 manual curation

Revision ID: v2e3f4a5b6c7
Revises: u1d2e3f4a5b6
Create Date: 2026-12-28 13:35:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "v2e3f4a5b6c7"
down_revision: Union[str, None] = "u1d2e3f4a5b6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS featured_slots (
            id SERIAL PRIMARY KEY,
            section VARCHAR(20) NOT NULL,
            category VARCHAR(20) NOT NULL DEFAULT 'all',
            position INTEGER NOT NULL,
            media_type VARCHAR(10) NOT NULL,
            media_id INTEGER NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_featured_slot_pos UNIQUE (section, category, position),
            CONSTRAINT uq_featured_slot_media UNIQUE (section, category, media_type, media_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_featured_slots_sec_cat ON featured_slots (section, category)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS featured_slots")
