"""Render-safe Forward-Only Catalog Autopilot Worker (Hybrid Architecture)."""
from __future__ import annotations

import asyncio
import inspect
import logging
import os
import re
import shutil
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select

from scraper.duplicate_checker import DuplicateChecker
from scraper.queue_manager import QueueManager
from scraper.telethon_moderator_pipeline import TelethonModeratorPipeline

logger = logging.getLogger(__name__)
FORWARD_ONLY_SOURCES: tuple[str, ...] = ("asilmedia", "anitoob")
NON_ANIME_SOURCES: tuple[str, ...] = ("asilmedia",)
KINOCHILAR_SOURCE = "kinochilar"
_TRASH_TITLE_RE = re.compile(
    r"\b(?:camrip|hdts|ts|telesync|treyler|trailer|tizer|teaser|anons|tez\s+kunda)\b",
    re.IGNORECASE,
)


def is_trash_ingest_title(title: str, description: str = "") -> bool:
    """Return True for trailers, CAMRip/TS rips, or announcements that waste donor quota."""
    return bool(_TRASH_TITLE_RE.search(f"{title or ''} {description or ''}"))
DEFAULT_CATALOG_TARGET_SHARES: dict[str, float] = {
    "movie": 0.35,
    "series": 0.25,
    "dorama": 0.15,
    "multfilm": 0.15,
    "anime": 0.10,
}
DEFAULT_CATALOG_INTERVAL_SEC = 300
DEFAULT_CATALOG_TURBO_INTERVAL_SEC = 60
TASHKENT_TZ = timezone(timedelta(hours=5))
_SOURCE_COOLDOWN_UNTIL: dict[str, float] = {}
_SOURCE_FAIL_STREAK: dict[str, int] = {}
_SCAN_PAGE_CURSOR: int = 1
_INLINE_YEAR_INDEX: int = 0
INLINE_CASCADE_YEARS: tuple[int, ...] = (2026, 2025, 2024, 2023)
SOFT_FAIL_STREAK_LIMIT = 4
SOFT_COOLDOWN_SECONDS = 900
_WORKER_STATE: dict[str, Any] = {
    "running": False,
    "started_at": None,
    "last_tick_at": None,
    "last_error": None,
    "last_result": None,
}


