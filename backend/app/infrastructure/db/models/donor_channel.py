"""ORM model for Telegram donor channels parsed for forward-only media ingestion."""
from datetime import datetime
from sqlalchemy import BigInteger, Boolean, DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db.session import Base


class DonorChannelModel(Base):
    """Telegram public/private donor channels configured for automated or manual forward-only parsing."""

    __tablename__ = "donor_channels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    channel_ref: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    telegram_chat_id: Mapped[int | None] = mapped_column(BigInteger, index=True, nullable=True)
    media_type_hint: Mapped[str] = mapped_column(String(32), default="auto", server_default="auto", nullable=False)
    min_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    forwards_allowed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    auto_poll: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    newest_message_id: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0", nullable=False)
    oldest_message_id: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0", nullable=False)
    total_forwarded: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    last_status: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    live_activity: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_probed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_scanned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
