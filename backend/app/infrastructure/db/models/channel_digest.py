"""ORM model for batched Telegram channel digest entries."""
from datetime import datetime
from sqlalchemy import DateTime, Index, Integer, JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db.session import Base


class ChannelDigestEntryModel(Base):
    """Tracks newly published movies/series queued for batched channel digest posts."""

    __tablename__ = "channel_digest_entries"
    __table_args__ = (
        Index("ix_channel_digest_status_created", "status", "created_at"),
        Index("ix_channel_digest_media_status", "media_type", "media_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    media_type: Mapped[str] = mapped_column(String(20), nullable=False)
    media_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    season_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    episode_numbers: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    source_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    content_kind: Mapped[str] = mapped_column(String(32), default="movie", server_default="movie", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", server_default="pending", nullable=False, index=True)
    batch_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    telegram_message_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
