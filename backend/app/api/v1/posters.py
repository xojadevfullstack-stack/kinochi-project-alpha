"""Telegram poster storage (channel + forum topic) and public proxy endpoints."""

import html
import logging
import os
import re
from typing import Any, Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Request, Response, UploadFile

from app.api.deps import get_current_admin
from app.api.limiter import limiter
from app.core.config import settings
from app.infrastructure.telegram.telegram_client import telegram_client

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/posters", tags=["posters"])

_VALID_FILE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{20,160}$")
_ALLOWED_POSTER_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".avif"}
_MAX_POSTER_UPLOAD_BYTES = 10 * 1024 * 1024


def is_allowed_poster_upload(filename: str | None, content_type: str | None) -> bool:
    """Return True for image/* MIME types or recognized image extensions with generic/empty MIME."""
    mime = (content_type or "").strip().lower()
    if mime.startswith("image/"):
        return True
    if mime in ("", "application/octet-stream", "binary/octet-stream"):
        ext = os.path.splitext((filename or "").strip().lower())[1]
        return ext in _ALLOWED_POSTER_EXTENSIONS
    return False
_DEFAULT_PUBLIC_API_BASE = "https://kinochi-project-alpha.onrender.com"
_BACKFILL_SKIP_CACHE: set[str] = set()
_BACKFILL_SKIP_TTL_SEC = 7 * 86400
_BACKFILL_DAY_COUNTS: dict[str, int] = {}
_DEFAULT_BACKFILL_DAILY_LIMIT = 5
_BACKFILL_LAST_RUN_MONOTONIC: float = 0.0


def _normalize_public_api_base(raw_base: str) -> str:
    """Normalize PUBLIC_API_BASE_URL, collapsing accidental duplicate schemes like https:https://."""
    cleaned = (raw_base or "").strip()
    cleaned = re.sub(r"^(?:https?:/*)+", "", cleaned, flags=re.IGNORECASE).strip("/")
    if not cleaned:
        return _DEFAULT_PUBLIC_API_BASE
    if raw_base.strip().lower().startswith("http://") and not raw_base.strip().lower().startswith("http:https"):
        return f"http://{cleaned}"
    return f"https://{cleaned}"


def build_telegram_poster_url(file_id: str) -> str:
    """Build a permanent public backend proxy URL for a Telegram-stored poster."""
    base = _normalize_public_api_base(
        os.getenv("PUBLIC_API_BASE_URL")
        or os.getenv("RENDER_EXTERNAL_URL")
        or _DEFAULT_PUBLIC_API_BASE
    )
    return f"{base}/api/v1/posters/tg/{file_id}"


async def _mirror_poster_to_topic(
    chat_id: int | str | None,
    topic_id: Optional[int],
    photo_bytes: bytes,
    caption: str,
    label: str = "topic",
) -> None:
    """Best-effort mirror of localized poster bytes to a Telegram forum topic."""
    if not chat_id or not topic_id:
        return
    try:
        topic_res = await telegram_client.send_photo_with_result(
            chat_id=chat_id,
            photo_bytes=photo_bytes,
            filename="uzbek_poster.jpg",
            caption=caption,
            parse_mode="HTML",
            message_thread_id=int(topic_id),
        )
        if not topic_res.success:
            logger.warning(
                "Poster uploaded to channel but %s mirror failed (chat=%s topic=%s): %s",
                label,
                chat_id,
                topic_id,
                topic_res.error,
            )
    except Exception as exc:
        logger.warning("Poster %s mirror exception (chat=%s topic=%s): %s", label, chat_id, topic_id, exc)


