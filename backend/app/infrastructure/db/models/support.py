"""ORM model for creator support / donation goal settings (`support_settings`)."""
from datetime import datetime
from sqlalchemy import Boolean, DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db.session import Base


class SupportSettingsModel(Base):
    """Singleton configuration for New Year / VPS creator support & monetization goal."""

    __tablename__ = "support_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    title: Mapped[str] = mapped_column(
        String(255),
        default="Yangi yil sovg'asi",
        server_default="Yangi yil sovg'asi",
        nullable=False,
    )
    description: Mapped[str] = mapped_column(
        Text,
        default="Sayt yanada tez ishlashi va kinolarni to'g'ridan-to'g'ri HD sifatda ko'rish imkoniyati uchun qo'llab-quvvatlang.",
        nullable=False,
    )
    goal_amount: Mapped[int] = mapped_column(Integer, default=1500000, server_default="1500000", nullable=False)
    current_amount: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    currency: Mapped[str] = mapped_column(String(24), default="so'm", server_default="so'm", nullable=False)
    donors_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    card_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    card_holder: Mapped[str | None] = mapped_column(String(128), nullable=True)
    bank_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    telegram_stars_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    payme_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    click_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    taps_donate_url: Mapped[str | None] = mapped_column(
        String(512),
        default="https://taps.so/mediaplusofficialbot",
        server_default="https://taps.so/mediaplusofficialbot",
        nullable=True,
    )
    taps_widget_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
