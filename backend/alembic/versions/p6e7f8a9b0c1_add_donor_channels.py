"""add donor_channels table

Revision ID: p6e7f8a9b0c1
Revises: o5d6e7f8a9b0
Create Date: 2026-12-23 01:25:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "p6e7f8a9b0c1"
down_revision: Union[str, None] = "o5d6e7f8a9b0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS donor_channels (
            id SERIAL PRIMARY KEY,
            title VARCHAR(255),
            channel_ref VARCHAR(255) NOT NULL UNIQUE,
            telegram_chat_id BIGINT,
            media_type_hint VARCHAR(32) NOT NULL DEFAULT 'auto',
            min_year INTEGER,
            forwards_allowed BOOLEAN,
            is_active BOOLEAN NOT NULL DEFAULT true,
            auto_poll BOOLEAN NOT NULL DEFAULT true,
            newest_message_id BIGINT NOT NULL DEFAULT 0,
            oldest_message_id BIGINT NOT NULL DEFAULT 0,
            total_forwarded INTEGER NOT NULL DEFAULT 0,
            last_status VARCHAR(64),
            last_error TEXT,
            last_probed_at TIMESTAMP WITH TIME ZONE,
            last_scanned_at TIMESTAMP WITH TIME ZONE,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_donor_channels_chat_id ON donor_channels (telegram_chat_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS donor_channels")
