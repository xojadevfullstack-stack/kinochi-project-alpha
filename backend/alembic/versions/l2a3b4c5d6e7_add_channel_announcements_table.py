"""add channel_announcements table

Revision ID: l2a3b4c5d6e7
Revises: k1f2a3b4c5d6
Create Date: 2026-12-06 22:40:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "l2a3b4c5d6e7"
down_revision: Union[str, None] = "k1f2a3b4c5d6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS channel_announcements (
            id SERIAL PRIMARY KEY,
            media_type VARCHAR(20) NOT NULL,
            media_id INTEGER NOT NULL,
            season_number INTEGER,
            episode_numbers JSONB NOT NULL DEFAULT '[]'::jsonb,
            last_episode_code VARCHAR(32),
            status VARCHAR(32) NOT NULL DEFAULT 'pending',
            scheduled_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
            sent_at TIMESTAMP WITH TIME ZONE,
            telegram_message_id INTEGER,
            error_message TEXT,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_channel_announcements_media_id ON channel_announcements (media_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_channel_announcements_status ON channel_announcements (status)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_channel_ann_status_sched ON channel_announcements (status, scheduled_at)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_channel_ann_media_season ON channel_announcements (media_type, media_id, season_number)")


def downgrade() -> None:
    # Non-destructive downgrade to keep announcement history intact
    pass
