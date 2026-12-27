"""Unified Autopilot Slice 1: TMDb feed discovery planner and retry cooldown helpers."""
from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select

from app.core.seed_config import is_tmdb_anime
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.seed_candidate import SeedCandidateModel
from app.infrastructure.db.models.series import SeriesModel
from app.infrastructure.external.tmdb_client import tmdb_client

logger = logging.getLogger(__name__)

TMDB_DISCOVERY_FEEDS: tuple[str, ...] = (
    "trending_day",
    "trending_week",
    "now_playing",
    "tv_on_the_air",
    "upcoming",
    "top_rated",
    "popular",
)
DEFAULT_NOT_FOUND_RETRY_DAYS = 7
EXCLUDED_TV_GENRE_IDS: frozenset[int] = frozenset({10763, 10766, 10767})  # News, Soap, Talk


def is_discovery_enabled() -> bool:
    """Return True when unified TMDb discovery feed polling is enabled via env."""
    raw = os.getenv("UNIFIED_DISCOVERY_ENABLED", "false")
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _infer_kind(feed: str, item: dict[str, Any]) -> str | None:
    mt = str(item.get("media_type") or "").strip().lower()
    if mt in {"movie", "tv"}:
        return mt
    if feed in {"tv_on_the_air"}:
        return "tv"
    if feed in {"now_playing", "upcoming"}:
        return "movie"
    return None


async def _fetch_feed_rows(feed: str, page: int) -> list[tuple[str, dict[str, Any]]]:
    if feed == "top_rated":
        m = (await tmdb_client.list_top_rated(kind="movie", page=page)).get("results") or []
        t = (await tmdb_client.list_top_rated(kind="tv", page=page)).get("results") or []
        return [("movie", r) for r in m] + [("tv", r) for r in t]
    if feed == "popular":
        m = (await tmdb_client.list_popular(kind="movie", page=page)).get("results") or []
        t = (await tmdb_client.list_popular(kind="tv", page=page)).get("results") or []
        return [("movie", r) for r in m] + [("tv", r) for r in t]
    rows = (await tmdb_client.get_feed(category=feed, page=page)).get("results") or []
    out: list[tuple[str, dict[str, Any]]] = []
    for r in rows:
        kind = _infer_kind(feed, r)
        if kind:
            out.append((kind, r))
    return out


async def harvest_tmdb_feeds(
    *,
    session_factory: Any = None,
    feeds: tuple[str, ...] = TMDB_DISCOVERY_FEEDS,
    pages_per_feed: int = 1,
) -> dict[str, int]:
    """Harvest TMDb feeds into seed_candidates with NO release_date cutoff (upcoming leaks allowed)."""
    if session_factory is None:
        from app.infrastructure.db.session import async_session_factory
        session_factory = async_session_factory

    stats = {"added": 0, "updated": 0, "skipped_adult": 0, "skipped_existing": 0, "skipped_noise": 0}
    async with session_factory() as db:
        movie_ids = {int(x) for x in (await db.execute(select(MovieModel.tmdb_id).where(MovieModel.tmdb_id.isnot(None)))).scalars().all()}
        series_ids = {int(x) for x in (await db.execute(select(SeriesModel.tmdb_id).where(SeriesModel.tmdb_id.isnot(None)))).scalars().all()}
        existing_rows = {
            (r.kind, int(r.tmdb_id)): r
            for r in (await db.execute(select(SeedCandidateModel))).scalars().all()
        }
        seen_in_run: set[tuple[str, int]] = set()

        for feed in feeds:
            for page in range(1, max(1, int(pages_per_feed)) + 1):
                try:
                    pairs = await _fetch_feed_rows(feed, page)
                except Exception as exc:
                    logger.warning("TMDb discovery feed '%s' page %s failed: %s", feed, page, exc)
                    continue
                for kind, item in pairs:
                    tmdb_id = item.get("id")
                    if not tmdb_id:
                        continue
                    tmdb_id_int = int(tmdb_id)
                    if item.get("adult"):
                        stats["skipped_adult"] += 1
                        continue
                    if kind == "tv" and EXCLUDED_TV_GENRE_IDS.intersection(int(g) for g in (item.get("genre_ids") or []) if str(g).isdigit()):
                        stats["skipped_noise"] += 1
                        continue
                    if (kind == "movie" and tmdb_id_int in movie_ids) or (kind == "tv" and tmdb_id_int in series_ids):
                        stats["skipped_existing"] += 1
                        continue
                    key = (kind, tmdb_id_int)
                    rel_date = (item.get("release_date") if kind == "movie" else item.get("first_air_date")) or None
                    year = int(rel_date[:4]) if rel_date and len(rel_date) >= 4 and rel_date[:4].isdigit() else None
                    cand = existing_rows.get(key)
                    if cand is not None:
                        meta = dict(cand.discovery_meta or {})
                        feed_list = list(meta.get("feeds") or [])
                        if feed not in feed_list:
                            feed_list.append(feed)
                        meta["feeds"] = feed_list
                        if rel_date:
                            meta["release_date"] = rel_date
                        cand.discovery_meta = meta
                        if not cand.source_feed:
                            cand.source_feed = feed
                        if key not in seen_in_run:
                            stats["updated"] += 1
                            seen_in_run.add(key)
                        continue
                    title_ru = item.get("title") if kind == "movie" else item.get("name")
                    orig_title = item.get("original_title") if kind == "movie" else item.get("original_name")
                    new_cand = SeedCandidateModel(
                        kind=kind,
                        tmdb_id=tmdb_id_int,
                        title_en=orig_title,
                        title_ru=title_ru,
                        original_title=orig_title,
                        release_year=year,
                        vote_average=round(float(item.get("vote_average") or 0.0), 1),
                        vote_count=int(item.get("vote_count") or 0),
                        popularity=float(item.get("popularity") or 0.0),
                        is_anime=is_tmdb_anime(item.get("genre_ids") or [], item.get("original_language")),
                        status="new",
                        source_feed=feed,
                        discovery_meta={"feeds": [feed], "release_date": rel_date, "media_type": kind},
                        matches={},
                        attempts=0,
                    )
                    db.add(new_cand)
                    existing_rows[key] = new_cand
                    seen_in_run.add(key)
                    stats["added"] += 1
        await db.commit()
    return stats


async def mark_candidate_retry_cooldown(
    db: Any,
    cand_id: int,
    *,
    days: int = DEFAULT_NOT_FOUND_RETRY_DAYS,
    reason: str | None = None,
) -> None:
    """Mark candidate not_found and schedule next retry cooldown without deleting it."""
    row = (await db.execute(select(SeedCandidateModel).where(SeedCandidateModel.id == cand_id))).scalar_one_or_none()
    if row is None:
        return
    now = datetime.now(timezone.utc)
    row.status = "not_found"
    row.attempts = int(row.attempts or 0) + 1
    row.last_searched_at = now
    row.next_retry_at = now + timedelta(days=max(1, int(days)))
    meta = dict(row.discovery_meta or {})
    if reason:
        meta["last_reason"] = str(reason)[:160]
    row.discovery_meta = meta


async def run_discovery_planner_tick(session_factory: Any = None) -> dict[str, Any]:
    """Safe wrapper for catalog_worker timer hook."""
    if not is_discovery_enabled():
        return {"skipped": "disabled"}
    pages = max(1, min(3, int(os.getenv("DISCOVERY_PAGES_PER_FEED", "1") or "1")))
    return await harvest_tmdb_feeds(session_factory=session_factory, pages_per_feed=pages)
