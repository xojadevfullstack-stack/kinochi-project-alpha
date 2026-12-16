"""add support_settings table

Revision ID: n4c5d6e7f8a9
Revises: m3b4c5d6e7f8
Create Date: 2026-12-16 17:50:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "n4c5d6e7f8a9"
down_revision: Union[str, None] = "m3b4c5d6e7f8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS support_settings (
            id INTEGER PRIMARY KEY DEFAULT 1,
            is_enabled BOOLEAN NOT NULL DEFAULT true,
            title VARCHAR(255) NOT NULL DEFAULT 'MediaPlus VPS & Web Player uchun Yangi yil sovg''asi',
            description TEXT NOT NULL DEFAULT 'Saytimizda reklamasiz, to''g''ridan-to''g''ri HD/4K Web Player ochilishi va serverlar yanada tezlashishi uchun loyihani qo''llab-quvvatlang.',
            goal_amount INTEGER NOT NULL DEFAULT 1500000,
            current_amount INTEGER NOT NULL DEFAULT 0,
            currency VARCHAR(24) NOT NULL DEFAULT 'so''m',
            donors_count INTEGER NOT NULL DEFAULT 0,
            card_number VARCHAR(64),
            card_holder VARCHAR(128),
            bank_name VARCHAR(64),
            telegram_stars_url VARCHAR(512),
            payme_url VARCHAR(512),
            click_url VARCHAR(512),
            taps_donate_url VARCHAR(512) DEFAULT 'https://taps.so/mediaplusofficialbot',
            taps_widget_url VARCHAR(512),
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        "ALTER TABLE support_settings ADD COLUMN IF NOT EXISTS taps_donate_url VARCHAR(512) DEFAULT 'https://taps.so/mediaplusofficialbot'"
    )
    op.execute("ALTER TABLE support_settings ADD COLUMN IF NOT EXISTS taps_widget_url VARCHAR(512)")
    op.execute("INSERT INTO support_settings (id) VALUES (1) ON CONFLICT (id) DO NOTHING")


def downgrade() -> None:
    # Non-destructive downgrade to keep support configuration intact
    pass
