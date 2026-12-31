"""
Movie domain entity.
"""
from datetime import date, datetime
from pydantic import BaseModel, ConfigDict, Field

from app.domain.categories.entities import Category
from app.domain.pages.entities import Page


class Movie(BaseModel):
    id: int | None = None
    title: str = Field(..., min_length=1, max_length=255)
    original_title: str | None = Field(None, max_length=255)
    title_ru: str | None = Field(None, max_length=255)
    title_en: str | None = Field(None, max_length=255)
    search_aliases: str | None = None
    description: str | None = None
    imdb_rating: float | None = Field(None, ge=0, le=10)
    tmdb_rating: float | None = Field(None, ge=0, le=10)
    tmdb_id: int | None = None
    kinochi_rating: float | None = None
    kinochi_votes_count: int = 0
    genres: str | None = None # Comma-separated string or list, keeping simple for now
    cast: str | None = None
    director: str | None = None
    release_year: int | None = None
    release_date: date | None = None
    runtime: int | None = None # In minutes
    poster_url: str | None = None
    logo_url: str | None = None
    backdrop_url: str | None = None
    age_rating: str | None = None
    digital_release_date: str | None = None
    imdb_id: str | None = None
    trailer_url: str | None = None
    code: str = Field(..., min_length=1, max_length=50) # Unique code
    short_code: str | None = Field(None, max_length=16) # Short numeric alias for SMM/social media
    publish_status: str = "pending"
    is_18_plus: bool = False
    
    source_chat_id: int | None = None
    source_topic_id: int | None = None
    source_type: str | None = None
    custom_source_name: str | None = None
    custom_source_logo: str | None = None
    
    translations: list['MovieTranslation'] = Field(default_factory=list)
    
    created_at: datetime | None = None
    updated_at: datetime | None = None
    
    categories: list[Category] = Field(default_factory=list)
    pages: list['Page'] = Field(default_factory=list)
    
    model_config = ConfigDict(from_attributes=True)

class MovieTranslation(BaseModel):
    id: int | None = None
    movie_id: int
    language: str
    part_number: int | None = None
    file_size_bytes: int | None = None
    quality: str | None = None
    telegram_file_id: str | None = None
    storage_channel_message_id: int | None = None
    external_stream_url: str | None = None
    created_at: datetime | None = None
    
    model_config = ConfigDict(from_attributes=True)
