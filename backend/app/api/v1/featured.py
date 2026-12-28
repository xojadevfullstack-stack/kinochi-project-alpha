"""API v1 — Curated Hero Banners & Top 10 smart slot CRUD."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import delete, desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_admin, get_db_session
from app.core.cache import delete_cache_pattern, get_cache, set_cache
from app.core.curation import (
    MAX_SLOTS,
    VALID_CATEGORIES,
    VALID_SECTIONS,
    item_matches_category,
    resolve_featured_bundle,
    serialize_media_for_slot,
)
from app.infrastructure.db.models.featured_slot import FeaturedSlotModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import SeriesModel
from app.infrastructure.db.query_filters import (
    build_multilingual_title_conditions,
    published_only,
)

router = APIRouter(prefix="/featured", tags=["featured"])


class FeaturedSlotInput(BaseModel):
    position: int = Field(..., ge=1, le=MAX_SLOTS)
    media_type: Literal["movie", "series"]
    media_id: int = Field(..., ge=1)


class FeaturedSlotsSaveRequest(BaseModel):
    items: list[FeaturedSlotInput] = Field(default_factory=list, max_length=MAX_SLOTS)


class QuickPinRequest(BaseModel):
    section: str
    category: str = "all"
    media_type: Literal["movie", "series"]
    media_id: int = Field(..., ge=1)
    position: int = Field(1, ge=1, le=MAX_SLOTS)


def _validate_section_category(section: str, category: str) -> tuple[str, str]:
    sec = section.strip().lower()
    cat = category.strip().lower()
    if sec not in VALID_SECTIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Noto'g'ri bo'lim: '{section}'. Ruxsat etilgan: {', '.join(VALID_SECTIONS)}.",
        )
    if cat not in VALID_CATEGORIES:
        raise HTTPException(status_code=400, detail=f"Noto'g'ri kategoriya: '{category}'.")
    return sec, cat


async def _invalidate_featured_caches() -> None:
    await delete_cache_pattern("cache:featured:*")
    await delete_cache_pattern("cache:pages:*")
    await delete_cache_pattern("cache:search:popular:*")


@router.get("/resolved")
async def get_resolved_featured(
    include_adult: bool = Query(True),
    session: AsyncSession = Depends(get_db_session),
):
    """Return smartly merged Hero & Top 10 slots across all 6 categories."""
    cache_key = f"cache:featured:resolved:{include_adult}"
    cached = await get_cache(cache_key)
    if cached is not None:
        return cached
    bundle = await resolve_featured_bundle(
        session, include_adult=include_adult, publish_status="published"
    )
    await set_cache(cache_key, bundle, 60)
    return bundle


@router.get("/presets/popular")
async def get_popular_preset(
    category: str = Query("all"),
    limit: int = Query(MAX_SLOTS, ge=1, le=MAX_SLOTS),
    session: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """Build an actual Popular/Trending preset favoring current/recent releases (no old classics)."""
    from datetime import date
    from app.infrastructure.external.tmdb_client import TMDbClient

    cat = category.strip().lower()
    if cat not in VALID_CATEGORIES:
        cat = "all"

    current_year = date.today().year
    min_recent_year = current_year - 1

    tmdb = TMDbClient()
    trend_scores: dict[tuple[str, int], float] = {}
    try:
        for feed_name, boost in (
            ("trending_week", 2.0),
            ("trending_day", 1.8),
            ("now_playing", 1.5),
            ("tv_on_the_air", 1.5),
        ):
            feed = await tmdb.get_feed(feed_name, page=1)
            for row in feed.get("results") or []:
                tid = row.get("id")
                if not tid:
                    continue
                if feed_name == "tv_on_the_air":
                    mtype = "series"
                elif feed_name == "now_playing":
                    mtype = "movie"
                else:
                    mtype = "series" if row.get("media_type") == "tv" else "movie"
                score = float(row.get("popularity") or 0.0) * boost
                if score > trend_scores.get((mtype, int(tid)), 0.0):
                    trend_scores[(mtype, int(tid))] = score
        # Only use general popular list with lower weight so timeless classics don't outrank current hits
        for kind, mtype in (("movie", "movie"), ("tv", "series")):
            pop = await tmdb.list_popular(kind, page=1)
            for row in pop.get("results") or []:
                tid = row.get("id")
                if not tid:
                    continue
                score = float(row.get("popularity") or 0.0) * 0.8
                if score > trend_scores.get((mtype, int(tid)), 0.0):
                    trend_scores[(mtype, int(tid))] = score
    except Exception:
        trend_scores = {}

    m_stmt = published_only(
        select(MovieModel).options(selectinload(MovieModel.categories), selectinload(MovieModel.pages)),
        MovieModel,
    )
    s_stmt = published_only(
        select(SeriesModel).options(selectinload(SeriesModel.categories), selectinload(SeriesModel.pages)),
        SeriesModel,
    )
    all_items = [
        (serialize_media_for_slot(m, is_series=False), getattr(m, "tmdb_id", None))
        for m in (await session.execute(m_stmt)).scalars().all()
    ] + [
        (serialize_media_for_slot(s, is_series=True), getattr(s, "tmdb_id", None))
        for s in (await session.execute(s_stmt)).scalars().all()
    ]

    recent_matched: list[tuple[float, dict]] = []
    recent_fallback: list[tuple[tuple, dict]] = []
    older_matched: list[tuple[float, dict]] = []
    older_fallback: list[tuple[tuple, dict]] = []

    for serialized, tmdb_id in all_items:
        if cat != "all" and not item_matches_category(serialized, cat):
            continue
        mtype = "series" if serialized["is_series"] else "movie"
        rel_year = int(serialized.get("release_year") or 0)
        is_recent = rel_year >= min_recent_year
        t_score = trend_scores.get((mtype, int(tmdb_id)), 0.0) if tmdb_id else 0.0
        if t_score > 0.0 and rel_year >= current_year:
            t_score *= 1.35

        local_key = (
            int(serialized.get("release_year") or 0),
            int(serialized.get("search_count") or 0) * 3 + int(serialized.get("views_count") or 0),
            float(serialized.get("imdb_rating") or serialized.get("tmdb_rating") or 0.0),
            int(serialized.get("id") or 0),
        )
        if is_recent:
            if t_score > 0.0:
                recent_matched.append((t_score, serialized))
            else:
                recent_fallback.append((local_key, serialized))
        else:
            if t_score > 0.0:
                older_matched.append((t_score, serialized))
            else:
                older_fallback.append((local_key, serialized))

    recent_matched.sort(key=lambda x: x[0], reverse=True)
    recent_fallback.sort(key=lambda x: x[0], reverse=True)
    older_matched.sort(key=lambda x: x[0], reverse=True)
    older_fallback.sort(key=lambda x: x[0], reverse=True)

    ordered = (
        [x[1] for x in recent_matched]
        + [x[1] for x in recent_fallback]
        + [x[1] for x in older_matched]
        + [x[1] for x in older_fallback]
    )
    trimmed = ordered[:limit]
    return {"items": trimmed, "tmdb_matched_count": min(len(recent_matched), limit), "category": cat}


@router.get("/anticipated")
async def get_anticipated_premieres(
    limit: int = Query(12, ge=1, le=24),
    session: AsyncSession = Depends(get_db_session),
):
    """Return most anticipated upcoming global premieres cross-checked with local DB and requests."""
    from app.infrastructure.db.models.content_request import ContentRequestModel
    from app.infrastructure.external.tmdb_client import TMDB_IMAGE_BASE, TMDbClient

    cache_key = f"cache:featured:anticipated:{limit}"
    cached = await get_cache(cache_key)
    if cached is not None:
        return cached

    raw = await TMDbClient().get_anticipated_movies(limit=limit)
    tmdb_ids = [int(r["id"]) for r in raw if r.get("id")]

    movie_map: dict[int, tuple[int, str | None]] = {}
    req_map: dict[int, int] = {}
    if tmdb_ids:
        for r in (
            await session.execute(
                select(MovieModel.tmdb_id, MovieModel.id, MovieModel.short_code, MovieModel.code).where(
                    MovieModel.tmdb_id.in_(tmdb_ids),
                    MovieModel.publish_status == "published",
                )
            )
        ).all():
            if r.tmdb_id is not None:
                movie_map[int(r.tmdb_id)] = (r.id, r.short_code or r.code)

        for r in (
            await session.execute(
                select(ContentRequestModel.tmdb_id, ContentRequestModel.vote_count).where(
                    ContentRequestModel.tmdb_id.in_(tmdb_ids),
                    ContentRequestModel.media_type == "movie",
                )
            )
        ).all():
            if r.tmdb_id is not None:
                req_map[int(r.tmdb_id)] = int(r.vote_count or 1)

    items = []
    for r in raw:
        tid = int(r["id"])
        release_date = r.get("release_date") or None
        release_year = int(release_date[:4]) if release_date and len(release_date) >= 4 and release_date[:4].isdigit() else None
        poster_path = r.get("poster_path")
        lib_info = movie_map.get(tid)
        items.append(
            {
                "tmdb_id": tid,
                "title": r.get("title") or r.get("original_title") or "Noma'lum",
                "original_title": r.get("original_title"),
                "release_date": release_date,
                "release_year": release_year,
                "poster_url": f"{TMDB_IMAGE_BASE}{poster_path}" if poster_path else None,
                "overview": r.get("overview") or "",
                "popularity": round(float(r.get("popularity") or 0.0), 1),
                "vote_average": round(float(r.get("vote_average") or 0.0), 1),
                "in_library": lib_info is not None,
                "library_id": lib_info[0] if lib_info else None,
                "library_code": lib_info[1] if lib_info else None,
                "is_requested": tid in req_map,
                "request_count": req_map.get(tid, 0),
            }
        )

    payload = {"items": items, "total": len(items)}
    await set_cache(cache_key, payload, ttl_seconds=3600)
    return payload


@router.get("/{section}/{category}")
async def get_single_featured_section(
    section: str,
    category: str,
    include_adult: bool = Query(True),
    session: AsyncSession = Depends(get_db_session),
):
    """Return smartly merged slots for a single section/category (used by dedicated website pages)."""
    sec, cat = _validate_section_category(section, category)
    cache_key = f"cache:featured:resolved:{include_adult}"
    bundle = await get_cache(cache_key)
    if bundle is None:
        bundle = await resolve_featured_bundle(
            session, include_adult=include_adult, publish_status="published"
        )
        await set_cache(cache_key, bundle, 60)
    return {"section": sec, "category": cat, "items": bundle.get(sec, {}).get(cat, [])}


@router.get("/media-search")
async def search_media_for_featured(
    q: str = Query("", description="Qidiruv so'zi (bo'sh bo'lsa so'nggi/mashhur medialar)"),
    category: str = Query("all"),
    limit: int = Query(24, ge=1, le=60),
    session: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """Fast DB search across published movies and series for the live constructor picker."""
    cat = category.strip().lower()
    if cat not in VALID_CATEGORIES:
        cat = "all"
    clean_q = q.strip()
    fetch_limit = max(limit * 2, 40)

    m_stmt = (
        select(MovieModel)
        .options(selectinload(MovieModel.categories), selectinload(MovieModel.pages))
        .order_by(desc(MovieModel.release_year), MovieModel.imdb_rating.desc().nullslast(), desc(MovieModel.id))
        .limit(fetch_limit)
    )
    m_stmt = published_only(m_stmt, MovieModel)

    s_stmt = (
        select(SeriesModel)
        .options(selectinload(SeriesModel.categories), selectinload(SeriesModel.pages))
        .order_by(desc(SeriesModel.release_year), SeriesModel.imdb_rating.desc().nullslast(), desc(SeriesModel.id))
        .limit(fetch_limit)
    )
    s_stmt = published_only(s_stmt, SeriesModel)

    if clean_q:
        code_q = clean_q.lstrip("#").strip()
        m_conds = build_multilingual_title_conditions(MovieModel, clean_q)
        if code_q:
            m_conds.append(MovieModel.code.ilike(f"%{code_q}%"))
            m_conds.append(MovieModel.short_code == code_q)
            if code_q.isdigit() and len(code_q) <= 9:
                m_conds.append(MovieModel.id == int(code_q))
        m_stmt = m_stmt.where(or_(*m_conds))

        s_conds = build_multilingual_title_conditions(SeriesModel, clean_q)
        if code_q.isdigit() and len(code_q) <= 9:
            s_conds.append(SeriesModel.id == int(code_q))
        s_stmt = s_stmt.where(or_(*s_conds))

    movies = [
        serialize_media_for_slot(m, is_series=False)
        for m in (await session.execute(m_stmt)).scalars().all()
    ]
    series = [
        serialize_media_for_slot(s, is_series=True)
        for s in (await session.execute(s_stmt)).scalars().all()
    ]

    # Interleave movies and series so neither side starves the picker
    combined: list[dict] = []
    max_len = max(len(movies), len(series))
    for i in range(max_len):
        if i < len(movies):
            combined.append(movies[i])
        if i < len(series):
            combined.append(series[i])

    if cat != "all":
        filtered = [item for item in combined if item_matches_category(item, cat)]
        combined = filtered

    trimmed = combined[:limit]
    return {"items": trimmed, "total": len(trimmed)}


@router.post("/quick-pin")
async def quick_pin_featured_item(
    payload: QuickPinRequest,
    session: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """1-click pin or move a single published media item straight into a slot."""
    sec, cat = _validate_section_category(payload.section, payload.category)

    if payload.media_type == "movie":
        exists = await session.scalar(
            select(MovieModel.id).where(
                MovieModel.id == payload.media_id,
                MovieModel.publish_status == "published",
            )
        )
    else:
        exists = await session.scalar(
            select(SeriesModel.id).where(
                SeriesModel.id == payload.media_id,
                SeriesModel.publish_status == "published",
            )
        )
    if not exists:
        raise HTTPException(status_code=400, detail="Media topilmadi yoki hali nashr etilmagan.")

    # Clear either any old slot holding this media OR anything sitting at target position
    await session.execute(
        delete(FeaturedSlotModel).where(
            FeaturedSlotModel.section == sec,
            FeaturedSlotModel.category == cat,
            or_(
                FeaturedSlotModel.position == payload.position,
                (
                    (FeaturedSlotModel.media_type == payload.media_type)
                    & (FeaturedSlotModel.media_id == payload.media_id)
                ),
            ),
        )
    )
    await session.flush()

    session.add(
        FeaturedSlotModel(
            section=sec,
            category=cat,
            position=payload.position,
            media_type=payload.media_type,
            media_id=payload.media_id,
        )
    )
    await session.commit()
    await _invalidate_featured_caches()

    bundle = await resolve_featured_bundle(session, include_adult=True, publish_status="published")
    return {
        "success": True,
        "section": sec,
        "category": cat,
        "position": payload.position,
        "items": bundle[sec][cat],
    }


@router.put("/{section}/{category}")
async def save_featured_slots(
    section: str,
    category: str,
    payload: FeaturedSlotsSaveRequest,
    session: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """Atomically replace pinned slots for (section, category) and return merged result."""
    sec, cat = _validate_section_category(section, category)

    seen_positions: set[int] = set()
    seen_media: set[tuple[str, int]] = set()
    movie_ids: set[int] = set()
    series_ids: set[int] = set()

    for item in payload.items:
        if item.position in seen_positions:
            raise HTTPException(
                status_code=400,
                detail=f"#{item.position} o'rin bir necha marta berilgan.",
            )
        seen_positions.add(item.position)

        mkey = (item.media_type, item.media_id)
        if mkey in seen_media:
            raise HTTPException(
                status_code=400,
                detail="Bir xil media bir bo'limga ikki marta qo'shila olmaydi.",
            )
        seen_media.add(mkey)

        if item.media_type == "movie":
            movie_ids.add(item.media_id)
        else:
            series_ids.add(item.media_id)

    # Verify all referenced media exist and are published
    if movie_ids:
        found_movies = set(
            (
                await session.execute(
                    select(MovieModel.id).where(
                        MovieModel.id.in_(movie_ids),
                        MovieModel.publish_status == "published",
                    )
                )
            )
            .scalars()
            .all()
        )
        missing_m = movie_ids - found_movies
        if missing_m:
            raise HTTPException(
                status_code=400,
                detail=f"Tanlangan kino topilmadi yoki nashr etilmagan: {sorted(missing_m)}",
            )

    if series_ids:
        found_series = set(
            (
                await session.execute(
                    select(SeriesModel.id).where(
                        SeriesModel.id.in_(series_ids),
                        SeriesModel.publish_status == "published",
                    )
                )
            )
            .scalars()
            .all()
        )
        missing_s = series_ids - found_series
        if missing_s:
            raise HTTPException(
                status_code=400,
                detail=f"Tanlangan serial topilmadi yoki nashr etilmagan: {sorted(missing_s)}",
            )

    # Atomic replace within the same DB transaction
    await session.execute(
        delete(FeaturedSlotModel).where(
            FeaturedSlotModel.section == sec,
            FeaturedSlotModel.category == cat,
        )
    )
    await session.flush()

    for item in sorted(payload.items, key=lambda x: x.position):
        session.add(
            FeaturedSlotModel(
                section=sec,
                category=cat,
                position=item.position,
                media_type=item.media_type,
                media_id=item.media_id,
            )
        )

    await session.commit()
    await _invalidate_featured_caches()

    bundle = await resolve_featured_bundle(session, include_adult=True, publish_status="published")
    return {
        "success": True,
        "section": sec,
        "category": cat,
        "pinned_count": len(payload.items),
        "items": bundle[sec][cat],
    }


@router.delete("/{section}/{category}")
async def clear_featured_slots(
    section: str,
    category: str,
    session: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """Clear all pinned slots for (section, category), reverting cleanly to smart Auto."""
    sec, cat = _validate_section_category(section, category)
    await session.execute(
        delete(FeaturedSlotModel).where(
            FeaturedSlotModel.section == sec,
            FeaturedSlotModel.category == cat,
        )
    )
    await session.commit()
    await _invalidate_featured_caches()

    bundle = await resolve_featured_bundle(session, include_adult=True, publish_status="published")
    return {
        "success": True,
        "section": sec,
        "category": cat,
        "pinned_count": 0,
        "items": bundle[sec][cat],
    }