async def upload_poster_to_telegram(
    photo_bytes: bytes,
    title: str,
    code: Optional[str] = None,
    topic_chat_id: Optional[int | str] = None,
    topic_id: Optional[int] = None,
) -> Optional[str]:
    """Save localized poster in STORAGE_CHANNEL_ID, the media's forum topic, and the 'posterlar' archive topic."""
    if not photo_bytes:
        return None

    safe_title = html.escape(title or "Poster")
    code_line = f"\n🔑 Kod: <code>{html.escape(str(code))}</code>" if code else ""
    caption = f"🖼 <b>{safe_title}</b> (O'zbekcha poster){code_line}"

    storage_id = settings.STORAGE_CHANNEL_ID
    res = await telegram_client.send_photo_with_result(
        chat_id=storage_id,
        photo_bytes=photo_bytes,
        filename="uzbek_poster.jpg",
        caption=caption,
        parse_mode="HTML",
    )
    if not res.success or not res.file_id:
        logger.warning("Failed to upload localized poster to STORAGE_CHANNEL_ID (%s): %s", storage_id, res.error)
        return None

    target_topic_chat = topic_chat_id or settings.AUTO_TOPIC_CHAT_ID
    await _mirror_poster_to_topic(target_topic_chat, topic_id, photo_bytes, caption, label="media topic")

    posters_chat = settings.AUTO_TOPIC_CHAT_ID
    posters_topic_id = getattr(settings, "POSTERS_TOPIC_ID", None)
    same_dest = (
        bool(topic_id)
        and bool(posters_topic_id)
        and int(posters_topic_id) == int(topic_id)
        and str(posters_chat) == str(target_topic_chat)
    )
    if posters_chat and posters_topic_id and not same_dest:
        await _mirror_poster_to_topic(posters_chat, int(posters_topic_id), photo_bytes, caption, label="posterlar topic")

    return build_telegram_poster_url(res.file_id)


@router.get("/tg/{file_id}")
@limiter.limit("1500/minute")
async def get_telegram_poster(request: Request, file_id: str) -> Response:
    """Stream a Telegram-stored poster publicly without exposing BOT_TOKEN."""
    if not _VALID_FILE_ID_RE.match(file_id):
        raise HTTPException(status_code=400, detail="Noto'g'ri Telegram file_id formati")

    result = await telegram_client.download_file_bytes(file_id)
    if not result:
        raise HTTPException(status_code=404, detail="Poster topilmadi")

    content, mime_type = result
    return Response(
        content=content,
        media_type=mime_type,
        headers={
            "Cache-Control": "public, max-age=31536000, immutable",
            "CDN-Cache-Control": "public, max-age=31536000",
        },
    )


async def _safe_topic_id_if_unique(
    db: Any,
    media_type: str,
    media_id: int,
    topic_id: Optional[int],
) -> Optional[int]:
    """Return topic_id only if no other movie or series claims the same forum topic."""
    if not topic_id:
        return None
    try:
        from sqlalchemy import select
        from app.infrastructure.db.models.movie import MovieModel
        from app.infrastructure.db.models.series import SeriesModel
        from app.infrastructure.db.models.source import SourceModel

        m_stmt = select(MovieModel.id).where(MovieModel.source_topic_id == int(topic_id))
        if media_type == "movie":
            m_stmt = m_stmt.where(MovieModel.id != int(media_id))
        if (await db.execute(m_stmt.limit(1))).scalar_one_or_none() is not None:
            logger.warning("Skipping poster topic mirror for %s #%s: topic_id=%s collides with another movie", media_type, media_id, topic_id)
            return None

        s_stmt = (
            select(SeriesModel.id)
            .join(SourceModel, SeriesModel.source_id == SourceModel.id)
            .where(SourceModel.topic_id == int(topic_id))
        )
        if media_type == "series":
            s_stmt = s_stmt.where(SeriesModel.id != int(media_id))
        if (await db.execute(s_stmt.limit(1))).scalar_one_or_none() is not None:
            logger.warning("Skipping poster topic mirror for %s #%s: topic_id=%s collides with another series", media_type, media_id, topic_id)
            return None
    except Exception as exc:
        logger.debug("Topic uniqueness check failed (%s #%s topic=%s): %s", media_type, media_id, topic_id, exc)
    return int(topic_id)


def should_localize_poster(tmdb_id: Optional[int], poster_url: Optional[str]) -> bool:
    """Return True when media has a TMDb ID or external poster_url not yet stored on /posters/tg/."""
    clean_url = (poster_url or "").strip()
    if "/api/v1/posters/tg/" in clean_url:
        return False
    return bool((tmdb_id and int(tmdb_id) > 0) or clean_url.startswith(("http://", "https://")))


