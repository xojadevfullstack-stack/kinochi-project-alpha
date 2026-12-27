"""API v1 — Signed stream URL endpoint for external MTProto stream microservice."""

import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db_session
from app.api.limiter import limiter
from app.core.analytics import record_media_view
from app.core.config import settings
from app.core.stream_token import create_stream_token
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import EpisodeModel, SeasonModel, SeriesModel
from app.infrastructure.db.models.translation import EpisodeTranslationModel, MovieTranslationModel

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/stream", tags=["stream"])


class StreamUrlResponse(BaseModel):
    stream_url: str
    expires_in: int
    translation_id: int
    language: str


async def _fetch_published_translation(
    db: AsyncSession,
    media_type: Literal["movie", "episode"],
    translation_id: int,
):
    if media_type == "movie":
        stmt = (
            select(MovieTranslationModel)
            .join(MovieModel, MovieTranslationModel.movie_id == MovieModel.id)
            .where(
                MovieTranslationModel.id == translation_id,
                MovieModel.publish_status == "published",
            )
        )
    else:
        stmt = (
            select(EpisodeTranslationModel)
            .join(EpisodeModel, EpisodeTranslationModel.episode_id == EpisodeModel.id)
            .join(SeasonModel, EpisodeModel.season_id == SeasonModel.id)
            .join(SeriesModel, SeasonModel.series_id == SeriesModel.id)
            .where(
                EpisodeTranslationModel.id == translation_id,
                SeriesModel.publish_status == "published",
            )
        )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


@router.get("/url", response_model=StreamUrlResponse)
@limiter.limit("30/minute")
async def get_signed_stream_url(
    request: Request,
    media_type: Literal["movie", "episode"] = Query(...),
    translation_id: int = Query(..., ge=1),
    db: AsyncSession = Depends(get_db_session),
):
    """Return a short-lived HMAC-signed stream URL pointing to the external VPS streamer."""
    base_url = (settings.STREAM_SERVICE_URL or "").strip().rstrip("/")
    secret = (settings.STREAM_SIGNING_SECRET or "").strip()
    if not base_url or not secret or not settings.STORAGE_CHANNEL_ID:
        raise HTTPException(status_code=503, detail="Stream xizmati hozircha sozlanmagan.")

    translation = await _fetch_published_translation(db, media_type, translation_id)
    if translation is None or not translation.storage_channel_message_id:
        raise HTTPException(status_code=404, detail="Video oqimi topilmadi.")

    ttl = max(60, int(settings.STREAM_TOKEN_TTL_SECONDS))
    token = create_stream_token(
        secret=secret,
        chat_id=settings.STORAGE_CHANNEL_ID,
        message_id=translation.storage_channel_message_id,
        media_type=media_type,
        translation_id=translation.id,
        ttl_seconds=ttl,
    )
    try:
        forwarded_for = request.headers.get("x-forwarded-for", "")
        client_ip = forwarded_for.split(",")[0].strip() if forwarded_for else ""
        if not client_ip:
            client_ip = request.client.host if request.client else "unknown"
        if media_type == "movie":
            await record_media_view(
                db,
                media_type="movie",
                movie_id=translation.movie_id,
                source="stream",
                dedup_key=f"stream:{client_ip}:movie:{translation.movie_id}",
                dedup_ttl_seconds=3600,
            )
        else:
            await record_media_view(
                db,
                media_type="series",
                episode_id=translation.episode_id,
                source="stream",
                dedup_key=f"stream:{client_ip}:episode:{translation.episode_id}",
                dedup_ttl_seconds=3600,
            )
    except Exception as exc:
        logger.warning("Failed to record stream view (%s:%s): %s", media_type, translation_id, exc)

    return StreamUrlResponse(
        stream_url=f"{base_url}/s/{token}",
        expires_in=ttl,
        translation_id=translation.id,
        language=translation.language,
    )
