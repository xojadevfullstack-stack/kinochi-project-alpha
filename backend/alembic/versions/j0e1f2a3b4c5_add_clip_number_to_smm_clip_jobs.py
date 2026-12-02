"""add clip_number to smm_clip_jobs

Revision ID: j0e1f2a3b4c5
Revises: i9d0e1f2a3b4
Create Date: 2026-12-02 08:35:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "j0e1f2a3b4c5"
down_revision: Union[str, None] = "i9d0e1f2a3b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE smm_clip_jobs ADD COLUMN IF NOT EXISTS clip_number INTEGER")
    op.execute("CREATE INDEX IF NOT EXISTS ix_smm_clip_jobs_clip_number ON smm_clip_jobs (clip_number)")


def downgrade() -> None:
    # Non-destructive downgrade to keep existing clip numbers safe
    pass