async def run_poster_localization_task(
    media_type: Literal["movie", "series"],
    media_id: int,
    allow_in_testing: bool = False,
) -> Optional[str]:
    """Background task: localize movie/series poster to Uzbek, save in Telegram, update DB."""
    if os.getenv("APP_ENV") == "testing" and not allow_in_testing:
        return None
    try:
        from sqlalchemy import select
        from sqlalchemy.orm import selectinload

        from app.core.cache import delete_cache_pattern
        from app.core.quota_budget import get_render_media_lock
        from app.infrastructure.db.models.movie import MovieModel
        from app.infrastructure.db.models.series import SeriesModel
        from app.infrastructure.db.session import async_session_factory
        from app.infrastructure.external.poster_localizer import localize_poster_and_upload

        async with get_render_media_lock():
            async with async_session_factory() as db:
                if media_type == "movie":
                    stmt = select(MovieModel).where(MovieModel.id == media_id)
                    obj = (await db.execute(stmt)).scalar_one_or_none()
                    if not obj:
                        return None
                    topic_chat_id = getattr(obj, "source_chat_id", None)
                    topic_id = getattr(obj, "source_topic_id", None)
                    code = getattr(obj, "code", None)
                else:
                    stmt = select(SeriesModel).options(selectinload(SeriesModel.source)).where(SeriesModel.id == media_id)
                    obj = (await db.execute(stmt)).scalar_one_or_none()
                    if not obj:
                        return None
                    src = getattr(obj, "source", None)
                    topic_chat_id = getattr(src, "chat_id", None) if src else None
                    topic_id = getattr(src, "topic_id", None) if src else None
                    code = None

                safe_topic_id = await _safe_topic_id_if_unique(db, media_type, int(obj.id), topic_id)
                new_url = await localize_poster_and_upload(
                    title=obj.title,
                    tmdb_id=getattr(obj, "tmdb_id", None),
                    content_type="tv" if media_type == "series" else "movie",
                    manual_poster_url=getattr(obj, "poster_url", None),
                    code=code,
                    topic_chat_id=topic_chat_id,
                    topic_id=safe_topic_id,
                    original_title=getattr(obj, "original_title", None),
                    is_adult=bool(getattr(obj, "is_18_plus", False)),
                )
                if new_url and new_url != obj.poster_url:
                    obj.poster_url = new_url
                    await db.commit()
                    await delete_cache_pattern("cache:movies:*" if media_type == "movie" else "cache:series:*")
                    await delete_cache_pattern("cache:search:*")
                return new_url
    except Exception as exc:
        logger.warning("Poster localization background task failed (%s #%s): %s", media_type, media_id, exc)
        return None


def schedule_poster_localization(
    background_tasks: BackgroundTasks,
    media_type: Literal["movie", "series"],
    media_id: Optional[int],
    tmdb_id: Optional[int] = None,
    poster_url: Optional[str] = None,
) -> None:
    """Schedule automatic Uzbek poster localization when TMDb ID or external poster_url is provided."""
    if not media_id or not should_localize_poster(tmdb_id=tmdb_id, poster_url=poster_url):
        return
    background_tasks.add_task(run_poster_localization_task, media_type, int(media_id))


@router.post("/upload")
@limiter.limit("20/minute")
async def upload_manual_poster(
    request: Request,
    file: UploadFile = File(...),
    admin: dict = Depends(get_current_admin),
) -> dict[str, Any]:
    """Upload a local poster image to Telegram storage and return a permanent proxy URL."""
    if not is_allowed_poster_upload(file.filename, file.content_type):
        raise HTTPException(
            status_code=400,
            detail="Faqat rasm fayllari ruxsat etiladi (.jpg, .png, .webp).",
        )
    content = await file.read(_MAX_POSTER_UPLOAD_BYTES + 1)
    if not content:
        raise HTTPException(status_code=400, detail="Bo'sh fayl yuklandi.")
    if len(content) > _MAX_POSTER_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="Poster hajmi 10 MB dan oshmasligi kerak.")

    res = await telegram_client.send_photo_with_result(
        chat_id=settings.STORAGE_CHANNEL_ID,
        photo_bytes=content,
        filename=file.filename or "poster.jpg",
        caption="🖼 Admin panel orqali yuklangan poster",
        parse_mode="HTML",
    )
    if not res.success or not res.file_id:
        raise HTTPException(
            status_code=502,
            detail=f"Posterni Telegram storage'ga saqlab bo'lmadi: {res.error or 'noma`lum xato'}",
        )
    return {"success": True, "poster_url": build_telegram_poster_url(res.file_id)}


