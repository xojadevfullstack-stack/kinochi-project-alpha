"""add live_activity column to donor_channels

Revision ID: q7f8a9b0c1d2
Revises: p6e7f8a9b0c1
Create Date: 2026-12-23 04:15:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "q7f8a9b0c1d2"
down_revision: Union[str, None] = "p6e7f8a9b0c1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE donor_channels ADD COLUMN IF NOT EXISTS live_activity TEXT")


def downgrade() -> None:
    op.execute("ALTER TABLE donor_channels DROP COLUMN IF EXISTS live_activity")
