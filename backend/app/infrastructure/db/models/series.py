"""
Series ORM models.
"""
from datetime import date, datetime
from sqlalchemy import String, Integer, Float, Text, ForeignKey, Column, Table, func, BigInteger, UniqueConstraint, Boolean, Date, Index, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.session import Base

# Many-to-many association table between series and categories
series_category_table = Table(
    "series_category",
    Base.metadata,
    Column("series_id", Integer, ForeignKey("series.id", ondelete="CASCADE"), primary_key=True),
    Column("category_id", Integer, ForeignKey("categories.id", ondelete="CASCADE"), primary_key=True),
)

class SeriesModel(Base):
    __tablename__ = "series"
    __table_args__ = (
        Index("uq_series_tmdb_id", "tmdb_id", unique=True, postgresql_where=text("tmdb_id IS NOT NULL")),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    original_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    title_ru: Mapped[str | None] = mapped_column(String(255), nullable=True)
    title_en: Mapped[str | None] = mapped_column(String(255), nullable=True)
    search_aliases: Mapped[str | None] = mapped_column(Text, nullable=True)
    description: Mapped[str | None] = mapped_column(Text)
    poster_url: Mapped[str | None] = mapped_column(String(1024))
    logo_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    backdrop_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    age_rating: Mapped[str | None] = mapped_column(String(16), nullable=True)
    digital_release_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    imdb_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    trailer_url: Mapped[str | None] = mapped_column(String(1024))
    status: Mapped[str] = mapped_column(String(50), server_default="ongoing", nullable=False)
    publish_status: Mapped[str] = mapped_column(String(50), default="pending", server_default="pending", nullable=False, index=True)
    is_18_plus: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    view_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False, index=True)
    search_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False, index=True)
    
    imdb_rating: Mapped[float | None] = mapped_column(Float)
    tmdb_rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    tmdb_id: Mapped[int | None] = mapped_column(Integer, index=True, nullable=True)
    kinochi_rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    kinochi_votes_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    release_year: Mapped[int | None] = mapped_column(Integer, index=True)
    release_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    director: Mapped[str | None] = mapped_column(String(255))
    cast: Mapped[str | None] = mapped_column(Text)
    
    source_id: Mapped[int | None] = mapped_column(ForeignKey("series_sources.id", ondelete="SET NULL"), index=True)
    source: Mapped["SourceModel"] = relationship(back_populates="series", lazy="selectin")
    source_type: Mapped[str | None] = mapped_column(String(50), default="uzmovi", server_default="uzmovi")
    custom_source_name: Mapped[str | None] = mapped_column(String(255))
    custom_source_logo: Mapped[str | None] = mapped_column(String(1024))
    
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )

    seasons: Mapped[list["SeasonModel"]] = relationship(
        back_populates="series",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="SeasonModel.season_number",
    )

    categories: Mapped[list["CategoryModel"]] = relationship(
        secondary=series_category_table, back_populates="series", lazy="selectin"
    )

    pages: Mapped[list["PageModel"]] = relationship(
        secondary="page_series", back_populates="series", lazy="selectin"
    )

    reviews: Mapped[list["ReviewModel"]] = relationship(
        back_populates="series", cascade="all, delete-orphan", passive_deletes=True
    )

    subscriptions: Mapped[list["SeriesSubscriptionModel"]] = relationship(
        back_populates="series", cascade="all, delete-orphan", passive_deletes=True
    )

class SeasonModel(Base):
    __tablename__ = "seasons"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    series_id: Mapped[int] = mapped_column(ForeignKey("series.id", ondelete="CASCADE"), index=True, nullable=False)
    season_number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str | None] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    poster_url: Mapped[str | None] = mapped_column(String(1024))
    episode_count: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(50), server_default="ongoing", nullable=False)
    
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)

    series: Mapped["SeriesModel"] = relationship(back_populates="seasons")
    episodes: Mapped[list["EpisodeModel"]] = relationship(
        back_populates="season",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="EpisodeModel.episode_number",
    )

class EpisodeModel(Base):
    __tablename__ = "episodes"
    __table_args__ = (
        UniqueConstraint("season_id", "episode_number", name="uq_season_episode_number"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    season_id: Mapped[int] = mapped_column(ForeignKey("seasons.id", ondelete="CASCADE"), index=True, nullable=False)
    episode_number: Mapped[int] = mapped_column(Integer, nullable=False)
    
    # Internal unique short code (like movies code)
    code: Mapped[str] = mapped_column(String(20), nullable=False, unique=True, index=True)
    short_code: Mapped[str | None] = mapped_column(String(16), nullable=True, unique=True, index=True)
    # Human-readable format S1-CH1
    display_code: Mapped[str] = mapped_column(String(50), nullable=False)
    
    title: Mapped[str | None] = mapped_column(String(255))
    duration: Mapped[int | None] = mapped_column(Integer) # In minutes
    
    source_message_id: Mapped[int | None] = mapped_column(BigInteger, index=True)
    
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)

    season: Mapped["SeasonModel"] = relationship(back_populates="episodes", lazy="selectin")

    translations: Mapped[list["EpisodeTranslationModel"]] = relationship(
        back_populates="episode", cascade="all, delete-orphan", lazy="selectin", passive_deletes=True
    )

    reviews: Mapped[list["ReviewModel"]] = relationship(
        back_populates="episode", cascade="all, delete-orphan", passive_deletes=True
    )

    watch_history: Mapped[list["WatchHistoryModel"]] = relationship(
        back_populates="episode", cascade="all, delete-orphan", passive_deletes=True
    )
