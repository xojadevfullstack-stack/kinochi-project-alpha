"""extend broadcasts with multi-button keyboard and channel posting fields

Revision ID: t0c1d2e3f4a5
Revises: s9b0c1d2e3f4
Create Date: 2026-12-28 12:35:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "t0c1d2e3f4a5"
down_revision: Union[str, None] = "s9b0c1d2e3f4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE broadcasts ADD COLUMN IF NOT EXISTS buttons JSONB")
    op.execute("ALTER TABLE broadcasts ADD COLUMN IF NOT EXISTS target_channel_id VARCHAR(128)")
    op.execute("ALTER TABLE broadcasts ADD COLUMN IF NOT EXISTS channel_message_id BIGINT")
    op.execute("ALTER TABLE broadcasts ADD COLUMN IF NOT EXISTS channel_post_status VARCHAR(20)")
    op.execute("ALTER TABLE broadcasts ADD COLUMN IF NOT EXISTS channel_post_error VARCHAR(512)")
    op.execute(
        "ALTER TABLE broadcasts ADD COLUMN IF NOT EXISTS send_to_users BOOLEAN NOT NULL DEFAULT true"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE broadcasts DROP COLUMN IF EXISTS send_to_users")
    op.execute("ALTER TABLE broadcasts DROP COLUMN IF EXISTS channel_post_error")
    op.execute("ALTER TABLE broadcasts DROP COLUMN IF EXISTS channel_post_status")
    op.execute("ALTER TABLE broadcasts DROP COLUMN IF EXISTS channel_message_id")
    op.execute("ALTER TABLE broadcasts DROP COLUMN IF EXISTS target_channel_id")
    op.execute("ALTER TABLE broadcasts DROP COLUMN IF EXISTS buttons")
