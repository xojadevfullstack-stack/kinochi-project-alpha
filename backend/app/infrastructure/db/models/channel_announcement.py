"""ORM model for queued/batched Telegram channel premiere & ongoing announcements."""
from datetime import datetime
from sqlalchemy import DateTime, Index, Integer, JSON, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db.session import Base


class ChannelAnnouncementModel(Base):
    """Deduplicated queue for automatic Telegram channel premiere/ongoing posts."""

    __tablename__ = "channel_announcements"
    __table_args__ = (
        Index("ix_channel_ann_status_sched", "status", "scheduled_at"),
        Index("ix_channel_ann_media_season", "media_type", "media_id", "season_number"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    media_type: Mapped[str] = mapped_column(String(20), nullable=False)  # 'movie' | 'series'
    media_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    season_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    episode_numbers: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    last_episode_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="pending", server_default="pending", nullable=False, index=True)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    telegram_message_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
