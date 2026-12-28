"""ORM model for curated Hero Banner and Top 10 slots."""

from datetime import datetime
from sqlalchemy import DateTime, Index, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db.session import Base


class FeaturedSlotModel(Base):
    __tablename__ = "featured_slots"
    __table_args__ = (
        UniqueConstraint("section", "category", "position", name="uq_featured_slot_pos"),
        UniqueConstraint("section", "category", "media_type", "media_id", name="uq_featured_slot_media"),
        Index("ix_featured_slots_sec_cat", "section", "category"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    section: Mapped[str] = mapped_column(String(20), nullable=False)
    category: Mapped[str] = mapped_column(String(20), nullable=False, server_default="all")
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    media_type: Mapped[str] = mapped_column(String(10), nullable=False)
    media_id: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