def _env_flag(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    return default if raw is None or not str(raw).strip() else str(raw).strip().lower() in {"1", "true", "yes", "on"}


def is_render_catalog_enabled() -> bool:
    """Return True when hybrid forward-only catalog autopilot is enabled."""
    explicit = os.getenv("RENDER_CATALOG_ENABLED")
    if explicit is not None and str(explicit).strip():
        return _env_flag("RENDER_CATALOG_ENABLED", False)
    return _env_flag("SCRAPER_ENABLED", False) and _env_flag("AUTO_CONTENT_ENABLED", False)


def _resolve_catalog_session_string() -> str:
    """Resolve dedicated catalog Telethon string session without reusing SMM session."""
    return (os.getenv("CATALOG_TELEGRAM_STRING_SESSION") or os.getenv("TELEGRAM_STRING_SESSION") or "").strip()


def is_render_kinochilar_enabled() -> bool:
    """Return True when cautious MTProto download/upload for kinochilar is enabled on Render."""
    return _env_flag("RENDER_KINOCHILAR_ENABLED", False)


def get_kinochilar_max_mb() -> float:
    """Per-file MB cap for Render kinochilar MTProto relay (clamped 100..900 MB)."""
    try:
        return float(max(100, min(900, int(os.getenv("KINOCHILAR_MAX_MB", "500") or "500"))))
    except ValueError:
        return 500.0


def get_kinochilar_daily_limit() -> int:
    """Daily published cap for Render kinochilar to protect outbound bandwidth (clamped 1..15)."""
    try:
        return max(1, min(15, int(os.getenv("KINOCHILAR_DAILY_LIMIT", "3") or "3")))
    except ValueError:
        return 3


def get_active_catalog_sources() -> tuple[str, ...]:
    """Return active catalog worker sources (forward-only + optional cautious kinochilar)."""
    if is_render_kinochilar_enabled():
        return FORWARD_ONLY_SOURCES + (KINOCHILAR_SOURCE,)
    return FORWARD_ONLY_SOURCES


def get_catalog_worker_state() -> dict[str, Any]:
    """Return non-secret Render forward-only catalog worker runtime diagnostics."""
    cat_sess = _resolve_catalog_session_string()
    smm_sess = os.getenv("SMM_TELEGRAM_STRING_SESSION", "").strip()
    return {
        "enabled": is_render_catalog_enabled(),
        "has_catalog_session": bool(cat_sess),
        "session_collision": bool(cat_sess and smm_sess and cat_sess == smm_sess),
        "has_api_creds": os.getenv("TELEGRAM_API_ID", "").strip().isdigit() and bool(os.getenv("TELEGRAM_API_HASH", "").strip()),
        "daily_limit": max(1, int(os.getenv("RENDER_CATALOG_DAILY_LIMIT", "50"))),
        "kinochilar_enabled": is_render_kinochilar_enabled(),
        "kinochilar_max_mb": get_kinochilar_max_mb(),
        "kinochilar_daily_limit": get_kinochilar_daily_limit(),
        **dict(_WORKER_STATE),
    }


def _build_telethon_client() -> Any:
    """Create an unconnected TelethonClient using the catalog StringSession."""
    from telethon import TelegramClient
    from telethon.sessions import StringSession

    return TelegramClient(
        StringSession(_resolve_catalog_session_string()),
        int(os.getenv("TELEGRAM_API_ID", "0").strip()),
        os.getenv("TELEGRAM_API_HASH", "").strip(),
    )


async def _count_today_source_published(source: str, session_factory: Any = None, db: Any = None) -> int:
    """Count ingest_items published today (Tashkent UTC+5) for a single source."""
    from app.infrastructure.db.models.ingest_item import IngestItemModel

    day_start_utc = datetime.now(TASHKENT_TZ).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    stmt = select(func.count(IngestItemModel.id)).where(
        IngestItemModel.status == "published",
        IngestItemModel.source == source,
        IngestItemModel.updated_at >= day_start_utc,
    )
    if db is not None:
        return int((await db.execute(stmt)).scalar() or 0)
    if session_factory is None:
        from app.infrastructure.db.session import async_session_factory
        session_factory = async_session_factory
    async with session_factory() as session:
        return int((await session.execute(stmt)).scalar() or 0)


async def _count_today_forward_published(session_factory: Any = None, db: Any = None) -> int:
    """Count ingest_items published today (Tashkent UTC+5) from forwardable sources."""
    from app.infrastructure.db.models.ingest_item import IngestItemModel

    day_start_utc = datetime.now(TASHKENT_TZ).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    stmt = select(func.count(IngestItemModel.id)).where(
        IngestItemModel.status == "published",
        IngestItemModel.source.in_(FORWARD_ONLY_SOURCES),
        IngestItemModel.updated_at >= day_start_utc,
    )
    if db is not None:
        return int((await db.execute(stmt)).scalar() or 0)
    if session_factory is None:
        from app.infrastructure.db.session import async_session_factory
        session_factory = async_session_factory
    async with session_factory() as session:
        return int((await session.execute(stmt)).scalar() or 0)


def get_catalog_focus_min_priority() -> int:
    """Minimum ingest priority for catalog worker (default 0 processes full queue by priority DESC)."""
    raw = os.getenv("CATALOG_FOCUS_MIN_PRIORITY", "0").strip()
    try:
        return max(0, int(raw))
    except ValueError:
        return 0


async def _has_focus_backlog(session: Any, min_priority: int) -> bool:
    """Return True when queued/in-progress items at or above min_priority remain."""
    from app.infrastructure.db.models.ingest_item import IngestItemModel

    stmt = select(IngestItemModel.id).where(IngestItemModel.status.in_(("queued", "in_progress")))
    if min_priority > 0:
        stmt = stmt.where(IngestItemModel.priority >= min_priority)
    return (await session.execute(stmt.limit(1))).scalar_one_or_none() is not None


async def is_heavy_ai_paused(session_factory: Any = None, db: Any = None) -> bool:
    """Pause heavy SMM FFmpeg & AI poster work while focus backlog exists (auto-reverts when done)."""
    raw = os.getenv("CATALOG_PAUSE_HEAVY_WORK", "auto").strip().lower()
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    min_prio = get_catalog_focus_min_priority()
    if not is_render_catalog_enabled() or min_prio <= 0:
        return False
    try:
        if db is not None:
            return await _has_focus_backlog(db, min_prio)
        if session_factory is None:
            from app.infrastructure.db.session import async_session_factory
            session_factory = async_session_factory
        async with session_factory() as session:
            return await _has_focus_backlog(session, min_prio)
    except Exception as exc:
        logger.debug("Heavy AI pause check skipped: %s", exc)
        return False


def get_catalog_turbo_mode_setting() -> str:
    """Return normalized turbo mode: 'on', 'off', or 'auto' (default)."""
    raw = os.getenv("CATALOG_TURBO_MODE", "auto").strip().lower()
    if raw in {"1", "true", "yes", "on"}:
        return "on"
    if raw in {"0", "false", "no", "off"}:
        return "off"
    return "auto"


async def is_catalog_turbo_active(session_factory: Any = None, db: Any = None) -> bool:
    """Return True when smart catalog turbo should prioritize ingest over heavy SMM/poster AI."""
    setting = get_catalog_turbo_mode_setting()
    if setting == "off":
        return False
    if setting == "on":
        return True
    if not is_render_catalog_enabled():
        return False

    daily_limit = max(1, int(os.getenv("RENDER_CATALOG_DAILY_LIMIT", "50")))
    try:
        async def _eval(session: Any) -> bool:
            from app.infrastructure.db.models.ingest_item import IngestItemModel

            await _hydrate_source_cooldowns_from_db_session(session)
            now_mono = time.monotonic()
            ready_sources = [s for s in NON_ANIME_SOURCES if _SOURCE_COOLDOWN_UNTIL.get(s, 0.0) <= now_mono]
            if not ready_sources:
                return False
            if await _count_today_forward_published(db=session) >= daily_limit:
                return False
            min_prio = get_catalog_focus_min_priority()
            stmt = select(IngestItemModel.id).where(
                IngestItemModel.source.in_(ready_sources),
                IngestItemModel.status.in_(("queued", "in_progress")),
            )
            if min_prio > 0:
                stmt = stmt.where(IngestItemModel.priority >= min_prio)
            has_ready = (await session.execute(stmt.limit(1))).scalar_one_or_none()
            return has_ready is not None

        if db is not None:
            return await _eval(db)
        if session_factory is None:
            from app.infrastructure.db.session import async_session_factory
            session_factory = async_session_factory
        async with session_factory() as session:
            return await _eval(session)
    except Exception as exc:
        logger.debug("Catalog turbo auto-check skipped: %s", exc)
        return False


def compute_media_type_priority(
    counts: dict[str, int],
    target_shares: dict[str, float] | None = None,
) -> list[str]:
    """Order catalog media types by relative deficit (1 - actual_share / target_share) first."""
    targets = target_shares or DEFAULT_CATALOG_TARGET_SHARES
    total = sum(max(0, int(counts.get(k, 0) or 0)) for k in targets)
    if total <= 0:
        return sorted(targets.keys(), key=lambda k: -targets[k])
    return sorted(
        targets.keys(),
        key=lambda k: (-((targets[k] - (max(0, int(counts.get(k, 0) or 0)) / total)) / max(targets[k], 1e-6)), -targets[k]),
    )


_FEED_PRIORITY_BOOST: dict[str, float] = {
    "trending_day": 50.0,
    "now_playing": 45.0,
    "tv_on_the_air": 45.0,
    "upcoming": 40.0,
    "trending_week": 30.0,
    "popular": 15.0,
    "top_rated": 10.0,
}


def compute_trend_balanced_priority(
    feed_name: str | None,
    media_type: str,
    counts: dict[str, int],
    *,
    anime_over_cap: bool = False,
    target_shares: dict[str, float] | None = None,
) -> float:
    """Combine TMDb feed freshness boost with catalog deficit score while honoring anime cap."""
    mtype = (media_type or "movie").strip().lower()
    if mtype == "anime" and anime_over_cap:
        return -100.0
    targets = target_shares or DEFAULT_CATALOG_TARGET_SHARES
    total = sum(max(0, int(counts.get(k, 0) or 0)) for k in targets)
    tgt = targets.get(mtype, 0.10)
    deficit = 0.0 if total <= 0 else (tgt - (max(0, int(counts.get(mtype, 0) or 0)) / total)) / max(tgt, 1e-6)
    feed_boost = _FEED_PRIORITY_BOOST.get((feed_name or "").strip().lower(), 5.0)
    return round(feed_boost + (deficit * 20.0), 2)


async def _count_published_by_media_type(session_factory: Any) -> dict[str, int]:
    """Return live published counts per balanced bucket (fail-open to {} on mock/DB error)."""
    try:
        from app.infrastructure.db.query_filters import count_published_media_breakdown

        async with session_factory() as session:
            return await count_published_media_breakdown(session)
    except Exception:
        return {}


async def _fetch_category_bundle(fetch_fn: Any, urls: tuple[str, ...], per_cat_limit: int = 15) -> list[Any]:
    """Fetch multiple category feeds concurrently and deduplicate string source_ids."""
    results = await asyncio.gather(*(fetch_fn(u) for u in urls), return_exceptions=True)
    merged: list[Any] = []
    seen_ids: set[str] = set()
    for res in results:
        if isinstance(res, Exception) or not res:
            continue
        cat_kept = 0
        for it in res:
            sid = getattr(it, "source_id", None)
            if isinstance(sid, str) and sid:
                if sid in seen_ids:
                    continue
                seen_ids.add(sid)
            merged.append(it)
            cat_kept += 1
            if cat_kept >= per_cat_limit:
                break
    return merged


async def _refresh_forward_queues_if_empty(qm: QueueManager) -> int:
    """Scan forward-only feeds using a rolling 1..25 page cursor (uzmovi site disabled by default)."""
    global _SCAN_PAGE_CURSOR
    import aiohttp
    from scraper.anitoob_parser import parse_anitoob_page_async
    from scraper.site_parser import parse_asilmedia_page_async, parse_uzmovi_page_async

    uz_site_enabled = _env_flag("UZMOVI_SITE_SCAN_ENABLED", False)
    max_pages = max(5, int(os.getenv("CATALOG_SCAN_MAX_PAGES", "25") or "25"))
    start_page = _SCAN_PAGE_CURSOR if 1 <= _SCAN_PAGE_CURSOR <= max_pages else 1
    page_order = list(range(start_page, min(start_page + 8, max_pages + 1)))
    if 1 not in page_order:
        page_order.insert(0, 1)

    added_total = 0
    last_scanned_page = start_page
    async with aiohttp.ClientSession() as session:
        for page in page_order:
            last_scanned_page = page
            suf = "" if page == 1 else f"page/{page}/"
            uz_suf = "" if page == 1 else f"/page/{page}/"
            asil_urls = (
                f"https://asilmedia.org/films/tarjima_kinolar/{suf}",
                f"https://asilmedia.org/films/serial/{suf}",
                f"https://asilmedia.org/films/multfilmlar_multiklar/{suf}",
            )
            sources_cfg: list[tuple[str, Any]] = [
                ("asilmedia", lambda urls=asil_urls: _fetch_category_bundle(lambda u: parse_asilmedia_page_async(session, u), urls)),
                ("anitoob", lambda p=page: parse_anitoob_page_async(session, page=p)),
            ]
            if uz_site_enabled:
                uz_urls = (
                    f"https://uzmovi.net/tarjima-kinolarri{uz_suf}",
                    f"https://uzmovi.net/serialar{uz_suf}",
                    f"https://uzmovi.net/drama{uz_suf}",
                    f"https://uzmovi.net/multfilmlari{uz_suf}",
                )
                sources_cfg.append(("uzmovi", lambda urls=uz_urls: _fetch_category_bundle(lambda u: parse_uzmovi_page_async(session, u), urls)))
            if is_render_kinochilar_enabled():
                from scraper.kinochilar_parser import parse_kinochilar_page_async

                k_url = f"https://kinochilar.com/tarjima-kinolar/{suf}"
                sources_cfg.append((KINOCHILAR_SOURCE, lambda u=k_url: parse_kinochilar_page_async(session, u)))

            for src, fetch_fn in sources_cfg:
                try:
                    items = await fetch_fn()
                    if items:
                        cap = 10 if src == KINOCHILAR_SOURCE else 45
                        added_total += int(await qm.add_items_batch_async(items[:cap]))
                except Exception as exc:
                    logger.warning("Render catalog page-%s parse failed (%s): %s", page, src, exc)
            if added_total >= 12:
                break
    _SCAN_PAGE_CURSOR = (last_scanned_page % max_pages) + 1
    return added_total


def record_source_outcome(source: str | None, published: int) -> None:
    """Apply short per-source cooldown after consecutive non-flood failures; reset on publish."""
    src = (source or "").strip().lower()
    if not src:
        return
    if published > 0:
        _SOURCE_FAIL_STREAK[src] = 0
        return
    streak = _SOURCE_FAIL_STREAK.get(src, 0) + 1
    _SOURCE_FAIL_STREAK[src] = streak
    if streak >= SOFT_FAIL_STREAK_LIMIT:
        _SOURCE_COOLDOWN_UNTIL[src] = max(_SOURCE_COOLDOWN_UNTIL.get(src, 0.0), time.monotonic() + SOFT_COOLDOWN_SECONDS)
        _SOURCE_FAIL_STREAK[src] = 0
        logger.warning("Source %r reached %s consecutive failures; soft cooldown %ss.", src, streak, SOFT_COOLDOWN_SECONDS)


def _detect_inline_media_type(title: str, description: str) -> str:
    """Classify inline bot search result into movie, series, dorama, or multfilm."""
    text = f"{title or ''} {description or ''}".lower()
    if any(k in text for k in ("multfilm", "multik", "animats", "animation", "cartoon")):
        return "multfilm"
    if any(k in text for k in ("dorama", "korey", "xitoy", "k-drama")):
        return "dorama"
    if any(k in text for k in ("serial", "fasl", "mavsum", "qism", "season", "episode")):
        return "series"
    return "movie"


async def _hydrate_source_cooldowns_from_db_session(db: Any) -> None:
    """Restore active donor bot flood cooldowns from an open async DB session."""
    from app.infrastructure.db.models.ingest_item import IngestItemModel

    rows = (
        await db.execute(
            select(IngestItemModel)
            .where(
                IngestItemModel.source.in_(FORWARD_ONLY_SOURCES),
                IngestItemModel.status == "queued",
                IngestItemModel.reason.isnot(None),
            )
            .order_by(IngestItemModel.updated_at.desc())
            .limit(12)
        )
    ).scalars().all()
    now_utc = datetime.now(timezone.utc)
    now_mono = time.monotonic()
    for row in rows:
        src = getattr(row, "source", None)
        reason = getattr(row, "reason", None) or ""
        upd = getattr(row, "updated_at", None)
        if not src or not reason or not upd:
            continue
        flood_sec = _parse_flood_sleep_seconds(reason)
        if flood_sec is None:
            continue
        upd_utc = upd if upd.tzinfo else upd.replace(tzinfo=timezone.utc)
        remaining = flood_sec - (now_utc - upd_utc).total_seconds()
        if remaining > 0:
            _SOURCE_COOLDOWN_UNTIL[src] = max(_SOURCE_COOLDOWN_UNTIL.get(src, 0.0), now_mono + remaining)


async def _hydrate_source_cooldowns_from_db(session_factory: Any = None) -> None:
    """Restore active donor bot flood cooldowns from recent queued DB items across restarts."""
    if session_factory is None:
        from app.infrastructure.db.session import async_session_factory
        session_factory = async_session_factory
    try:
        async with session_factory() as db:
            await _hydrate_source_cooldowns_from_db_session(db)
    except Exception as exc:
        logger.debug("Source cooldown hydration skipped: %s", exc)
        return


async def resolve_active_cascade_year(
    session_factory: Any = None,
    sources: tuple[str, ...] = NON_ANIME_SOURCES,
) -> int | None:
    """Return highest queued year (e.g. 2026) so autopilot drains it before stepping down to 2025."""
    if session_factory is None:
        from app.infrastructure.db.session import async_session_factory
        session_factory = async_session_factory
    from app.application.ingest_service import IngestService

    years: list[int] = []
    async with session_factory() as db:
        svc = IngestService(db)
        for src in sources:
            yr = await svc.get_highest_queued_year(source=src)
            if yr is not None:
                years.append(yr)
    return max(years) if years else None


async def _claim_forward_item(
    qm: QueueManager,
    worker_id: str = "render_forward",
    prefer_idx: int | None = None,
    media_order: list[str] | None = None,
    allow_generic_fallback: bool = True,
    allow_anime_source: bool = True,
    min_priority: int = 0,
    allow_kinochilar: bool = False,
) -> Any:
    """Claim one queued item ordered by active newest year (2026->2025), single-video first, skipping cooled sources."""
    now_mono = time.monotonic()
    sources = FORWARD_ONLY_SOURCES + ((KINOCHILAR_SOURCE,) if allow_kinochilar else ())
    non_anime_all = NON_ANIME_SOURCES + ((KINOCHILAR_SOURCE,) if allow_kinochilar else ())
    offset = (datetime.now(TASHKENT_TZ).hour if prefer_idx is None else prefer_idx) % len(sources)
    ordered = sources[offset:] + sources[:offset]
    ready = [
        s for s in ordered
        if _SOURCE_COOLDOWN_UNTIL.get(s, 0.0) <= now_mono and (allow_anime_source or s in non_anime_all)
    ]
    if not ready:
        return None

    extra_kw = {"min_priority": int(min_priority)} if int(min_priority or 0) > 0 else {}
    if int(min_priority or 0) > 0:
        prio_srcs = [s for s in ready if s in non_anime_all] if not allow_generic_fallback else (
            [s for s in ready if s in non_anime_all] + [s for s in ready if s not in non_anime_all]
        )
        for src in prio_srcs:
            mt_kw = {"media_type": "movie"} if (src == KINOCHILAR_SOURCE and not _env_flag("KINOCHILAR_ALLOW_SERIES", False)) else {}
            item = await qm.claim_next_async(worker_id=worker_id, source=src, **extra_kw, **mt_kw)
            if item is not None:
                return item
        return None

    active_year: int | None = None
    non_anime_ready = [s for s in ready if s in non_anime_all]
    if non_anime_ready and callable(getattr(type(qm), "get_highest_queued_year_async", None)):
        yrs = [y for s in NON_ANIME_SOURCES if s in non_anime_ready and (y := await qm.get_highest_queued_year_async(source=s)) is not None]
        active_year = max(yrs) if yrs else None

    if media_order:
        # Within active year on @asilmediabot, claim single-file movies/multfilms before multi-episode series/doramas.
        single_first = [m for m in media_order if m in ("multfilm", "movie")]
        multi_later = [m for m in media_order if m in ("dorama", "series")]
        tail_other = [m for m in media_order if m not in ("multfilm", "movie", "dorama", "series")]
        ordered_types = single_first + multi_later + tail_other if active_year is not None else media_order
        allow_anime = media_order[0] == "anime"
        for mtype in ordered_types:
            if mtype == "anime" and not allow_anime:
                continue
            srcs = ready if mtype == "anime" else non_anime_ready
            for src in srcs:
                if src == KINOCHILAR_SOURCE and mtype != "movie" and not _env_flag("KINOCHILAR_ALLOW_SERIES", False):
                    continue
                claim_yr_kw = {"year": active_year} if (active_year is not None and src in NON_ANIME_SOURCES) else {}
                item = await qm.claim_next_async(worker_id=worker_id, source=src, media_type=mtype, **extra_kw, **claim_yr_kw)
                if item is not None:
                    return item

    if not allow_generic_fallback:
        return None
    fallback_srcs = list(ready) if (not media_order or media_order[0] == "anime") else (
        [s for s in ready if s in non_anime_all] + [s for s in ready if s not in non_anime_all]
    )
    for src in fallback_srcs:
        mt_kw = {"media_type": "movie"} if (src == KINOCHILAR_SOURCE and not _env_flag("KINOCHILAR_ALLOW_SERIES", False)) else {}
        item = await qm.claim_next_async(worker_id=worker_id, source=src, **extra_kw, **mt_kw)
        if item is not None:
            return item
    return None


def next_tick_sleep_seconds(
    res: dict[str, Any],
    interval: int = DEFAULT_CATALOG_INTERVAL_SEC,
    retry_delay: int = 60,
    consecutive_failures: int = 0,
    turbo_interval: int = DEFAULT_CATALOG_TURBO_INTERVAL_SEC,
) -> int:
    """Cool down only the flood-limited donor source and switch immediately if another source is ready."""
    if res.get("flood_wait"):
        flood_sec = int(res.get("flood_sleep_sec") or 1800)
        src = res.get("source")
        if src and not res.get("global_flood"):
            now_mono = time.monotonic()
            _SOURCE_COOLDOWN_UNTIL[src] = max(_SOURCE_COOLDOWN_UNTIL.get(src, 0.0), now_mono + flood_sec)
            ready = [s for s in FORWARD_ONLY_SOURCES if _SOURCE_COOLDOWN_UNTIL.get(s, 0.0) <= now_mono]
            if ready:
                return retry_delay
            earliest = min(max(0.0, _SOURCE_COOLDOWN_UNTIL.get(s, now_mono) - now_mono) for s in FORWARD_ONLY_SOURCES)
            return max(retry_delay, int(earliest))
        return max(retry_delay, min(interval, flood_sec))
    if int(res.get("processed") or 0) == 1 and int(res.get("published") or 0) == 0:
        if consecutive_failures >= 4:
            return min(interval, retry_delay * 10)
        return retry_delay
    if res.get("turbo") and int(res.get("published") or 0) > 0:
        return min(int(interval), max(30, int(turbo_interval)))
    return interval


def _parse_flood_sleep_seconds(err_text: str) -> int | None:
    """Return cooldown seconds (>= 300) when error indicates donor bot flood limit, else None."""
    low = (err_text or "").lower()
    if not any(tok in low for tok in ("flood", "daqiqa kutilishi", "soat kutilishi", "chegaraga yetdingiz")):
        return None
    m_hour = re.search(r"(\d+)\s*(?:soat|hour)", low)
    if m_hour:
        return min(64800, max(300, int(m_hour.group(1)) * 3600 + 60))
    m_min = re.search(r"(\d+)\s*(?:daqiqa|minut|\bmin\b)", low)
    if m_min:
        return min(64800, max(300, int(m_min.group(1)) * 60 + 60))
    m_sec = re.search(r"(\d+)\s*(?:sekund|sec|s\b)", low)
    if m_sec:
        return min(3600, max(300, int(m_sec.group(1)) + 60))
    return 1800


async def _handle_unpublished_outcome(qm: Any, item: Any, exc_text: str = "") -> dict[str, Any]:
    """Re-queue item on donor bot flood wait so queued movies are preserved across cooldowns."""
    err_text = exc_text
    if not err_text and hasattr(qm, "get_item_async"):
        raw_res = qm.get_item_async(item.id)
        refreshed = await raw_res if inspect.isawaitable(raw_res) else raw_res
        if refreshed is not None:
            cand_err = getattr(refreshed, "error_message", None) or getattr(refreshed, "reason", None)
            if isinstance(cand_err, str):
                err_text = cand_err
    flood_sec = _parse_flood_sleep_seconds(err_text)
    if flood_sec is not None:
        await qm.update_status_async(item.id, "queued", error_message=err_text[:400])
        return {
            "processed": 1,
            "published": 0,
            "flood_wait": True,
            "global_flood": ("wait of" in err_text.lower() or "floodwait" in err_text.lower()),
            "flood_sleep_sec": flood_sec,
            "source": getattr(item, "source", None),
            "item_id": str(getattr(item, "id", "")),
            "error": err_text,
        }
    return {
        "processed": 1,
        "published": 0,
        "source": getattr(item, "source", None),
        "item_id": str(getattr(item, "id", "")),
    }


async def run_catalog_worker_tick(session_factory: Any = None, prefer_idx: int | None = None) -> dict[str, Any]:
    """Run one Render-safe forward-only catalog tick (at most 1 item, copy_only=True)."""
    if not is_render_catalog_enabled():
        return {"processed": 0, "skipped": "disabled"}

    cat_sess = _resolve_catalog_session_string()
    if not cat_sess:
        return {"processed": 0, "skipped": "no_session"}
    smm_sess = os.getenv("SMM_TELEGRAM_STRING_SESSION", "").strip()
    if smm_sess and cat_sess == smm_sess:
        logger.error("Catalog session matches SMM_TELEGRAM_STRING_SESSION; refusing start.")
        return {"processed": 0, "skipped": "session_collision"}
    if not os.getenv("TELEGRAM_API_ID", "").strip().isdigit() or not os.getenv("TELEGRAM_API_HASH", "").strip():
        return {"processed": 0, "skipped": "missing_api_creds"}

    daily_limit = max(1, int(os.getenv("RENDER_CATALOG_DAILY_LIMIT", "50")))
    published_today = await _count_today_forward_published(session_factory=session_factory)
    if published_today >= daily_limit:
        return {"processed": 0, "skipped": "daily_limit", "published_today": published_today, "daily_limit": daily_limit}

    qm_factory = session_factory
    if qm_factory is None:
        from app.infrastructure.db.session import async_session_factory
        qm_factory = async_session_factory
    qm = QueueManager(session_factory=qm_factory)
    kino_enabled = is_render_kinochilar_enabled()
    active_sources = get_active_catalog_sources()
    await qm.recover_stale_in_progress_async(max_age_seconds=1800 if kino_enabled else 900)
    await _hydrate_source_cooldowns_from_db(qm_factory)
    allow_kino = False
    if kino_enabled:
        allow_kino = (await _count_today_source_published(KINOCHILAR_SOURCE, session_factory=qm_factory)) < get_kinochilar_daily_limit()
    counts = await _count_published_by_media_type(qm_factory)
    media_order = compute_media_type_priority(counts)
    total_pub = sum(max(0, int(v or 0)) for v in (counts or {}).values())
    anime_over_cap = total_pub >= 20 and (max(0, int(counts.get("anime", 0) or 0)) / total_pub) > (DEFAULT_CATALOG_TARGET_SHARES["anime"] * 1.5)
    min_priority = get_catalog_focus_min_priority()
    claim_kw = {"min_priority": min_priority} if min_priority > 0 else {}
    non_anime_order = [m for m in media_order if m != "anime"]
    item = await _claim_forward_item(qm, prefer_idx=prefer_idx, media_order=non_anime_order, allow_generic_fallback=False, allow_kinochilar=allow_kino, **claim_kw)
    if item is None:
        if min_priority <= 0:
            await _refresh_forward_queues_if_empty(qm)
        item = await _claim_forward_item(
            qm, prefer_idx=prefer_idx, media_order=media_order, allow_anime_source=(not anime_over_cap), allow_kinochilar=allow_kino, **claim_kw
        )
    if item is None:
        return {"processed": 0, "skipped": "empty_queue"}
    if getattr(item, "source", None) not in active_sources:
        await qm.update_status_async(item.id, "queued", error_message="Forward-only guard rejected non-forward source")
        return {"processed": 0, "skipped": "unsupported_source"}

    from app.core.quota_budget import ensure_render_memory_headroom, get_render_media_lock, trim_process_memory

    mem_ok, free_mb = ensure_render_memory_headroom()
    if not mem_ok:
        await qm.update_status_async(item.id, "queued", error_message=f"Deferred due to low container RAM ({free_mb:.1f} MB free)")
        return {"processed": 0, "skipped": "low_memory", "free_mb": free_mb}

    is_kino_item = getattr(item, "source", None) == KINOCHILAR_SOURCE
    if is_kino_item:
        min_disk_mb = max(650.0, get_kinochilar_max_mb() * 1.3)
        disk_free_mb = shutil.disk_usage(os.path.dirname(__file__)).free / (1024 * 1024)
        if disk_free_mb < min_disk_mb:
            await qm.update_status_async(item.id, "queued", error_message=f"Deferred due to low container disk ({disk_free_mb:.0f} MB free)")
            return {"processed": 0, "skipped": "low_disk", "free_mb": round(disk_free_mb, 1)}

    tg_client = _build_telethon_client()
    try:
        await tg_client.connect()
        if not await tg_client.is_user_authorized():
            await qm.update_status_async(item.id, "queued", error_message="Render catalog Telethon session unauthorized")
            return {"processed": 0, "skipped": "unauthorized"}

        dup_checker = DuplicateChecker()
        await dup_checker.refresh_cache()
        if is_kino_item:
            pipeline = TelethonModeratorPipeline(
                client=tg_client,
                duplicate_checker=dup_checker,
                copy_only=False,
                allow_local_download_max_mb=get_kinochilar_max_mb(),
                mtproto_connection_count=2,
            )
        else:
            pipeline = TelethonModeratorPipeline(client=tg_client, duplicate_checker=dup_checker, copy_only=True)
        async with get_render_media_lock():
            ok = await pipeline.run_item(item)
        src_name = getattr(item, "source", None)
        if not ok:
            outcome = await _handle_unpublished_outcome(qm, item)
            if not outcome.get("flood_wait"):
                record_source_outcome(src_name, published=0)
            return outcome
        record_source_outcome(src_name, published=1)
        turbo_on = await is_catalog_turbo_active(session_factory=qm_factory)
        return {"processed": 1, "published": 1, "source": src_name, "item_id": str(getattr(item, "id", "")), "turbo": turbo_on}
    except Exception as exc:
        logger.warning("Render catalog worker item failed (%s): %s", getattr(item, "id", "?"), exc)
        flood_res = await _handle_unpublished_outcome(qm, item, exc_text=str(exc))
        if flood_res.get("flood_wait"):
            return flood_res
        try:
            await qm.update_status_async(item.id, "failed", error_message=str(exc)[:400])
        except Exception:
            pass
        return {"processed": 0, "error": str(exc)}
    finally:
        try:
            await tg_client.disconnect()
        except Exception as disc_err:
            logger.debug("Catalog Telethon disconnect error: %s", disc_err)
        trim_process_memory()


async def _sync_inline_year_step(year: int | None = None, limit: int = 20) -> int:
    """Bot-first inline year cascade (2026 -> 2025 -> 2024 -> 2023) with DuplicateChecker & type detection."""
    global _INLINE_YEAR_INDEX
    session_str = _resolve_catalog_session_string()
    if not session_str:
        return 0
    from scraper.duplicate_checker import DuplicateChecker
    from scraper.queue_manager import QueueItem, QueueManager
    import hashlib

    api_id = int(os.getenv("TELEGRAM_API_ID") or os.getenv("API_ID") or "0")
    api_hash = os.getenv("TELEGRAM_API_HASH") or os.getenv("API_HASH") or ""
    if not api_id or not api_hash:
        return 0

    if year is None:
        target_year = INLINE_CASCADE_YEARS[_INLINE_YEAR_INDEX % len(INLINE_CASCADE_YEARS)]
        _INLINE_YEAR_INDEX = (_INLINE_YEAR_INDEX + 1) % len(INLINE_CASCADE_YEARS)
    else:
        target_year = int(year)

    tg_client = _build_telethon_client()
    await tg_client.connect()
    dup = DuplicateChecker()
    await dup.refresh_cache()
    qm = QueueManager()
    queued = 0
    bots = [("asilmediabot", "asilmedia", str(target_year))]
    try:
        for bot, source_name, query in bots:
            try:
                results = await tg_client.inline_query(bot, query)
            except Exception as e:
                logger.debug("Inline year sync error (%s): %s", bot, e)
                continue
            for r in (results or [])[:limit]:
                title = (getattr(r, "title", None) or "").strip()
                desc = (getattr(r, "description", None) or "").strip()
                if not title or is_trash_ingest_title(title, desc):
                    continue
                mtype = _detect_inline_media_type(title, desc)
                dup_res = await dup.check(title=title, year=target_year, media_type=mtype)
                if getattr(dup_res, "is_duplicate", False):
                    continue
                slug = hashlib.md5(f"{source_name}:{title}:{target_year}".encode("utf-8")).hexdigest()[:10]
                m_code = re.search(r"kodi?\s*:\s*(\d+)", f"{title} {desc}", re.IGNORECASE)
                item_id = f"{source_name}_{m_code.group(1)}" if m_code else f"{source_name}_inline_{target_year}_{slug}"
                await qm.add_item_async(QueueItem(
                    id=item_id,
                    source_id=item_id,
                    title=title,
                    year=target_year,
                    source=source_name,
                    media_type=mtype,
                    url=f"tg_inline://{bot}/{item_id}",
                    status="pending",
                    priority=max(5, target_year - 2010),
                ))
                queued += 1
    finally:
        try:
            await tg_client.disconnect()
        except Exception:
            pass
    if queued:
        logger.info("📥 Bot inline cascade (%s): %s ta yangi media navbatga qo'shildi.", target_year, queued)
    return queued


async def run_worker_cycle_step(
    state: dict[str, Any],
    *,
    interval: int = DEFAULT_CATALOG_INTERVAL_SEC,
    turbo_interval: int = DEFAULT_CATALOG_TURBO_INTERVAL_SEC,
    retry_delay: int = 60,
    now_mono: float | None = None,
) -> float:
    """Execute one non-blocking cycle: respect catalog flood cooldown while keeping donor requests/auto responsive."""
    now = time.monotonic() if now_mono is None else float(now_mono)
    tick_idx = int(state.get("tick_idx", 0))
    consecutive_failures = int(state.get("consecutive_failures", 0))
    next_catalog_at = float(state.get("next_catalog_at", 0.0))
    next_donor_auto_at = float(state.get("next_donor_auto_at", 0.0))
    next_discovery_at = float(state.get("next_discovery_at", 0.0))

    if now >= next_catalog_at:
        inline_sync_on = _env_flag("INLINE_SYNC_ENABLED", get_catalog_focus_min_priority() <= 0)
        if inline_sync_on and tick_idx % 3 == 0:
            try:
                raw_yr = os.getenv("INLINE_SYNC_YEAR", "").strip()
                sync_yr = int(raw_yr) if raw_yr.isdigit() else await resolve_active_cascade_year()
                await asyncio.wait_for(_sync_inline_year_step(year=sync_yr, limit=15), timeout=30.0)
            except Exception as sync_err:
                logger.warning("Inline year sync skipped: %s", sync_err)
        res = await run_catalog_worker_tick(prefer_idx=tick_idx)
        state["tick_idx"] = tick_idx + 1
        _WORKER_STATE["last_tick_at"] = datetime.now(timezone.utc).isoformat()
        _WORKER_STATE["last_result"] = res
        _WORKER_STATE["last_error"] = None
        logger.info("Render catalog tick: %s", res)
        if int(res.get("processed") or 0) == 1 and int(res.get("published") or 0) == 0:
            consecutive_failures += 1
        else:
            consecutive_failures = 0
        state["consecutive_failures"] = consecutive_failures
        cat_sleep = next_tick_sleep_seconds(
            res,
            interval=interval,
            retry_delay=retry_delay,
            consecutive_failures=consecutive_failures,
            turbo_interval=turbo_interval,
        )
        next_catalog_at = now + cat_sleep
        state["next_catalog_at"] = next_catalog_at

    donor_auto_on = False
    if is_render_catalog_enabled():
        try:
            from scraper.telegram_channel_parser import (
                is_render_donor_auto_enabled,
                process_donor_channel_requests,
                run_donor_channels_tick,
            )

            await process_donor_channel_requests()
            donor_auto_on = is_render_donor_auto_enabled()
            if donor_auto_on and now >= next_donor_auto_at:
                donor_res = await run_donor_channels_tick(limit_per_channel=2)
                if int(donor_res.get("forwarded") or 0) > 0:
                    logger.info("📡 Donor channels forwarded: %s", donor_res)
                donor_interval = max(60, int(os.getenv("DONOR_AUTO_INTERVAL_SEC", "180")))
                next_donor_auto_at = now + donor_interval
                state["next_donor_auto_at"] = next_donor_auto_at
        except Exception as donor_err:
            logger.warning("Donor channel poll skipped: %s", donor_err)

        try:
            from scraper.tmdb_feed_planner import is_discovery_enabled, run_discovery_planner_tick

            if is_discovery_enabled() and now >= next_discovery_at:
                disc_res = await run_discovery_planner_tick()
                logger.info("🔭 TMDb discovery tick: %s", disc_res)
                disc_interval = max(300, int(os.getenv("DISCOVERY_INTERVAL_SEC", "1800")))
                next_discovery_at = now + disc_interval
                state["next_discovery_at"] = next_discovery_at
        except Exception as disc_err:
            logger.warning("TMDb discovery poll skipped: %s", disc_err)

    wait_catalog = max(1.0, next_catalog_at - now)
    if not is_render_catalog_enabled():
        return wait_catalog
    req_poll = float(max(10, int(os.getenv("DONOR_REQUEST_POLL_SEC", "20"))))
    if donor_auto_on:
        wait_donor = max(1.0, next_donor_auto_at - now)
        return min(req_poll, wait_catalog, wait_donor)
    return min(req_poll, wait_catalog)


async def supervised_run_catalog_worker() -> None:
    """Long-running background supervisor for Render forward-only catalog growth."""
    interval = max(120, int(os.getenv("CATALOG_WORKER_INTERVAL_SEC", str(DEFAULT_CATALOG_INTERVAL_SEC))))
    turbo_interval = max(30, int(os.getenv("CATALOG_TURBO_INTERVAL_SEC", str(DEFAULT_CATALOG_TURBO_INTERVAL_SEC))))
    retry_delay = max(15, int(os.getenv("CATALOG_RETRY_DELAY_SEC", "60")))
    default_delay = "50" if (os.getenv("RENDER_EXTERNAL_URL") or os.getenv("RENDER")) else "0"
    startup_delay = max(0, int(os.getenv("CATALOG_STARTUP_DELAY_SEC", default_delay)))
    _WORKER_STATE["running"] = True
    _WORKER_STATE["started_at"] = datetime.now(timezone.utc).isoformat()
    logger.info(
        "Render catalog worker started: enabled=%s has_session=%s interval=%ss startup_delay=%ss",
        is_render_catalog_enabled(),
        bool(_resolve_catalog_session_string()),
        interval,
        startup_delay,
    )
    if startup_delay:
        await asyncio.sleep(startup_delay)
    state: dict[str, Any] = {
        "tick_idx": 0,
        "consecutive_failures": 0,
        "next_catalog_at": 0.0,
        "next_donor_auto_at": 0.0,
        "next_discovery_at": 0.0,
    }
    while True:
        sleep_for = interval
        try:
            sleep_for = await run_worker_cycle_step(
                state, interval=interval, turbo_interval=turbo_interval, retry_delay=retry_delay
            )
        except Exception as exc:
            _WORKER_STATE["last_tick_at"] = datetime.now(timezone.utc).isoformat()
            _WORKER_STATE["last_error"] = str(exc)
            logger.exception("Render catalog worker tick failed: %s", exc)
            sleep_for = retry_delay
        await asyncio.sleep(sleep_for)