"""ORM model for zero-result search demand tracking."""

from datetime import datetime
from sqlalchemy import DateTime, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db.session import Base


class SearchMissLogModel(Base):
    __tablename__ = "search_miss_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    query_norm: Mapped[str] = mapped_column(String(120), nullable=False, unique=True, index=True)
    query_display: Mapped[str] = mapped_column(String(120), nullable=False)
    miss_count: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False, index=True)
    last_searched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
