"""
Movie ORM model and association tables.
"""
from datetime import date, datetime
from sqlalchemy import String, Integer, Float, Text, ForeignKey, Column, Table, func, BigInteger, Boolean, Date, Index, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.session import Base


# Many-to-many association table between movies and categories
movie_category_table = Table(
    "movie_category",
    Base.metadata,
    Column("movie_id", Integer, ForeignKey("movies.id", ondelete="CASCADE"), primary_key=True),
    Column("category_id", Integer, ForeignKey("categories.id", ondelete="CASCADE"), primary_key=True),
)


class MovieModel(Base):
    __tablename__ = "movies"
    __table_args__ = (
        Index("uq_movies_tmdb_id", "tmdb_id", unique=True, postgresql_where=text("tmdb_id IS NOT NULL")),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    original_title: Mapped[str | None] = mapped_column(String(255))
    title_ru: Mapped[str | None] = mapped_column(String(255), nullable=True)
    title_en: Mapped[str | None] = mapped_column(String(255), nullable=True)
    search_aliases: Mapped[str | None] = mapped_column(Text, nullable=True)
    description: Mapped[str | None] = mapped_column(Text)
    
    imdb_rating: Mapped[float | None] = mapped_column(Float)
    tmdb_rating: Mapped[float | None] = mapped_column(Float)
    tmdb_id: Mapped[int | None] = mapped_column(Integer, index=True, nullable=True)
    kinochi_rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    kinochi_votes_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    
    genres: Mapped[str | None] = mapped_column(String(255))
    cast: Mapped[str | None] = mapped_column(Text)
    director: Mapped[str | None] = mapped_column(String(255))
    
    release_year: Mapped[int | None] = mapped_column(Integer, index=True)
    release_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    runtime: Mapped[int | None] = mapped_column(Integer)
    
    poster_url: Mapped[str | None] = mapped_column(String(1024))
    logo_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    backdrop_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    age_rating: Mapped[str | None] = mapped_column(String(16), nullable=True)
    digital_release_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    imdb_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    trailer_url: Mapped[str | None] = mapped_column(String(1024))
    
    code: Mapped[str] = mapped_column(String(8), nullable=False, unique=True, index=True)
    short_code: Mapped[str | None] = mapped_column(String(16), nullable=True, unique=True, index=True)
    publish_status: Mapped[str] = mapped_column(String(50), default="pending", server_default="pending", nullable=False, index=True)
    is_18_plus: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    view_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False, index=True)
    search_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False, index=True)
    
    source_chat_id: Mapped[int | None] = mapped_column(BigInteger, index=True)
    source_topic_id: Mapped[int | None] = mapped_column(Integer, index=True)
    source_type: Mapped[str | None] = mapped_column(String(50), default="uzmovi", server_default="uzmovi")
    custom_source_name: Mapped[str | None] = mapped_column(String(255))
    custom_source_logo: Mapped[str | None] = mapped_column(String(1024))
    
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )

    categories: Mapped[list["CategoryModel"]] = relationship(
        secondary=movie_category_table, back_populates="movies", lazy="selectin"
    )

    translations: Mapped[list["MovieTranslationModel"]] = relationship(
        back_populates="movie", cascade="all, delete-orphan", lazy="selectin", passive_deletes=True
    )

    pages: Mapped[list["PageModel"]] = relationship(
        secondary="page_movie", back_populates="movies", lazy="selectin"
    )

    reviews: Mapped[list["ReviewModel"]] = relationship(
        back_populates="movie", cascade="all, delete-orphan", passive_deletes=True
    )

    watch_history: Mapped[list["WatchHistoryModel"]] = relationship(
        back_populates="movie", cascade="all, delete-orphan", passive_deletes=True
    )