@router.post("/localize/{media_type}/{media_id}")
@limiter.limit("20/minute")
async def localize_media_poster_now(
    request: Request,
    media_type: Literal["movie", "series"],
    media_id: int,
    admin: dict = Depends(get_current_admin),
) -> dict:
    """Admin endpoint to trigger Uzbek poster localization immediately."""
    new_url = await run_poster_localization_task(media_type, media_id, allow_in_testing=True)
    if not new_url:
        raise HTTPException(status_code=400, detail="Posterni o'zbekchalashtirib bo'lmadi (TMDb ID yoki poster_url tekshiring).")
    return {"success": True, "poster_url": new_url}


async def _is_backfill_skipped(cache_key: str) -> bool:
    if cache_key in _BACKFILL_SKIP_CACHE:
        return True
    try:
        from app.core.cache import get_cache

        val = await get_cache(cache_key)
        if val is not None:
            _BACKFILL_SKIP_CACHE.add(cache_key)
            return True
    except Exception as exc:
        logger.debug("Poster backfill skip check failed (%s): %s", cache_key, exc)
    return False


async def _mark_backfill_skipped(cache_key: str) -> None:
    _BACKFILL_SKIP_CACHE.add(cache_key)
    try:
        from app.core.cache import set_cache

        await set_cache(cache_key, "1", ttl_seconds=_BACKFILL_SKIP_TTL_SEC)
    except Exception as exc:
        logger.debug("Poster backfill skip mark failed (%s): %s", cache_key, exc)


async def _get_backfill_daily_count(day_key: str) -> int:
    in_proc = _BACKFILL_DAY_COUNTS.get(day_key, 0)
    try:
        from app.core.cache import get_cache

        val = await get_cache(day_key)
        if val is not None:
            return max(in_proc, int(val))
    except Exception as exc:
        logger.debug("Poster backfill daily count read failed (%s): %s", day_key, exc)
    return in_proc


async def _inc_backfill_daily_count(day_key: str) -> None:
    new_val = (await _get_backfill_daily_count(day_key)) + 1
    _BACKFILL_DAY_COUNTS[day_key] = new_val
    try:
        from app.core.cache import set_cache

        await set_cache(day_key, str(new_val), ttl_seconds=36 * 3600)
    except Exception as exc:
        logger.debug("Poster backfill daily count write failed (%s): %s", day_key, exc)


