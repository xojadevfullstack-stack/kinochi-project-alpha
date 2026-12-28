"""create broadcast_media table for topic 10002 and AI generated broadcast images

Revision ID: u1d2e3f4a5b6
Revises: t0c1d2e3f4a5
Create Date: 2026-12-28 12:46:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "u1d2e3f4a5b6"
down_revision: Union[str, None] = "t0c1d2e3f4a5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS broadcast_media (
            id SERIAL PRIMARY KEY,
            file_id VARCHAR(255) NOT NULL UNIQUE,
            source VARCHAR(20) NOT NULL DEFAULT 'topic',
            label VARCHAR(255),
            prompt VARCHAR(1024),
            message_id BIGINT,
            topic_id BIGINT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_broadcast_media_file_id ON broadcast_media (file_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS broadcast_media")
