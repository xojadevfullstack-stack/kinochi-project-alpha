"""SMM Background Worker: Dual-Mode Clip Generator & Multi-Platform Scheduler (Slice 3B)."""
from __future__ import annotations

import asyncio
import logging
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, List, Optional

from sqlalchemy import case, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import EpisodeModel, SeasonModel, SeriesModel
from app.infrastructure.db.models.smm import SmmClipJobModel, SmmSettingsModel
from app.infrastructure.db.models.translation import EpisodeTranslationModel, MovieTranslationModel
from scraper.smm_clipper import download_sparse_clip_source
from scraper.smm_pipeline import _fetch_poster_bytes, create_smart_smm_clip
from scraper.smm_policy_gate import is_media_smm_eligible
from scraper.smm_publishers.dispatcher import MultiPlatformDispatcher
from scraper.smm_publishers.telegram_pub import (
    TelegramChannelPublisher,
    _post_telegram_video,
    build_movie_caption,
    send_admin_alert,
    send_admin_smm_preview,
    send_smm_topic_clip,
)
from scraper.smm_rubric_engine import create_rubric_smm_clip
from scraper.smm_rubric_planner import RUBRIC_MODES, pick_rubric_media, select_daily_slot_mode

logger = logging.getLogger(__name__)

_WORKER_STATE: dict[str, Any] = {
    "running": False,
    "started_at": None,
    "last_tick_at": None,
    "last_error": None,
    "last_result": None,
}


def get_smm_worker_state() -> dict[str, Any]:
    """Return non-secret SMM background worker runtime state for /smm/progress diagnostics."""
    return {
        "enabled": os.getenv("SMM_AUTOPILOT_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"},
        "has_smm_session": bool(resolve_smm_session_string()),
        "has_api_id": os.getenv("TELEGRAM_API_ID", "").strip().isdigit(),
        "has_storage_id": bool(os.getenv("STORAGE_CHANNEL_ID", "").strip()),
        **dict(_WORKER_STATE),
    }


TASHKENT_TZ = timezone(timedelta(hours=5))


def is_schedule_due(
    schedule_hours: List[str],
    now: datetime,
    last_published_at: Optional[datetime],
    daily_count: int,
    daily_limit: int,
    monthly_count: int = 0,
    monthly_limit: int = 90,
) -> bool:
    """Return True when daily/monthly quota remains and current HH:00 slot has not yet published."""
    if daily_count >= daily_limit or monthly_count >= monthly_limit or not schedule_hours:
        return False
    cur_hhmm = now.strftime("%H:%M")
    cur_hour = now.strftime("%H:")
    due_slots = [s for s in schedule_hours if s and s <= cur_hhmm]
    slot_match = any(s == cur_hhmm or s.startswith(cur_hour) for s in schedule_hours) or (daily_count < len(due_slots))
    if not slot_match:
        return False
    if last_published_at:
        last_cmp = (
            last_published_at.astimezone(now.tzinfo)
            if (now.tzinfo and last_published_at.tzinfo)
            else last_published_at
        )
        if last_cmp.strftime("%Y-%m-%d %H") == now.strftime("%Y-%m-%d %H"):
            return False
    return True


async def _choose_best_viral_episode(series_title: str, available_eps: list[tuple[int, int]]) -> Optional[tuple[int, int]]:
    """Ask AI Director (Gemma 4/Gemini) which available episode has the best fight or plot-twist climax."""
    if len(available_eps) < 2:
        return None
    try:
        from scraper.smm_scene_finder import _post_scene_llm_json

        ep_str = ", ".join(f"S{sn:02d}E{en:02d}" for sn, en in available_eps[:60])
        prompt = (
            f"You are a viral Reels/Shorts film editor selecting ONE episode of '{series_title}' ONLY from this available list: [{ep_str}].\n"
            "Pick the SINGLE episode famous for its BIGGEST PHYSICAL FIGHT, SWORD/SUPERPOWER BATTLE, OR SHOCKING PLOT-TWIST CLIMAX (avoid slow talking exposition).\n"
            'Return STRICT JSON ONLY: {"season": int, "episode": int}'
        )
        res = await asyncio.wait_for(_post_scene_llm_json(prompt, temperature=0.1, timeout=10.0), timeout=14.0)
        if res and res.get("season") and res.get("episode"):
            cand = (int(res["season"]), int(res["episode"]))
            if cand in available_eps:
                return cand
    except Exception:
        pass
    return None


async def _pick_top_series_episode(db: AsyncSession) -> Optional[SmmClipJobModel]:
    """Select an iconic fight/plot-twist episode from a fresh high-rated series without repeating recent series."""
    import re

    used_ep_ids = select(SmmClipJobModel.media_id).where(
        SmmClipJobModel.media_type == "episode",
        SmmClipJobModel.media_id.isnot(None),
    )
    used_codes = select(SmmClipJobModel.movie_code)
    recent_ep_titles = list(
        (
            await db.execute(
                select(SmmClipJobModel.title)
                .where(SmmClipJobModel.media_type == "episode")
                .order_by(SmmClipJobModel.id.desc())
                .limit(5)
            )
        )
        .scalars()
        .all()
    )
    recent_series = {re.sub(r"\s+S\d+E\d+$", "", str(t or "")).strip().lower() for t in recent_ep_titles if t}

    has_ep_storage = exists(
        select(EpisodeTranslationModel.id).where(
            EpisodeTranslationModel.episode_id == EpisodeModel.id,
            EpisodeTranslationModel.storage_channel_message_id.isnot(None),
        )
    )
    ep_score = (
        func.coalesce(SeriesModel.imdb_rating, 0.0) * 10.0
        + case((SeriesModel.release_year >= 2023, 25.0), else_=0.0)
        + case(((SeasonModel.season_number == 1) & (EpisodeModel.episode_number == 1), 15.0), else_=0.0)
        + func.coalesce(SeriesModel.view_count, 0) * 2.0
    )
    stmt = (
        select(EpisodeModel, SeasonModel, SeriesModel)
        .join(SeasonModel, EpisodeModel.season_id == SeasonModel.id)
        .join(SeriesModel, SeasonModel.series_id == SeriesModel.id)
        .where(
            SeriesModel.publish_status == "published",
            or_(SeriesModel.imdb_rating >= 7.3, SeriesModel.release_year >= 2023),
            or_(SeriesModel.is_18_plus.is_(False), SeriesModel.is_18_plus.is_(None)),
            has_ep_storage,
            EpisodeModel.id.notin_(used_ep_ids),
            func.coalesce(EpisodeModel.short_code, EpisodeModel.code).notin_(used_codes),
            EpisodeModel.code.notin_(used_codes),
        )
        .order_by(ep_score.desc(), EpisodeModel.id.asc())
        .limit(40)
    )
    rows = (await db.execute(stmt)).all()
    eligible_rows = [
        (ep, season, ser)
        for ep, season, ser in rows
        if is_media_smm_eligible(is_18_plus=bool(getattr(ser, "is_18_plus", False)), genres=None, title=ser.title)[0]
        and (getattr(ep, "short_code", None) or ep.code or "").strip()
    ]
    if not eligible_rows:
        return None
    fresh_rows = [r for r in eligible_rows if (r[2].title or "").strip().lower() not in recent_series]
    chosen_pool = fresh_rows or eligible_rows
    default_ep, default_season, target_ser = chosen_pool[0]

    ser_rows = (
        await db.execute(
            select(EpisodeModel, SeasonModel)
            .join(SeasonModel, EpisodeModel.season_id == SeasonModel.id)
            .where(
                SeasonModel.series_id == target_ser.id,
                has_ep_storage,
                EpisodeModel.id.notin_(used_ep_ids),
                func.coalesce(EpisodeModel.short_code, EpisodeModel.code).notin_(used_codes),
                EpisodeModel.code.notin_(used_codes),
            )
            .order_by(SeasonModel.season_number.asc(), EpisodeModel.episode_number.asc())
            .limit(80)
        )
    ).all()
    ep_lookup = {
        (int(sn.season_number), int(ep.episode_number)): (ep, sn)
        for ep, sn in ser_rows
        if (getattr(ep, "short_code", None) or ep.code or "").strip()
    }
    picked_ep, picked_season = default_ep, default_season
    if len(ep_lookup) >= 2:
        ai_pair = await _choose_best_viral_episode(target_ser.title, list(ep_lookup.keys()))
        if ai_pair and ai_pair in ep_lookup:
            picked_ep, picked_season = ep_lookup[ai_pair]

    ep_code = (getattr(picked_ep, "short_code", None) or picked_ep.code or "").strip()
    ep_title = f"{target_ser.title} S{int(picked_season.season_number):02d}E{int(picked_ep.episode_number):02d}"
    return await enqueue_smm_clip_job(
        db=db,
        movie_code=ep_code,
        title=ep_title,
        media_id=picked_ep.id,
        media_type="episode",
    )