async def backfill_one_unlocalized_poster(
    db: Any,
    allow_in_testing: bool = False,
    daily_limit: Optional[int] = None,
) -> dict[str, Any]:
    """Safely localize 1 already-uploaded movie/series poster using v10 quality gate, 7d skip & daily cap."""
    global _BACKFILL_LAST_RUN_MONOTONIC
    if os.getenv("APP_ENV") == "testing" and not allow_in_testing:
        return {"localized": 0, "skipped": 0}
    import time
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import case, or_, select
    from sqlalchemy.orm import selectinload

    min_interval = max(0, int(os.getenv("POSTER_BACKFILL_MIN_INTERVAL_SEC", "0") or "0"))
    now_mono = time.monotonic()
    if min_interval > 0 and _BACKFILL_LAST_RUN_MONOTONIC > 0 and (now_mono - _BACKFILL_LAST_RUN_MONOTONIC) < min_interval:
        return {"localized": 0, "skipped": 0, "paced": True}

    tashkent_day = (datetime.now(timezone.utc) + timedelta(hours=5)).strftime("%Y-%m-%d")
    day_key = f"poster:v10:backfill:day:{tashkent_day}"
    eff_limit = daily_limit if daily_limit is not None else max(0, int(os.getenv("POSTER_BACKFILL_DAILY_LIMIT", str(_DEFAULT_BACKFILL_DAILY_LIMIT))))
    if eff_limit == 0 or (await _get_backfill_daily_count(day_key)) >= eff_limit:
        return {"localized": 0, "skipped": 0, "capped": True}

    from app.core.cache import delete_cache_pattern
    from app.core.gemini_keys import _COOLDOWNS, get_network_error_seq
    from app.core.quota_budget import get_render_media_lock
    from app.infrastructure.db.models.movie import MovieModel
    from app.infrastructure.db.models.series import SeriesModel
    from app.infrastructure.db.query_filters import anime_condition
    from app.infrastructure.external.poster_localizer import localize_poster_and_upload

    candidates: list[tuple[str, Any, Optional[str], Optional[int | str], Optional[int]]] = []
    movies = (
        await db.execute(
            select(MovieModel)
            .where(
                MovieModel.publish_status != "rejected",
                or_(MovieModel.poster_url.is_(None), ~MovieModel.poster_url.contains("/posters/tg/")),
            )
            .order_by(case((MovieModel.publish_status == "published", 0), else_=1), MovieModel.id.desc())
            .limit(100)
        )
    ).scalars().all()
    for m in movies:
        if should_localize_poster(getattr(m, "tmdb_id", None), getattr(m, "poster_url", None)):
            candidates.append(("movie", m, getattr(m, "code", None), getattr(m, "source_chat_id", None), getattr(m, "source_topic_id", None)))

    anime_series = (
        await db.execute(
            select(SeriesModel)
            .options(selectinload(SeriesModel.source))
            .where(
                SeriesModel.publish_status != "rejected",
                anime_condition(SeriesModel),
                or_(SeriesModel.poster_url.is_(None), ~SeriesModel.poster_url.contains("/posters/tg/")),
            )
            .order_by(case((SeriesModel.publish_status == "published", 0), else_=1), SeriesModel.id.desc())
            .limit(120)
        )
    ).scalars().all()
    seen_sids: set[int] = set()
    for sr in anime_series:
        if should_localize_poster(getattr(sr, "tmdb_id", None), getattr(sr, "poster_url", None)):
            src = getattr(sr, "source", None)
            candidates.append(("series", sr, None, getattr(src, "chat_id", None) if src else None, getattr(src, "topic_id", None) if src else None))
            seen_sids.add(int(sr.id))

    series_rows = (
        await db.execute(
            select(SeriesModel)
            .options(selectinload(SeriesModel.source))
            .where(
                SeriesModel.publish_status != "rejected",
                or_(SeriesModel.poster_url.is_(None), ~SeriesModel.poster_url.contains("/posters/tg/")),
            )
            .order_by(case((SeriesModel.publish_status == "published", 0), else_=1), SeriesModel.id.desc())
            .limit(120)
        )
    ).scalars().all()
    for sr in series_rows:
        if int(sr.id) in seen_sids:
            continue
        if should_localize_poster(getattr(sr, "tmdb_id", None), getattr(sr, "poster_url", None)):
            src = getattr(sr, "source", None)
            candidates.append(("series", sr, None, getattr(src, "chat_id", None) if src else None, getattr(src, "topic_id", None) if src else None))

    pub_candidates = [c for c in candidates if getattr(c[1], "publish_status", None) == "published"]
    other_candidates = [c for c in candidates if getattr(c[1], "publish_status", None) != "published"]
    candidates = pub_candidates + other_candidates

    prefer_textless = os.getenv("POSTER_BACKFILL_PREFER_TEXTLESS", "1").strip().lower() in {"1", "true", "yes", "on"}
    for media_type, obj, code, topic_chat_id, topic_id in candidates:
        skip_key = f"poster:v10:skip:{media_type}:{obj.id}"
        if await _is_backfill_skipped(skip_key):
            continue
        _BACKFILL_LAST_RUN_MONOTONIC = time.monotonic()
        await _inc_backfill_daily_count(day_key)
        safe_topic_id = await _safe_topic_id_if_unique(db, media_type, int(obj.id), topic_id)
        before_cd = dict(_COOLDOWNS)
        before_net = get_network_error_seq()
        async with get_render_media_lock():
            new_url = await localize_poster_and_upload(
                title=obj.title,
                tmdb_id=getattr(obj, "tmdb_id", None),
                content_type="tv" if media_type == "series" else "movie",
                manual_poster_url=getattr(obj, "poster_url", None),
                code=code,
                topic_chat_id=topic_chat_id,
                topic_id=safe_topic_id,
                original_title=getattr(obj, "original_title", None),
                prefer_textless=prefer_textless,
                is_adult=bool(getattr(obj, "is_18_plus", False)),
            )
        if new_url and new_url != obj.poster_url:
            obj.poster_url = new_url
            await db.flush()
            await delete_cache_pattern("cache:movies:*" if media_type == "movie" else "cache:series:*")
            await delete_cache_pattern("cache:search:*")
            return {"localized": 1, "skipped": 0, "media_type": media_type, "media_id": obj.id, "title": obj.title}
        new_key_cooldown = any(v > before_cd.get(k, 0.0) for k, v in _COOLDOWNS.items() if k[0] != "*")
        if not new_key_cooldown and get_network_error_seq() == before_net:
            await _mark_backfill_skipped(skip_key)
        return {"localized": 0, "skipped": 1, "media_type": media_type, "media_id": obj.id, "title": obj.title}
    return {"localized": 0, "skipped": 0}
