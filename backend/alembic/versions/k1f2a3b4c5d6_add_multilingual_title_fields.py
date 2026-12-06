"""add multilingual title fields to movies and series

Revision ID: k1f2a3b4c5d6
Revises: j0e1f2a3b4c5
Create Date: 2026-12-06 21:20:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "k1f2a3b4c5d6"
down_revision: Union[str, None] = "j0e1f2a3b4c5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE movies ADD COLUMN IF NOT EXISTS title_ru VARCHAR(255)")
    op.execute("ALTER TABLE movies ADD COLUMN IF NOT EXISTS title_en VARCHAR(255)")
    op.execute("ALTER TABLE movies ADD COLUMN IF NOT EXISTS search_aliases TEXT")
    op.execute("ALTER TABLE series ADD COLUMN IF NOT EXISTS original_title VARCHAR(255)")
    op.execute("ALTER TABLE series ADD COLUMN IF NOT EXISTS title_ru VARCHAR(255)")
    op.execute("ALTER TABLE series ADD COLUMN IF NOT EXISTS title_en VARCHAR(255)")
    op.execute("ALTER TABLE series ADD COLUMN IF NOT EXISTS search_aliases TEXT")


def downgrade() -> None:
    # Non-destructive downgrade to preserve multilingual search data
    pass
