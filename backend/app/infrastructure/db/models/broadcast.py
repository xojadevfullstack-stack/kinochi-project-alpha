from datetime import datetime
from sqlalchemy import BigInteger, Boolean, DateTime, Enum as SQLEnum, Integer, JSON, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db.session import Base
from app.domain.broadcasts.entities import BroadcastStatus

class BroadcastModel(Base):
    __tablename__ = "broadcasts"

    id: Mapped[int] = mapped_column(primary_key=True)
    message_text: Mapped[str] = mapped_column(String)
    status: Mapped[BroadcastStatus] = mapped_column(
        SQLEnum(BroadcastStatus, name="broadcast_status"),
        default=BroadcastStatus.DRAFT
    )
    media_type: Mapped[str] = mapped_column(String(20), default="text", server_default="text", nullable=False)
    media_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    button_text: Mapped[str | None] = mapped_column(String(255), nullable=True)
    button_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    buttons: Mapped[list[dict] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=True,
    )
    target_channel_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    channel_message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    channel_post_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    channel_post_error: Mapped[str | None] = mapped_column(String(512), nullable=True)
    send_to_users: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)

    total_recipients: Mapped[int] = mapped_column(Integer, default=0)
    sent_count: Mapped[int] = mapped_column(Integer, default=0)
    failed_count: Mapped[int] = mapped_column(Integer, default=0)
    
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class BroadcastMediaModel(Base):
    __tablename__ = "broadcast_media"

    id: Mapped[int] = mapped_column(primary_key=True)
    file_id: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    source: Mapped[str] = mapped_column(String(20), default="topic", server_default="topic", nullable=False)
    label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    prompt: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    topic_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