async def auto_pick_catalog_movie(
    db: AsyncSession,
    now_local: Optional[datetime] = None,
    include_series: Optional[bool] = None,
    rubric_only: bool = False,
) -> Optional[SmmClipJobModel]:
    """Select weekly rubric media on prime evening slots (Mon/Wed/Fri/Sun) or alternate movies & top series."""
    if now_local is not None:
        day_start = now_local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
        week_start = (now_local - timedelta(days=now_local.weekday())).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
        today_modes = list((await db.execute(select(SmmClipJobModel.clip_mode).where(SmmClipJobModel.created_at >= day_start))).scalars().all())
        week_modes = list((await db.execute(select(SmmClipJobModel.clip_mode).where(SmmClipJobModel.created_at >= week_start))).scalars().all())
        rubric = select_daily_slot_mode(now_local, completed_today=today_modes, completed_week=week_modes)
        if rubric in RUBRIC_MODES:
            picked = await pick_rubric_media(db, rubric)
            if picked:
                return await enqueue_smm_clip_job(
                    db=db,
                    movie_code=picked["movie_code"],
                    title=picked["title"],
                    media_id=picked["media_id"],
                    media_type="movie",
                    clip_mode=rubric,
                )
            if rubric_only:
                return None
    if rubric_only:
        return None
    eff_series = (now_local is not None) if include_series is None else include_series
    if eff_series:
        last_scene_type = (
            await db.execute(
                select(SmmClipJobModel.media_type)
                .where(SmmClipJobModel.clip_mode == "scene")
                .order_by(SmmClipJobModel.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if last_scene_type == "movie":
            ep_job = await _pick_top_series_episode(db)
            if ep_job is not None:
                return ep_job
    used_ids = select(SmmClipJobModel.media_id).where(
        SmmClipJobModel.media_type == "movie",
        SmmClipJobModel.media_id.isnot(None),
    )
    used_codes = select(SmmClipJobModel.movie_code)
    has_storage = exists(
        select(MovieTranslationModel.id).where(
            MovieTranslationModel.movie_id == MovieModel.id,
            MovieTranslationModel.storage_channel_message_id.isnot(None),
            func.lower(func.coalesce(MovieTranslationModel.quality, "")).notin_(
                ("ts", "camrip", "hdts", "cam", "240p", "360p")
            ),
        )
    )
    quality_gate = or_(
        MovieModel.imdb_rating >= 7.3,
        (MovieModel.imdb_rating.is_(None) & or_(MovieModel.release_year.is_(None), MovieModel.release_year >= 2024)),
    )
    genres_l = func.lower(func.coalesce(MovieModel.genres, ""))
    high_retention = or_(
        genres_l.contains("triller"),
        genres_l.contains("thriller"),
        genres_l.contains("jangari"),
        genres_l.contains("ekshn"),
        genres_l.contains("action"),
        genres_l.contains("fantastika"),
        genres_l.contains("sci-fi"),
        genres_l.contains("anime"),
        genres_l.contains("sirli"),
        genres_l.contains("mystery"),
        genres_l.contains("kriminal"),
        genres_l.contains("sarguzasht"),
    )
    gem_score = (
        func.coalesce(MovieModel.imdb_rating, 0.0) * 12.0
        + case((MovieModel.imdb_rating >= 7.8, 30.0), else_=0.0)
        + case((MovieModel.release_year >= 2023, 25.0), else_=0.0)
        + case((high_retention, 18.0), else_=0.0)
        + func.coalesce(MovieModel.view_count, 0) * 4.0
    )
    base_where = [
        MovieModel.publish_status == "published",
        or_(MovieModel.is_18_plus.is_(False), MovieModel.is_18_plus.is_(None)),
        has_storage,
        MovieModel.id.notin_(used_ids),
        func.coalesce(MovieModel.short_code, MovieModel.code).notin_(used_codes),
        MovieModel.code.notin_(used_codes),
    ]
    stmt = (
        select(MovieModel)
        .where(*base_where, quality_gate)
        .order_by(gem_score.desc(), func.coalesce(MovieModel.release_year, 0).desc(), MovieModel.id.desc())
        .limit(1)
    )
    movie = (await db.execute(stmt)).scalar_one_or_none()
    if not movie:
        fallback_gate = or_(MovieModel.imdb_rating.is_(None), MovieModel.imdb_rating >= 6.4, MovieModel.release_year >= 2023)
        movie = (
            await db.execute(
                select(MovieModel)
                .where(*base_where, fallback_gate)
                .order_by(gem_score.desc(), func.coalesce(MovieModel.release_year, 0).desc(), MovieModel.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
    if not movie:
        return None
    eligible, _ = is_media_smm_eligible(bool(getattr(movie, "is_18_plus", False)), movie.genres, movie.title)
    if not eligible:
        return None
    pick_code = (getattr(movie, "short_code", None) or movie.code or "").strip()
    if not pick_code:
        return None
    return await enqueue_smm_clip_job(
        db=db,
        movie_code=pick_code,
        title=movie.title,
        media_id=movie.id,
        media_type="movie",
    )


async def enqueue_unposted_catalog_jobs(
    db: AsyncSession,
    *,
    limit: int = 200,
    include_series: bool = True,
    resume_paused: bool = False,
) -> dict[str, int]:
    """Queue eligible published movies/series without SMM jobs and optionally resume paused jobs."""
    resumed_paused = 0
    movies_queued = 0
    series_queued = 0
    budget = max(1, int(limit))

    used_codes = set(
        str(c).strip()
        for c in (await db.execute(select(SmmClipJobModel.movie_code).where(SmmClipJobModel.status != "paused"))).scalars().all()
        if c
    )
    if resume_paused:
        paused_rows = (
            await db.execute(select(SmmClipJobModel).where(SmmClipJobModel.status == "paused").order_by(SmmClipJobModel.id.asc()))
        ).scalars().all()
        for job in paused_rows:
            if budget <= 0:
                break
            code = (job.movie_code or "").strip()
            if code and code in used_codes:
                continue
            job.status = "generating"
            job.progress_pct = 0
            job.progress_stage = "Navbatga qaytarildi"
            if code:
                used_codes.add(code)
            resumed_paused += 1
            budget -= 1

    if budget > 0:
        used_movie_ids = select(SmmClipJobModel.media_id).where(
            SmmClipJobModel.media_type == "movie", SmmClipJobModel.media_id.isnot(None)
        )
        has_m_storage = exists(
            select(MovieTranslationModel.id).where(
                MovieTranslationModel.movie_id == MovieModel.id,
                MovieTranslationModel.storage_channel_message_id.isnot(None),
            )
        )
        movies = (
            await db.execute(
                select(MovieModel)
                .where(
                    MovieModel.publish_status == "published",
                    or_(MovieModel.is_18_plus.is_(False), MovieModel.is_18_plus.is_(None)),
                    has_m_storage,
                    MovieModel.id.notin_(used_movie_ids),
                )
                .order_by(func.coalesce(MovieModel.release_year, 0).desc(), func.coalesce(MovieModel.imdb_rating, 0.0).desc(), MovieModel.id.desc())
                .limit(budget * 2)
            )
        ).scalars().all()
        for m in movies:
            if budget <= 0:
                break
            code = (getattr(m, "short_code", None) or m.code or "").strip()
            if not code or code in used_codes:
                continue
            ok, _ = is_media_smm_eligible(bool(getattr(m, "is_18_plus", False)), m.genres, m.title)
            if not ok:
                continue
            await enqueue_smm_clip_job(db=db, movie_code=code, title=m.title, media_id=m.id, media_type="movie")
            used_codes.add(code)
            movies_queued += 1
            budget -= 1

    if include_series and budget > 0:
        used_series_ids = (
            select(SeasonModel.series_id)
            .join(EpisodeModel, EpisodeModel.season_id == SeasonModel.id)
            .join(SmmClipJobModel, (SmmClipJobModel.media_type == "episode") & (SmmClipJobModel.media_id == EpisodeModel.id))
        )
        has_ep_storage = exists(
            select(EpisodeTranslationModel.id).where(
                EpisodeTranslationModel.episode_id == EpisodeModel.id,
                EpisodeTranslationModel.storage_channel_message_id.isnot(None),
            )
        )
        ser_rows = (
            await db.execute(
                select(SeriesModel)
                .where(
                    SeriesModel.publish_status == "published",
                    or_(SeriesModel.is_18_plus.is_(False), SeriesModel.is_18_plus.is_(None)),
                    SeriesModel.id.notin_(used_series_ids),
                )
                .order_by(func.coalesce(SeriesModel.release_year, 0).desc(), func.coalesce(SeriesModel.imdb_rating, 0.0).desc(), SeriesModel.id.desc())
                .limit(budget * 2)
            )
        ).scalars().all()
        for ser in ser_rows:
            if budget <= 0:
                break
            ok, _ = is_media_smm_eligible(bool(getattr(ser, "is_18_plus", False)), getattr(ser, "genres", None), ser.title)
            if not ok:
                continue
            first_ep = (
                await db.execute(
                    select(EpisodeModel, SeasonModel)
                    .join(SeasonModel, EpisodeModel.season_id == SeasonModel.id)
                    .where(SeasonModel.series_id == ser.id, has_ep_storage)
                    .order_by(SeasonModel.season_number.asc(), EpisodeModel.episode_number.asc())
                    .limit(1)
                )
            ).first()
            if not first_ep:
                continue
            ep, sn = first_ep
            ep_code = (getattr(ep, "short_code", None) or ep.code or "").strip()
            if not ep_code or ep_code in used_codes:
                continue
            ep_title = f"{ser.title} S{int(sn.season_number):02d}E{int(ep.episode_number):02d}"
            await enqueue_smm_clip_job(db=db, movie_code=ep_code, title=ep_title, media_id=ep.id, media_type="episode")
            used_codes.add(ep_code)
            series_queued += 1
            budget -= 1

    await db.flush()
    return {
        "movies_queued": movies_queued,
        "series_queued": series_queued,
        "resumed_paused": resumed_paused,
        "total_queued": movies_queued + series_queued + resumed_paused,
    }


async def assign_clip_number_if_missing(db: AsyncSession, job: SmmClipJobModel) -> int:
    """Assign sequential clip_number (MAX+1) only once a clip is ready, avoiding PK gaps."""
    existing_num = getattr(job, "clip_number", None)
    if existing_num and int(existing_num) > 0:
        return int(existing_num)
    max_num = (
        await db.execute(select(func.coalesce(func.max(SmmClipJobModel.clip_number), 0)))
    ).scalar() or 0
    next_num = int(max_num) + 1
    job.clip_number = next_num
    await db.flush()
    return next_num


async def enqueue_smm_clip_job(
    db: AsyncSession,
    movie_code: str,
    title: str,
    media_id: Optional[int] = None,
    media_type: str = "movie",
    start_sec: float = 0.0,
    clip_mode: str = "scene",
    hook_text: Optional[str] = None,
    duration_sec: Optional[float] = None,
) -> SmmClipJobModel:
    """Enqueue a clip generation job if an active job for movie_code does not already exist."""
    existing = (
        await db.execute(
            select(SmmClipJobModel).where(
                SmmClipJobModel.movie_code == movie_code,
                SmmClipJobModel.status.in_(("generating", "waiting_approval", "scheduled", "publishing")),
            )
        )
    ).scalar_one_or_none()
    if existing:
        return existing

    cfg = (await db.execute(select(SmmSettingsModel).where(SmmSettingsModel.id == 1))).scalar_one_or_none()
    duration = float(duration_sec) if duration_sec is not None else float(cfg.clip_duration_sec if cfg else 28.0)
    platforms = {p: {"enabled": True, "status": "pending", "post_id": None, "error": None} for p in (cfg.enabled_platforms if cfg else ["telegram"])}
    job = SmmClipJobModel(
        media_type=media_type, media_id=media_id, movie_code=movie_code,
        title=title, clip_mode=clip_mode, hook_text=hook_text,
        start_sec=start_sec, duration_sec=duration,
        status="generating", platforms_status=platforms,
    )
    db.add(job)
    await db.flush()
    await db.refresh(job)
    return job


async def maybe_enqueue_smm_for_movie(
    db: AsyncSession,
    movie_id: int,
    movie_code: str,
    title: str,
) -> Optional[SmmClipJobModel]:
    """Enqueue Cycle 2 SMM clip job behind SMM_AUTOPILOT_ENABLED guard without risking Cycle 1 commit."""
    flag = os.getenv("SMM_AUTOPILOT_ENABLED", "").strip().lower()
    if flag not in {"1", "true", "yes", "on"}:
        return None
    try:
        async with db.begin_nested():
            return await enqueue_smm_clip_job(
                db=db,
                movie_code=movie_code,
                title=title,
                media_id=movie_id,
                media_type="movie",
            )
    except Exception as exc:
        logger.warning("SMM enqueue skipped for movie #%s (%s): %s", movie_code, movie_id, exc)
        return None


async def _resolve_job_media(
    db: AsyncSession,
    job: SmmClipJobModel,
) -> tuple[str, Optional[float], Optional[str], Optional[int]]:
    """Resolve (display_code, imdb_rating, genres, storage_msg_id) for movie or episode jobs."""
    if job.media_type == "episode":
        ep_filter = (
            EpisodeModel.id == job.media_id
            if job.media_id
            else or_(EpisodeModel.short_code == job.movie_code, EpisodeModel.code == job.movie_code)
        )
        ep = (await db.execute(select(EpisodeModel).where(ep_filter))).scalars().first()
        series = None
        trans = None
        if ep:
            season = (await db.execute(select(SeasonModel).where(SeasonModel.id == ep.season_id))).scalar_one_or_none()
            if season:
                series = (await db.execute(select(SeriesModel).where(SeriesModel.id == season.series_id))).scalar_one_or_none()
            trans = (
                await db.execute(
                    select(EpisodeTranslationModel).where(
                        EpisodeTranslationModel.episode_id == ep.id,
                        EpisodeTranslationModel.storage_channel_message_id.isnot(None),
                    )
                )
            ).scalars().first()
        display_code = (getattr(ep, "short_code", None) if ep else None) or (getattr(ep, "code", None) if ep else None) or job.movie_code
        return (
            display_code,
            getattr(series, "imdb_rating", None) if series else None,
            getattr(series, "genres", None) if series else None,
            trans.storage_channel_message_id if trans else None,
        )

    m_filter = (
        MovieModel.id == job.media_id
        if job.media_id
        else or_(MovieModel.short_code == job.movie_code, MovieModel.code == job.movie_code)
    )
    movie = (await db.execute(select(MovieModel).where(m_filter))).scalars().first()
    trans = None
    if movie:
        trans = (
            await db.execute(
                select(MovieTranslationModel).where(
                    MovieTranslationModel.movie_id == movie.id,
                    MovieTranslationModel.storage_channel_message_id.isnot(None),
                )
            )
        ).scalars().first()
    display_code = getattr(movie, "short_code", None) or job.movie_code
    return (
        display_code,
        getattr(movie, "imdb_rating", None) if movie else None,
        getattr(movie, "genres", None) if movie else None,
        trans.storage_channel_message_id if trans else None,
    )


async def _resolve_scene_meta(db: AsyncSession, job: SmmClipJobModel) -> dict[str, Any]:
    """Resolve optional TMDb/episode metadata for SRT iconic-scene lookup."""
    if job.media_type == "episode":
        ep_filter = EpisodeModel.id == job.media_id if job.media_id else or_(EpisodeModel.short_code == job.movie_code, EpisodeModel.code == job.movie_code)
        ep = (await db.execute(select(EpisodeModel).where(ep_filter))).scalars().first()
        if not ep:
            return {}
        season = (await db.execute(select(SeasonModel).where(SeasonModel.id == ep.season_id))).scalar_one_or_none()
        series = (await db.execute(select(SeriesModel).where(SeriesModel.id == season.series_id))).scalar_one_or_none() if season else None
        return {
            "tmdb_id": getattr(series, "tmdb_id", None) if series else None,
            "original_title": getattr(series, "title", None) if series else job.title,
            "display_title": (getattr(series, "title", None) or job.title) if series else job.title,
            "year": getattr(series, "release_year", None) if series else None,
            "content_type": "tv",
            "season_number": getattr(season, "season_number", None) if season else None,
            "episode_number": getattr(ep, "episode_number", None),
        }
    m_filter = MovieModel.id == job.media_id if job.media_id else or_(MovieModel.short_code == job.movie_code, MovieModel.code == job.movie_code)
    movie = (await db.execute(select(MovieModel).where(m_filter))).scalars().first()
    return {
        "tmdb_id": getattr(movie, "tmdb_id", None) if movie else None,
        "original_title": (getattr(movie, "original_title", None) or getattr(movie, "title", None) or job.title) if movie else job.title,
        "display_title": (getattr(movie, "title", None) or job.title) if movie else job.title,
        "year": getattr(movie, "release_year", None) if movie else None,
        "content_type": "movie",
    }


async def _ensure_localized_poster_url(
    db: AsyncSession,
    media: Any,
    content_type: str,
    code: Optional[str] = None,
    topic_chat_id: Optional[int | str] = None,
    topic_id: Optional[int] = None,
) -> Optional[str]:
    """Ensure media poster is Uzbek-localized in Telegram storage before rendering SMM clip cover."""
    if not media:
        return None
    current = (getattr(media, "poster_url", None) or "").strip()
    if "/api/v1/posters/tg/" in current:
        return current
    tmdb_id = getattr(media, "tmdb_id", None)
    if not tmdb_id and not current:
        return None
    try:
        from app.core.cache import delete_cache_pattern
        from app.infrastructure.external.poster_localizer import localize_poster_and_upload

        localized = await localize_poster_and_upload(
            title=str(getattr(media, "title", "") or ""),
            tmdb_id=tmdb_id,
            content_type=content_type,
            manual_poster_url=current or None,
            code=code,
            topic_chat_id=topic_chat_id,
            topic_id=topic_id,
        )
        if localized:
            media.poster_url = localized
            await db.flush()
            try:
                prefix = "cache:series:*" if content_type == "tv" else "cache:movies:*"
                await delete_cache_pattern(prefix)
                await delete_cache_pattern("cache:search:*")
            except Exception as cache_exc:
                logger.debug("Poster cache invalidation skipped: %s", cache_exc)
            return localized
    except Exception as exc:
        logger.warning("SMM poster cover auto-localization fallback for %s: %s", getattr(media, "title", ""), exc)
    return current or None


async def _resolve_media_poster_url(db: AsyncSession, job: SmmClipJobModel) -> Optional[str]:
    """Fetch (and localize if needed) poster_url for movie or parent series of an episode job."""
    if job.media_type == "episode":
        from sqlalchemy.orm import selectinload

        ep_filter = EpisodeModel.id == job.media_id if job.media_id else or_(EpisodeModel.short_code == job.movie_code, EpisodeModel.code == job.movie_code)
        ep = (await db.execute(select(EpisodeModel).where(ep_filter))).scalars().first()
        if not ep:
            return None
        season = (await db.execute(select(SeasonModel).where(SeasonModel.id == ep.season_id))).scalar_one_or_none()
        series = (
            (await db.execute(select(SeriesModel).options(selectinload(SeriesModel.source)).where(SeriesModel.id == season.series_id))).scalar_one_or_none()
            if season
            else None
        )
        src = getattr(series, "source", None) if series else None
        return await _ensure_localized_poster_url(
            db,
            series,
            content_type="tv",
            topic_chat_id=getattr(src, "chat_id", None) if src else None,
            topic_id=getattr(src, "topic_id", None) if src else None,
        )
    m_filter = MovieModel.id == job.media_id if job.media_id else or_(MovieModel.short_code == job.movie_code, MovieModel.code == job.movie_code)
    movie = (await db.execute(select(MovieModel).where(m_filter))).scalars().first()
    if not movie:
        return None
    return await _ensure_localized_poster_url(
        db,
        movie,
        content_type="movie",
        code=getattr(movie, "code", None),
        topic_chat_id=getattr(movie, "source_chat_id", None),
        topic_id=getattr(movie, "source_topic_id", None),
    )


async def _check_job_media_eligibility(db: AsyncSession, job: SmmClipJobModel) -> tuple[bool, Optional[str]]:
    """Verify backing movie/series is not flagged 18+ or adult-genre before render/publish."""
    is_adult = False
    genres: Optional[str] = None
    title: Optional[str] = job.title
    if job.media_type == "episode" and job.media_id:
        ep = (await db.execute(select(EpisodeModel).where(EpisodeModel.id == job.media_id))).scalars().first()
        if ep:
            season = (await db.execute(select(SeasonModel).where(SeasonModel.id == ep.season_id))).scalar_one_or_none()
            ser = (await db.execute(select(SeriesModel).where(SeriesModel.id == season.series_id))).scalar_one_or_none() if season else None
            if ser:
                is_adult = bool(getattr(ser, "is_18_plus", False))
                title = ser.title or title
    elif job.media_id or job.movie_code:
        m_filter = MovieModel.id == job.media_id if job.media_id else or_(MovieModel.short_code == job.movie_code, MovieModel.code == job.movie_code)
        movie = (await db.execute(select(MovieModel).where(m_filter))).scalars().first()
        if movie:
            is_adult = bool(getattr(movie, "is_18_plus", False))
            genres = movie.genres
            title = movie.title or title
    return is_media_smm_eligible(is_18_plus=is_adult, genres=genres, title=title)


async def _fetch_storage_message_safe(tg_client: Any, storage_chat_id: int | str, storage_msg_id: int) -> Any:
    """Fetch Storage message with 1 reconnect + retry when idle Telethon socket hits TL/network error."""
    last_exc: Optional[Exception] = None
    for attempt in range(3):
        try:
            msg = await tg_client.get_messages(storage_chat_id, ids=storage_msg_id)
            if msg is not None or attempt == 2:
                return msg
        except Exception as exc:
            last_exc = exc
            if attempt < 2 and hasattr(tg_client, "disconnect") and hasattr(tg_client, "connect"):
                try:
                    await tg_client.disconnect()
                except Exception:
                    pass
                try:
                    await asyncio.wait_for(tg_client.connect(), timeout=15.0)
                except Exception:
                    pass
        await asyncio.sleep(1.0 * (attempt + 1))
    if last_exc:
        raise last_exc
    return None


async def process_generating_job(
    db: AsyncSession,
    job: SmmClipJobModel,
    cfg: SmmSettingsModel,
    tg_client: Any,
    storage_chat_id: int | str,
    uploads_dir: str = "uploads/smm",
) -> SmmClipJobModel:
    """Fetch Storage video message, render 9:16 clip, and move job to waiting_approval/scheduled."""
    eligible, deny_reason = await _check_job_media_eligibility(db, job)
    if not eligible:
        job.status = "failed"
        job.progress_stage = f"Qoida filtri: {deny_reason}"[:64]
        await db.flush()
        return job
    display_code, imdb_rating, genres, storage_msg_id = await _resolve_job_media(db, job)
    if not storage_msg_id:
        job.status = "failed"
        await db.flush()
        return job

    bot_handle = cfg.bot_username or os.getenv("BOT_USERNAME", "@MediaPlusOfficialBot")
    out_file = os.path.join(uploads_dir, f"clip_{job.id}.mp4")

    prev_stage = (getattr(job, "progress_stage", None) or "").strip()
    attempt_prefix = "[2/2] " if prev_stage.startswith("[1/2]") else "[1/2] "

    async def _on_progress(pct: int, stage: str) -> None:
        job.progress_pct = pct
        clean_stage = stage[6:] if stage.startswith(("[1/2] ", "[2/2] ")) else stage
        job.progress_stage = f"{attempt_prefix}{clean_stage}"[:64]
        await db.flush()
        try:
            await db.commit()
        except Exception:
            pass

    try:
        await _on_progress(1, "Tayyorlanmoqda...")
        scene_meta = await _resolve_scene_meta(db, job) if job.start_sec <= 0 else {}
        poster_url = await _resolve_media_poster_url(db, job)
        storage_msg = await _fetch_storage_message_safe(tg_client, storage_chat_id, storage_msg_id)
        mode = (getattr(job, "clip_mode", "scene") or "scene").strip().lower()
        meta: Optional[dict[str, Any]] = None
        if mode in RUBRIC_MODES or mode == "facts":
            try:
                import tempfile
                m_row: Any = None
                if job.media_type == "episode" and job.media_id:
                    ep_r = (await db.execute(select(EpisodeModel).where(EpisodeModel.id == job.media_id))).scalar_one_or_none()
                    se_r = (await db.execute(select(SeasonModel).where(SeasonModel.id == ep_r.season_id))).scalar_one_or_none() if ep_r else None
                    m_row = (await db.execute(select(SeriesModel).where(SeriesModel.id == se_r.series_id))).scalar_one_or_none() if se_r else None
                elif job.media_id:
                    m_row = (await db.execute(select(MovieModel).where(MovieModel.id == job.media_id))).scalar_one_or_none()
                poster_b = await _fetch_poster_bytes(poster_url)
                backdrop_b = await _fetch_poster_bytes(getattr(m_row, "backdrop_url", None)) if m_row else None
                low_ram = os.getenv("SMM_HD_ENABLED", "").strip().lower() not in {"1", "true", "yes", "on"}
                await _on_progress(25, f"{mode.upper()} rubrika videosi tayyorlanmoqda...")
                with tempfile.TemporaryDirectory() as r_td:
                    chunk_p = os.path.join(r_td, "chunk.mp4")
                    _, full_dur = await download_sparse_clip_source(
                        tg_client, storage_msg, chunk_p,
                        target_ratio=0.35,
                        chunk_mb=int(os.getenv("SMM_RUBRIC_CHUNK_MB", "0")) or None,
                        clip_duration=90.0,
                    )
                    sparse_s = (full_dur * 0.35) if full_dur > 120.0 else None
                    meta = await create_rubric_smm_clip(
                        video_path=chunk_p,
                        output_path=out_file,
                        rubric="bilasizmi" if mode == "facts" else mode,
                        title=job.title,
                        year=getattr(m_row, "release_year", None) if m_row else None,
                        imdb_rating=imdb_rating,
                        movie_code=display_code,
                        description=getattr(m_row, "description", None) if m_row else None,
                        genres=genres,
                        poster_bytes=poster_b,
                        backdrop_bytes=backdrop_b,
                        low_ram=low_ram,
                        sample_start_sec=sparse_s,
                        sample_span_sec=80.0 if sparse_s is not None else None,
                    )
            except Exception as rubric_exc:
                logger.warning("Rubric render fallback to scene for job #%s (%s): %s: %s", job.id, mode, type(rubric_exc).__name__, rubric_exc)
                job.clip_mode = "scene"
                meta = None
        if meta is None:
            scene_kwargs = dict(scene_meta)
            scene_kwargs.setdefault("display_title", job.title)
            meta = await create_smart_smm_clip(
                client=tg_client, storage_msg=storage_msg, output_path=out_file,
                movie_code=display_code, imdb_rating=imdb_rating,
                duration_sec=job.duration_sec or cfg.clip_duration_sec,
                start_sec=job.start_sec if job.start_sec > 0 else None,
                copyright_shield=cfg.copyright_shield,
                bot_username=bot_handle,
                progress_cb=_on_progress,
                poster_url=poster_url,
                hook_text=getattr(job, "hook_text", None),
                genres=genres,
                **scene_kwargs,
            )
    except Exception as exc:
        logger.warning("SMM clip generation failed for job #%s (%s): %s", job.id, job.movie_code, exc)
        job.status = "failed"
        job.progress_stage = "Xatolik yuz berdi"
        await db.flush()
        await db.refresh(job)
        return job

    job.start_sec = float(meta.get("start_sec") or 0.0)
    job.duration_sec = float(meta.get("duration_sec") or job.duration_sec or cfg.clip_duration_sec or 28.0)
    job.hook_text = meta.get("hook_text") or getattr(job, "hook_text", None)
    job.clip_path = f"uploads/smm/clip_{job.id}.mp4"
    await assign_clip_number_if_missing(db, job)
    clip_num = job.clip_number or job.id
    if meta.get("ig_recommendable") is False:
        pstat = dict(job.platforms_status or {})
        if "instagram" in pstat and isinstance(pstat["instagram"], dict):
            pstat["instagram"] = {
                **pstat["instagram"],
                "status": "skipped",
                "error": "Instagram tavsiya qoidasi: zo'ravonlik/alkogol/tamaki/provokatsion kadr cheklandi",
            }
            job.platforms_status = pstat

    # Backup generated clip to Telegram Storage (prefer BOT_TOKEN since SMM userbot may be read-only member)
    if storage_chat_id and os.path.exists(out_file):
        try:
            bot_token = os.getenv("BOT_TOKEN", "").strip()
            cap_storage = f"🎬 SMM Clip #{clip_num} (#{display_code})"
            if bot_token:
                ok_up, msg_id_str, _ = await _post_telegram_video(
                    bot_token=bot_token,
                    chat_id=str(storage_chat_id),
                    video_path=out_file,
                    caption=cap_storage,
                )
                if ok_up and msg_id_str and msg_id_str.isdigit():
                    job.clip_storage_message_id = int(msg_id_str)
            if not job.clip_storage_message_id and tg_client and hasattr(tg_client, "send_file"):
                sent = await tg_client.send_file(
                    storage_chat_id,
                    out_file,
                    caption=cap_storage,
                    supports_streaming=True,
                )
                sent_id = getattr(sent, "id", None)
                if isinstance(sent_id, int) and sent_id > 0:
                    job.clip_storage_message_id = sent_id
        except Exception as exc:
            logger.warning("SMM clip storage backup skipped for job #%s: %s", job.id, exc)

    job.caption = job.caption or build_movie_caption(
        movie_code=display_code, imdb_rating=imdb_rating,
        genres=genres, bot_username=bot_handle,
        hook_text=getattr(job, "hook_text", None),
        media_type=getattr(job, "media_type", "movie") or "movie",
        clip_mode=getattr(job, "clip_mode", "scene") or "scene",
    )
    job.status = "scheduled" if cfg.mode == "FULL_AUTO" else "waiting_approval"
    job.progress_pct = 100
    job.progress_stage = "Nashr navbatida (Avto)" if cfg.mode == "FULL_AUTO" else "Tasdiq kutmoqda"
    await db.flush()
    await db.refresh(job)

    topic_chat = os.getenv("AUTO_TOPIC_CHAT_ID", "").strip()
    raw_clips_tid = os.getenv("SMM_CLIPS_TOPIC_ID", "10000").strip() or "10000"
    clips_tid = int(raw_clips_tid) if raw_clips_tid.lstrip("-").isdigit() else 10000
    topic_routed = bool(topic_chat) and clips_tid > 0 and os.getenv("SMM_ADMIN_DM_PREVIEWS", "").strip() != "1"

    try:
        await send_admin_smm_preview(
            job_id=job.id,
            clip_number=job.clip_number,
            title=job.title,
            movie_code=display_code,
            mode=cfg.mode,
            video_path=out_file,
            caption=job.caption or "",
            admin_telegram_id=getattr(cfg, "admin_telegram_id", None),
            start_sec=job.start_sec,
        )
    except Exception as exc:
        logger.warning("SMM admin Telegram preview skipped for job #%s: %s", job.id, exc)
    try:
        await send_smm_topic_clip(
            job_id=job.id,
            clip_number=job.clip_number,
            title=job.title,
            movie_code=display_code,
            video_path=out_file,
            caption=job.caption or "",
            start_sec=job.start_sec,
            clip_mode=getattr(job, "clip_mode", "scene") or "scene",
            mode=cfg.mode if topic_routed else None,
        )
    except Exception as exc:
        logger.warning("SMM topic clip delivery skipped for job #%s: %s", job.id, exc)
    return job


async def process_publish_job(
    db: AsyncSession,
    job: SmmClipJobModel,
    cfg: SmmSettingsModel,
    dispatcher: Optional[MultiPlatformDispatcher] = None,
    base_public_url: str = "",
    tg_client: Any = None,
    storage_chat_id: int | str = 0,
) -> SmmClipJobModel:
    """Publish rendered clip across enabled platforms and save per-platform results."""
    eligible, deny_reason = await _check_job_media_eligibility(db, job)
    if not eligible:
        job.status = "failed"
        job.progress_pct = 100
        job.progress_stage = f"Qoida filtri: {deny_reason}"[:64]
        await db.flush()
        await db.refresh(job)
        return job
    bot_handle = cfg.bot_username or os.getenv("BOT_USERNAME", "@MediaPlusOfficialBot")
    display_code, _, _, _ = await _resolve_job_media(db, job)

    target_path = (job.clip_path or f"uploads/smm/clip_{job.id}.mp4").strip()
    if not os.path.exists(target_path) and getattr(job, "clip_storage_message_id", None):
        if tg_client and storage_chat_id:
            try:
                os.makedirs(os.path.dirname(os.path.abspath(target_path)), exist_ok=True)
                msg = await tg_client.get_messages(storage_chat_id, ids=int(job.clip_storage_message_id))
                if msg and getattr(msg, "media", None):
                    tmp_path = f"{target_path}.tmp.{uuid.uuid4().hex}"
                    await tg_client.download_media(msg, file=tmp_path)
                    if os.path.exists(tmp_path) and os.path.getsize(tmp_path) > 0:
                        os.replace(tmp_path, target_path)
            except Exception as exc:
                logger.warning("SMM clip restore before publish failed for job #%s: %s", job.id, exc)
        if not os.path.exists(target_path):
            try:
                from app.api.v1.smm import _restore_clip_from_telegram

                await _restore_clip_from_telegram(target_path, int(job.clip_storage_message_id))
            except Exception as rest_exc:
                logger.warning("SMM fallback clip restore failed for job #%s: %s", job.id, rest_exc)

    if not dispatcher:
        dispatcher = MultiPlatformDispatcher()
        if cfg.telegram_channel_id:
            dispatcher.publishers["telegram"] = TelegramChannelPublisher(
                channel_id=cfg.telegram_channel_id, bot_username=bot_handle
            )

    video_url = f"{base_public_url.rstrip('/')}/api/v1/smm/jobs/{job.id}/video" if base_public_url and job.id else ""
    status_map = dict(job.platforms_status or {})
    pending_platforms = [
        p for p in (cfg.enabled_platforms or [])
        if status_map.get(p, {}).get("status") not in ("published", "skipped")
    ]
    if pending_platforms:
        forced_ig_only = bool((status_map.get("instagram") or {}).get("force_publish")) and pending_platforms == ["instagram"]
        eff_clip_mode = None if forced_ig_only else getattr(job, "clip_mode", None)
        results = await dispatcher.publish_all(
            video_path=target_path, caption=job.caption or "",
            movie_code=display_code, platforms=pending_platforms, video_url=video_url,
            bot_username=bot_handle, hook_text=getattr(job, "hook_text", None) or "",
            duration_sec=getattr(job, "duration_sec", None),
            clip_mode=eff_clip_mode,
            copyright_shield_applied=bool(cfg.copyright_shield),
        )
        pub_iso = datetime.now(timezone.utc).isoformat()
        for plat, res in results.items():
            prev_p = status_map.get(plat) if isinstance(status_map.get(plat), dict) else {}
            prev_retries = int(prev_p.get("retries") or 0)
            is_policy_skip = (not res.success) and any(
                k in str(res.error or "") for k in ("tavsiya qoidasi:", "Reels 90s dan oshsa", "watermark")
            )
            new_status = "published" if res.success else ("skipped" if is_policy_skip else "failed")
            status_map[plat] = {
                "enabled": True,
                "status": new_status,
                "post_id": res.post_id,
                "error": res.error,
                **({"published_at": pub_iso} if res.success else {}),
                **({"retries": prev_retries + (1 if prev_p.get("status") == "failed" else 0)} if new_status == "failed" else {}),
            }
            if not res.success and not is_policy_skip:
                await send_admin_alert(
                    f"pub_err:{plat}",
                    f"⚠️ <b>SMM Nashr Xatosi ({plat})</b>\n🎬 Job #{job.id} (#{display_code})\n❌ {res.error or 'Noma’lum xato'}\n\n<i>Token muddati tugagan bo‘lsa Render env dan yangilang.</i>",
                    admin_telegram_id=getattr(cfg, "admin_telegram_id", None),
                )

    any_ok = any(st.get("status") == "published" for st in status_map.values() if isinstance(st, dict))
    job.platforms_status = status_map
    job.status = "completed" if any_ok else "failed"
    job.progress_pct = 100
    job.progress_stage = "Nashr qilindi" if any_ok else "Nashrda xatolik"
    await db.flush()
    await db.refresh(job)
    all_done = all(
        (status_map.get(p) or {}).get("status") in ("published", "skipped")
        for p in (cfg.enabled_platforms or [])
    )
    if all_done and getattr(job, "clip_storage_message_id", None) and target_path and os.path.exists(target_path):
        try:
            os.remove(target_path)
        except OSError:
            pass
    return job


def _effective_publish_dt(job: SmmClipJobModel) -> Optional[datetime]:
    """Resolve real publish timestamp from platforms_status[*].published_at before falling back to scheduled_at/updated_at."""
    ps = job.platforms_status if isinstance(job.platforms_status, dict) else {}
    pub_dts: list[datetime] = []
    for v in ps.values():
        if isinstance(v, dict) and v.get("status") == "published" and v.get("published_at"):
            try:
                dt = datetime.fromisoformat(str(v["published_at"]).replace("Z", "+00:00"))
                pub_dts.append(dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc))
            except ValueError:
                pass
    if pub_dts:
        return max(pub_dts)
    ref = getattr(job, "scheduled_at", None) or getattr(job, "updated_at", None)
    if ref and ref.tzinfo is None:
        return ref.replace(tzinfo=timezone.utc)
    return ref


async def _fail_crashed_generating_jobs(db: AsyncSession, cfg: SmmSettingsModel) -> int:
    """Break infinite OOM/crash loops by failing generating jobs that already crashed on attempt 2."""
    stuck = (
        await db.execute(select(SmmClipJobModel).where(SmmClipJobModel.status == "generating"))
    ).scalars().all()
    failed_cnt = 0
    for j in stuck:
        st_txt = (getattr(j, "progress_stage", None) or "").strip()
        if st_txt.startswith("[2/2]"):
            j.status = "failed"
            j.progress_stage = "Render crash: 2 urinishda ham to'xtadi"
            failed_cnt += 1
            await send_admin_alert(
                f"smm_crash:{j.id}",
                f"🛑 <b>SMM Klip Render Crash (#{j.id})</b>\n🎬 {j.title} (#{j.movie_code})\n❌ 2 urinishda ham Render xotira/vaqt limitidan chiqdi va failed ga o'tkazildi.",
                admin_telegram_id=getattr(cfg, "admin_telegram_id", None),
            )
    if failed_cnt:
        await db.flush()
    return failed_cnt


async def _pick_partial_failed_retry_job(
    db: AsyncSession,
    cfg: SmmSettingsModel,
    since_utc: datetime,
) -> Optional[SmmClipJobModel]:
    """Find one recently completed job with a retryable failed platform (excluding policy skips)."""
    rows = (
        await db.execute(
            select(SmmClipJobModel)
            .where(
                SmmClipJobModel.status == "completed",
                or_(
                    SmmClipJobModel.created_at >= since_utc,
                    SmmClipJobModel.updated_at >= since_utc,
                ),
            )
            .order_by(SmmClipJobModel.id.desc())
            .limit(10)
        )
    ).scalars().all()
    enabled = set(cfg.enabled_platforms or [])
    for j in rows:
        ps = j.platforms_status if isinstance(j.platforms_status, dict) else {}
        if any(
            p in enabled
            and isinstance(ps.get(p), dict)
            and ps[p].get("status") == "failed"
            and int(ps[p].get("retries") or 0) < 2
            for p in ps
        ):
            return j
    return None


async def run_smm_worker_tick(
    db: AsyncSession,
    tg_client: Any = None,
    storage_chat_id: int | str = 0,
    base_public_url: str = "",
    now_local: Optional[datetime] = None,
) -> dict:
    """Execute one non-blocking SMM worker tick (recover crashes, publish due, generate 1 clip)."""
    cfg = (await db.execute(select(SmmSettingsModel).where(SmmSettingsModel.id == 1))).scalar_one_or_none()
    if not cfg:
        return {"generated": 0, "published": 0}

    await _fail_crashed_generating_jobs(db, cfg)

    now_local = now_local or datetime.now(TASHKENT_TZ)
    day_start_utc = now_local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    month_start_utc = now_local.replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    monthly_limit = max(1, int(os.getenv("SMM_MONTHLY_LIMIT", "90")))
    daily_limit = max(1, int(cfg.daily_limit or 3))

    completed_month = (
        await db.execute(
            select(SmmClipJobModel).where(
                SmmClipJobModel.status == "completed",
                SmmClipJobModel.updated_at >= month_start_utc,
            )
        )
    ).scalars().all()
    pub_dts = [dt for j in completed_month if (dt := _effective_publish_dt(j)) is not None]
    daily_cnt = sum(1 for dt in pub_dts if dt >= day_start_utc)
    monthly_cnt = sum(1 for dt in pub_dts if dt >= month_start_utc)
    last_pub = max(pub_dts) if pub_dts else None

    generated, published = 0, 0
    now_utc = datetime.now(timezone.utc)
    pub_job = (await db.execute(select(SmmClipJobModel).where(SmmClipJobModel.status == "publishing").order_by(SmmClipJobModel.id.asc()).limit(1))).scalar_one_or_none()
    if not pub_job:
        pub_job = (
            await db.execute(
                select(SmmClipJobModel)
                .where(
                    SmmClipJobModel.status == "scheduled",
                    SmmClipJobModel.scheduled_at.isnot(None),
                    SmmClipJobModel.scheduled_at <= now_utc,
                )
                .order_by(SmmClipJobModel.id.asc())
                .limit(1)
            )
        ).scalar_one_or_none()
    if pub_job:
        await process_publish_job(
            db,
            pub_job,
            cfg,
            base_public_url=base_public_url,
            tg_client=tg_client,
            storage_chat_id=storage_chat_id,
        )
        published = 1
        daily_cnt += 1
        monthly_cnt += 1
        last_pub = now_utc

    from scraper.catalog_worker import is_catalog_turbo_active, is_heavy_ai_paused

    turbo_active = await is_catalog_turbo_active(db=db) or await is_heavy_ai_paused(db=db)
    if not turbo_active:
        gen_job = (
            await db.execute(
                select(SmmClipJobModel)
                .where(SmmClipJobModel.status == "generating")
                .order_by(case((SmmClipJobModel.clip_mode != "scene", 0), else_=1), SmmClipJobModel.id.asc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if (
            (not gen_job or getattr(gen_job, "clip_mode", "scene") == "scene")
            and getattr(cfg, "auto_pick_from_catalog", False)
            and int(daily_cnt) < daily_limit
            and int(monthly_cnt) < monthly_limit
            and tg_client
            and storage_chat_id
        ):
            buffered = (
                await db.execute(
                    select(func.count())
                    .select_from(SmmClipJobModel)
                    .where(SmmClipJobModel.status.in_(("waiting_approval", "scheduled", "publishing")))
                )
            ).scalar() or 0
            day_created_cnt = (
                await db.execute(
                    select(func.count())
                    .select_from(SmmClipJobModel)
                    .where(
                        SmmClipJobModel.created_at >= day_start_utc,
                        SmmClipJobModel.status != "failed",
                    )
                )
            ).scalar() or 0
            if int(day_created_cnt) < daily_limit:
                need_prime_rubric = False
                if (int(buffered) > 0 or gen_job is not None) and (now_local.hour < 14 or now_local.hour >= 19):
                    existing_rubrics = list(
                        (
                            await db.execute(
                                select(SmmClipJobModel.clip_mode).where(
                                    SmmClipJobModel.clip_mode.in_(RUBRIC_MODES),
                                    or_(
                                        SmmClipJobModel.created_at >= day_start_utc,
                                        SmmClipJobModel.status.in_(("generating", "waiting_approval", "scheduled", "publishing")),
                                    ),
                                )
                            )
                        )
                        .scalars()
                        .all()
                    )
                    if select_daily_slot_mode(now_local, completed_today=existing_rubrics) in RUBRIC_MODES:
                        need_prime_rubric = True
                if (not gen_job and int(buffered) == 0) or need_prime_rubric:
                    picked = await auto_pick_catalog_movie(db, now_local=now_local, rubric_only=(int(buffered) > 0 or gen_job is not None) and need_prime_rubric)
                    if picked is not None:
                        gen_job = picked
        if gen_job and tg_client and storage_chat_id:
            from app.core.quota_budget import ensure_render_memory_headroom, get_render_media_lock, trim_process_memory

            async with get_render_media_lock():
                mem_ok, free_mb = ensure_render_memory_headroom()
                if not mem_ok:
                    logger.warning("SMM generation deferred (low RAM: %.1f MB free): job #%s", free_mb or 0.0, gen_job.id)
                    updated_gen = None
                else:
                    updated_gen = await process_generating_job(db, gen_job, cfg, tg_client, storage_chat_id)
            trim_process_memory()
            if updated_gen is not None and updated_gen.status != "failed":
                generated = 1

    if not pub_job and cfg.mode == "FULL_AUTO":
        if is_schedule_due(
            cfg.schedule_hours,
            now_local,
            last_pub,
            int(daily_cnt),
            daily_limit,
            monthly_count=int(monthly_cnt),
            monthly_limit=monthly_limit,
        ):
            sched_order = (
                (case((SmmClipJobModel.clip_mode != "scene", 0), else_=1), SmmClipJobModel.id.asc())
                if (now_local.hour < 14 or now_local.hour >= 19)
                else (SmmClipJobModel.id.asc(),)
            )
            pub_job = (await db.execute(select(SmmClipJobModel).where(SmmClipJobModel.status == "scheduled").order_by(*sched_order).limit(1))).scalar_one_or_none()
            if pub_job:
                await process_publish_job(
                    db,
                    pub_job,
                    cfg,
                    base_public_url=base_public_url,
                    tg_client=tg_client,
                    storage_chat_id=storage_chat_id,
                )
                published = 1

    if not pub_job and generated == 0:
        retry_job = await _pick_partial_failed_retry_job(db, cfg, day_start_utc - timedelta(days=2))
        if retry_job:
            await process_publish_job(
                db,
                retry_job,
                cfg,
                base_public_url=base_public_url,
                tg_client=tg_client,
                storage_chat_id=storage_chat_id,
            )
            published = 1

    if not turbo_active and generated == 0 and published == 0 and os.getenv("POSTER_BACKFILL_ENABLED", "1").strip().lower() in {"1", "true", "yes", "on"}:
        try:
            from app.api.v1.posters import backfill_one_unlocalized_poster

            bf_res = await backfill_one_unlocalized_poster(db)
            if bf_res.get("localized"):
                logger.info("Idle poster backfill localized: %s#%s", bf_res.get("media_type"), bf_res.get("media_id"))
        except Exception as bf_exc:
            logger.warning("Idle poster backfill skipped: %s", bf_exc)

    if os.getenv("CHANNEL_ANNOUNCE_ENABLED", "1").strip().lower() in {"1", "true", "yes", "on"}:
        try:
            from app.core.channel_announcer import flush_due_channel_announcements

            announced = await flush_due_channel_announcements(db)
            if announced:
                logger.info("Channel announcer sent %s premiere/ongoing post(s)", announced)
        except Exception as ann_exc:
            logger.warning("Channel announcer flush skipped: %s", ann_exc)
    if os.getenv("CHANNEL_DIGEST_ENABLED", "1").strip().lower() in {"1", "true", "yes", "on"}:
        try:
            from app.core.channel_digest import flush_due_channel_digest

            if await flush_due_channel_digest(db):
                logger.info("Channel digest batch post yuborildi")
        except Exception as dig_exc:
            logger.warning("Channel digest flush skipped: %s", dig_exc)
    return {"generated": generated, "published": published}


def resolve_smm_session_string() -> str:
    """Return dedicated SMM_TELEGRAM_STRING_SESSION; refuse shared scraper session unless explicitly allowed."""
    dedicated = os.getenv("SMM_TELEGRAM_STRING_SESSION", "").strip()
    if dedicated:
        return dedicated
    if os.getenv("SMM_ALLOW_SHARED_SESSION", "").strip().lower() in {"1", "true", "yes", "on"}:
        return os.getenv("TELEGRAM_STRING_SESSION", "").strip()
    return ""


async def run_channel_announcer_cycle(session_factory: Any = None) -> int:
    """Flush due channel premiere/ongoing announcements independently of SMM_AUTOPILOT_ENABLED."""
    if os.getenv("CHANNEL_ANNOUNCE_ENABLED", "1").strip().lower() not in {"1", "true", "yes", "on"}:
        return 0
    if session_factory is None:
        from app.infrastructure.db.session import async_session_factory
        session_factory = async_session_factory
    from app.core.channel_announcer import flush_due_channel_announcements

    async with session_factory() as db:
        sent = await flush_due_channel_announcements(db)
        if os.getenv("CHANNEL_DIGEST_ENABLED", "1").strip().lower() in {"1", "true", "yes", "on"}:
            try:
                from app.core.channel_digest import flush_due_channel_digest

                sent += await flush_due_channel_digest(db)
            except Exception as dig_exc:
                logger.warning("Standalone channel digest flush skipped: %s", dig_exc)
        await db.commit()
        return sent


async def run_smm_worker_cycle(
    tg_client: Any = None,
    session_factory: Any = None,
) -> dict:
    """Run one safe DB-committed SMM worker tick behind SMM_AUTOPILOT_ENABLED."""
    if os.getenv("SMM_AUTOPILOT_ENABLED", "").strip().lower() not in {"1", "true", "yes", "on"}:
        return {"generated": 0, "published": 0, "skipped": True}
    if session_factory is None:
        from app.infrastructure.db.session import async_session_factory
        session_factory = async_session_factory
    raw_chat = os.getenv("STORAGE_CHANNEL_ID", "0").strip()
    storage_chat_id: int | str = int(raw_chat) if raw_chat.lstrip("-").isdigit() else raw_chat
    base_public_url = os.getenv("PUBLIC_API_BASE_URL", "https://kinochi-project-alpha.onrender.com").strip()

    async with session_factory() as db:
        res = await run_smm_worker_tick(
            db, tg_client=tg_client, storage_chat_id=storage_chat_id, base_public_url=base_public_url
        )
        await db.commit()
        return res


def compute_worker_sleep_seconds(interval: int, last_result: Optional[dict]) -> int:
    """Short-circuit the 180s idle poll sleep to 10s when queued jobs are actively rendering or publishing."""
    if last_result and (int(last_result.get("generated") or 0) > 0 or int(last_result.get("published") or 0) > 0):
        return min(int(interval), 10)
    return int(interval)


async def supervised_run_smm_worker() -> None:
    """Long-running background supervisor for Cycle 2 SMM rendering and publishing."""
    interval = max(30, int(os.getenv("SMM_WORKER_INTERVAL_SEC", "180")))
    default_delay = "25" if (os.getenv("RENDER_EXTERNAL_URL") or os.getenv("RENDER")) else "0"
    startup_delay = max(0, int(os.getenv("SMM_STARTUP_DELAY_SEC", default_delay)))
    tg_client = None
    session_disabled = False
    _WORKER_STATE["running"] = True
    _WORKER_STATE["started_at"] = datetime.now(timezone.utc).isoformat()
    logger.info(
        "SMM worker started: enabled=%s has_smm_session=%s has_api_id=%s has_storage_id=%s interval=%ss startup_delay=%ss",
        os.getenv("SMM_AUTOPILOT_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"},
        bool(resolve_smm_session_string()),
        os.getenv("TELEGRAM_API_ID", "").strip().isdigit(),
        bool(os.getenv("STORAGE_CHANNEL_ID", "").strip()),
        interval,
        startup_delay,
    )
    if startup_delay > 0:
        await asyncio.sleep(startup_delay)

    while True:
        res: Optional[dict] = None
        try:
            _WORKER_STATE["last_tick_at"] = datetime.now(timezone.utc).isoformat()
            enabled = os.getenv("SMM_AUTOPILOT_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"}
            ann_on = os.getenv("CHANNEL_ANNOUNCE_ENABLED", "1").strip().lower() in {"1", "true", "yes", "on"}
            if enabled or ann_on:
                sess = "" if (session_disabled or not enabled) else resolve_smm_session_string()
                api_id = os.getenv("TELEGRAM_API_ID", "").strip()
                api_hash = os.getenv("TELEGRAM_API_HASH", "").strip()
                if sess and api_id.isdigit() and api_hash and tg_client is None:
                    try:
                        from telethon import TelegramClient
                        from telethon.sessions import StringSession

                        candidate = TelegramClient(StringSession(sess), int(api_id), api_hash)
                        await asyncio.wait_for(candidate.connect(), timeout=20.0)
                        tg_client = candidate
                    except (KeyboardInterrupt, asyncio.CancelledError):
                        raise
                    except Exception as tg_exc:
                        tg_client = None
                        if "AuthKeyDuplicated" in type(tg_exc).__name__ or "AuthKeyDuplicated" in str(tg_exc):
                            session_disabled = True
                            await send_admin_alert(
                                "smm_session_dead",
                                f"🚨 <b>SMM Telegram Sessiya Uzildi</b>\n❌ {type(tg_exc).__name__}: {tg_exc}\n\n<i>SMM_TELEGRAM_STRING_SESSION ni yangilab Render ga qo‘ying.</i>",
                            )
                        _WORKER_STATE["last_error"] = f"Telethon connect: {tg_exc}"
                        logger.warning("SMM Telethon connect error (publish still active): %s", tg_exc)
                if enabled:
                    res = await run_smm_worker_cycle(tg_client=tg_client)
                else:
                    sent_ann = await run_channel_announcer_cycle()
                    res = {"generated": 0, "published": 0, "announced": sent_ann}
                _WORKER_STATE["last_result"] = res
                _WORKER_STATE["last_error"] = None
                if res.get("generated") or res.get("published"):
                    logger.info("SMM worker cycle: %s", res)
        except (KeyboardInterrupt, asyncio.CancelledError):
            _WORKER_STATE["running"] = False
            if tg_client:
                try:
                    await tg_client.disconnect()
                except Exception:
                    pass
            raise
        except Exception as exc:
            if "AuthKeyDuplicated" in type(exc).__name__ or "AuthKeyDuplicated" in str(exc):
                session_disabled = True
                tg_client = None
                await send_admin_alert(
                    "smm_session_dead",
                    f"🚨 <b>SMM Telegram Sessiya Uzildi</b>\n❌ {exc}\n\n<i>SMM_TELEGRAM_STRING_SESSION ni yangilab Render ga qo‘ying.</i>",
                )
            else:
                await send_admin_alert("smm_worker_err", f"⚠️ <b>SMM Worker Xatosi</b>\n❌ {type(exc).__name__}: {exc}")
            _WORKER_STATE["last_error"] = str(exc)
            logger.warning("SMM worker tick error (API/Bot isolated): %s", exc)
        await asyncio.sleep(compute_worker_sleep_seconds(interval, res))
