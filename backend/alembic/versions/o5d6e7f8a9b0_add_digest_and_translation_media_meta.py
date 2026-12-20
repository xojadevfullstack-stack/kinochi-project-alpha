"""add channel_digest_entries and translation file_size_bytes/quality columns

Revision ID: o5d6e7f8a9b0
Revises: n4c5d6e7f8a9
Create Date: 2026-12-20 09:05:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "o5d6e7f8a9b0"
down_revision: Union[str, None] = "n4c5d6e7f8a9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE movie_translations ADD COLUMN IF NOT EXISTS file_size_bytes BIGINT")
    op.execute("ALTER TABLE movie_translations ADD COLUMN IF NOT EXISTS quality VARCHAR(20)")
    op.execute("ALTER TABLE episode_translations ADD COLUMN IF NOT EXISTS file_size_bytes BIGINT")
    op.execute("ALTER TABLE episode_translations ADD COLUMN IF NOT EXISTS quality VARCHAR(20)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS channel_digest_entries (
            id SERIAL PRIMARY KEY,
            media_type VARCHAR(20) NOT NULL,
            media_id INTEGER NOT NULL,
            season_number INTEGER,
            episode_numbers JSONB NOT NULL DEFAULT '[]'::jsonb,
            source_type VARCHAR(50),
            content_kind VARCHAR(32) NOT NULL DEFAULT 'movie',
            status VARCHAR(32) NOT NULL DEFAULT 'pending',
            batch_key VARCHAR(64),
            telegram_message_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
            sent_at TIMESTAMP WITH TIME ZONE,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_channel_digest_status_created "
        "ON channel_digest_entries (status, created_at)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_channel_digest_media_status "
        "ON channel_digest_entries (media_type, media_id, status)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS channel_digest_entries")
    op.execute("ALTER TABLE episode_translations DROP COLUMN IF EXISTS quality")
    op.execute("ALTER TABLE episode_translations DROP COLUMN IF EXISTS file_size_bytes")
    op.execute("ALTER TABLE movie_translations DROP COLUMN IF EXISTS quality")
    op.execute("ALTER TABLE movie_translations DROP COLUMN IF EXISTS file_size_bytes")
