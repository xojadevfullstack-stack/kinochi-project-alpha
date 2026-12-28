"""Smart curation engine for Hero Banners and Top 10 slots.

Automatically operates across all three modes with zero UI mode switch:
- 0 pinned slots  -> pure smart Auto
- 1..9 pinned     -> smart Hybrid (pinned stay fixed, empty slots auto-filled deduped)
- 10 pinned       -> pure Manual
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.infrastructure.db.models.featured_slot import FeaturedSlotModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import SeriesModel
from app.infrastructure.db.query_filters import exclude_adult_media, published_only

VALID_SECTIONS: tuple[str, ...] = ("hero", "top10", "premieres", "popular_search")
VALID_CATEGORIES: tuple[str, ...] = ("all", "movie", "series", "anime", "dorama", "cartoon")
MAX_SLOTS = 10


def _media_key(item: dict[str, Any]) -> tuple[str, int]:
    media_type = "series" if item.get("is_series") else "movie"
    return (media_type, int(item["id"]))


def _matches_section_metadata(
    item: dict[str, Any],
    *,
    category_ids: tuple[int, ...],
    page_ids: tuple[int, ...],
    keywords: tuple[str, ...],
    include_title: bool = False,
) -> bool:
    for c in item.get("categories") or []:
        cid = int(c.get("id") or 0)
        cname = str(c.get("name") or "").lower()
        cslug = str(c.get("slug") or "").lower()
        if cid in category_ids or any(kw in cname or kw in cslug for kw in keywords):
            return True
    for p in item.get("pages") or []:
        pid = int(p.get("id") or 0)
        pslug = str(p.get("slug") or "").lower()
        if pid in page_ids or any(kw in pslug for kw in keywords):
            return True
    page_slug = str(item.get("page_slug") or "").lower()
    if any(kw in page_slug for kw in keywords):
        return True
    genres = str(item.get("genres") or "").lower()
    if any(kw in genres for kw in keywords):
        return True
    if include_title:
        title = str(item.get("title") or "").lower()
        if any(kw in title for kw in keywords):
            return True
    return False


def is_anime_item(item: dict[str, Any]) -> bool:
    return _matches_section_metadata(
        item, category_ids=(2,), page_ids=(1,), keywords=("anime",), include_title=True
    )


def is_dorama_item(item: dict[str, Any]) -> bool:
    if is_anime_item(item):
        return False
    return _matches_section_metadata(
        item, category_ids=(40,), page_ids=(5,), keywords=("dorama",)
    )


def is_cartoon_item(item: dict[str, Any]) -> bool:
    if is_anime_item(item):
        return False
    return _matches_section_metadata(
        item,
        category_ids=(22,),
        page_ids=(8,),
        keywords=("animatsiya", "multfilm", "cartoon"),
    )


def is_dedicated_paged_item(item: dict[str, Any]) -> bool:
    if is_anime_item(item) or is_dorama_item(item) or is_cartoon_item(item):
        return True
    pages = item.get("pages") or []
    return len(pages) > 0


def item_matches_category(item: dict[str, Any], category: str) -> bool:
    """Match the exact isolation logic used on the website."""
    if not category or category == "all":
        return True
    is_series_val = item.get("is_series")
    is_series = bool(is_series_val) if is_series_val is not None else (not item.get("code"))
    if category == "movie":
        return not is_series and not is_dedicated_paged_item(item)
    if category == "series":
        return is_series and not is_dedicated_paged_item(item)
    if category == "anime":
        return is_anime_item(item)
    if category == "dorama":
        return is_dorama_item(item)
    if category == "cartoon":
        return is_cartoon_item(item)
    return True


def merge_featured_slots(
    pinned_by_pos: dict[int, dict[str, Any]],
    auto_candidates: list[dict[str, Any]],
    limit: int = MAX_SLOTS,
) -> list[dict[str, Any]]:
    """Merge pinned slots with auto candidates without duplicates."""
    valid_pinned: dict[int, dict[str, Any]] = {}
    used_keys: set[tuple[str, int]] = set()

    for pos in sorted(pinned_by_pos.keys()):
        if not (1 <= pos <= limit):
            continue
        item = pinned_by_pos[pos]
        if not item:
            continue
        key = _media_key(item)
        if key in used_keys:
            continue
        used_keys.add(key)
        valid_pinned[pos] = item

    auto_iter = (
        cand
        for cand in auto_candidates
        if cand and _media_key(cand) not in used_keys
    )

    result: list[dict[str, Any]] = []
    for pos in range(1, limit + 1):
        if pos in valid_pinned:
            entry = dict(valid_pinned[pos])
            entry["slot_position"] = pos
            entry["slot_source"] = "manual"
            result.append(entry)
            continue
        nxt = None
        for cand in auto_iter:
            ckey = _media_key(cand)
            if ckey not in used_keys:
                used_keys.add(ckey)
                nxt = cand
                break
        if nxt is None:
            continue
        entry = dict(nxt)
        entry["slot_position"] = pos
        entry["slot_source"] = "auto"
        result.append(entry)

    return result


def serialize_media_for_slot(model: MovieModel | SeriesModel, *, is_series: bool) -> dict[str, Any]:
    """Serialize a MovieModel or SeriesModel into the compact website Hero/Top10 shape."""
    desc_text = getattr(model, "description", None)
    if isinstance(desc_text, str) and len(desc_text) > 220:
        desc_text = desc_text[:217].rstrip() + "..."
    created_at = getattr(model, "created_at", None)
    created_iso = created_at.isoformat() if isinstance(created_at, datetime) else created_at
    categories = [
        {"id": c.id, "name": c.name, "slug": getattr(c, "slug", None)}
        for c in (getattr(model, "categories", None) or [])
    ]
    pages = [
        {"id": p.id, "title": p.title, "slug": p.slug}
        for p in (getattr(model, "pages", None) or [])
    ]
    return {
        "id": model.id,
        "title": model.title,
        "description": desc_text,
        "poster_url": getattr(model, "poster_url", None),
        "code": None if is_series else getattr(model, "code", None),
        "short_code": None if is_series else getattr(model, "short_code", None),
        "is_series": is_series,
        "imdb_rating": getattr(model, "imdb_rating", None),
        "tmdb_rating": getattr(model, "tmdb_rating", None),
        "release_year": getattr(model, "release_year", None),
        "views_count": int(getattr(model, "view_count", 0) or 0),
        "search_count": int(getattr(model, "search_count", 0) or 0),
        "genres": getattr(model, "genres", None),
        "is_18_plus": bool(getattr(model, "is_18_plus", False)),
        "categories": categories,
        "pages": pages,
        "created_at": created_iso,
        "publish_status": getattr(model, "publish_status", None),
    }


def _hero_sort_key(item: dict[str, Any]) -> tuple[int, str, int]:
    year = int(item.get("release_year") or 0)
    created = str(item.get("created_at") or "")
    return (year, created, int(item.get("id") or 0))


def _top10_sort_key(item: dict[str, Any]) -> tuple[float, int]:
    rating = float(item.get("imdb_rating") or item.get("tmdb_rating") or 0.0)
    views = int(item.get("views_count") or 0)
    score = (rating * 10.0) + (5.0 if views > 0 else 0.0)
    return (score, int(item.get("id") or 0))


def _popular_search_sort_key(item: dict[str, Any]) -> tuple[int, int, float, int]:
    return (
        int(item.get("search_count") or 0),
        int(item.get("views_count") or 0),
        float(item.get("imdb_rating") or item.get("tmdb_rating") or 0.0),
        int(item.get("id") or 0),
    )


def _dedupe_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, int]] = set()
    out: list[dict[str, Any]] = []
    for item in items:
        if not item or item.get("id") is None:
            continue
        key = _media_key(item)
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


async def _load_pinned_media_map(
    session: AsyncSession,
    slots: list[FeaturedSlotModel],
    *,
    include_adult: bool,
    publish_status: str | None,
) -> dict[tuple[str, int], dict[str, Any]]:
    movie_ids = sorted({s.media_id for s in slots if s.media_type == "movie"})
    series_ids = sorted({s.media_id for s in slots if s.media_type == "series"})
    media_map: dict[tuple[str, int], dict[str, Any]] = {}

    if movie_ids:
        stmt = (
            select(MovieModel)
            .options(selectinload(MovieModel.categories), selectinload(MovieModel.pages))
            .where(MovieModel.id.in_(movie_ids))
        )
        if publish_status == "published":
            stmt = published_only(stmt, MovieModel)
        elif publish_status:
            stmt = stmt.where(MovieModel.publish_status == publish_status)
        if not include_adult:
            stmt = exclude_adult_media(stmt, MovieModel)
        for m in (await session.execute(stmt)).scalars().all():
            media_map[("movie", m.id)] = serialize_media_for_slot(m, is_series=False)

    if series_ids:
        stmt = (
            select(SeriesModel)
            .options(selectinload(SeriesModel.categories), selectinload(SeriesModel.pages))
            .where(SeriesModel.id.in_(series_ids))
        )
        if publish_status == "published":
            stmt = published_only(stmt, SeriesModel)
        elif publish_status:
            stmt = stmt.where(SeriesModel.publish_status == publish_status)
        if not include_adult:
            stmt = exclude_adult_media(stmt, SeriesModel)
        for s in (await session.execute(stmt)).scalars().all():
            media_map[("series", s.id)] = serialize_media_for_slot(s, is_series=True)

    return media_map


async def fetch_auto_candidate_pool(
    session: AsyncSession,
    *,
    include_adult: bool = True,
    publish_status: str | None = "published",
    per_type_limit: int = 80,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Fetch a broad published movie & series pool for smart auto-filling across all 6 tabs."""
    m_stmt = (
        select(MovieModel)
        .options(selectinload(MovieModel.categories), selectinload(MovieModel.pages))
        .order_by(desc(MovieModel.release_year), desc(MovieModel.imdb_rating), desc(MovieModel.id))
        .limit(per_type_limit)
    )
    m_top_stmt = (
        select(MovieModel)
        .options(selectinload(MovieModel.categories), selectinload(MovieModel.pages))
        .order_by(MovieModel.imdb_rating.desc().nullslast(), desc(MovieModel.view_count), desc(MovieModel.id))
        .limit(per_type_limit)
    )
    s_stmt = (
        select(SeriesModel)
        .options(selectinload(SeriesModel.categories), selectinload(SeriesModel.pages))
        .order_by(desc(SeriesModel.release_year), desc(SeriesModel.imdb_rating), desc(SeriesModel.id))
        .limit(per_type_limit)
    )
    s_top_stmt = (
        select(SeriesModel)
        .options(selectinload(SeriesModel.categories), selectinload(SeriesModel.pages))
        .order_by(SeriesModel.imdb_rating.desc().nullslast(), desc(SeriesModel.view_count), desc(SeriesModel.id))
        .limit(per_type_limit)
    )

    if publish_status == "published":
        m_stmt = published_only(m_stmt, MovieModel)
        m_top_stmt = published_only(m_top_stmt, MovieModel)
        s_stmt = published_only(s_stmt, SeriesModel)
        s_top_stmt = published_only(s_top_stmt, SeriesModel)
    elif publish_status:
        m_stmt = m_stmt.where(MovieModel.publish_status == publish_status)
        m_top_stmt = m_top_stmt.where(MovieModel.publish_status == publish_status)
        s_stmt = s_stmt.where(SeriesModel.publish_status == publish_status)
        s_top_stmt = s_top_stmt.where(SeriesModel.publish_status == publish_status)

    if not include_adult:
        m_stmt = exclude_adult_media(m_stmt, MovieModel)
        m_top_stmt = exclude_adult_media(m_top_stmt, MovieModel)
        s_stmt = exclude_adult_media(s_stmt, SeriesModel)
        s_top_stmt = exclude_adult_media(s_top_stmt, SeriesModel)

    m_hero = [serialize_media_for_slot(m, is_series=False) for m in (await session.execute(m_stmt)).scalars().all()]
    s_hero = [serialize_media_for_slot(s, is_series=True) for s in (await session.execute(s_stmt)).scalars().all()]
    m_top = [serialize_media_for_slot(m, is_series=False) for m in (await session.execute(m_top_stmt)).scalars().all()]
    s_top = [serialize_media_for_slot(s, is_series=True) for s in (await session.execute(s_top_stmt)).scalars().all()]

    hero_pool = sorted(_dedupe_items(m_hero + s_hero + m_top + s_top), key=_hero_sort_key, reverse=True)
    top10_pool = sorted(_dedupe_items(m_top + s_top + m_hero + s_hero), key=_top10_sort_key, reverse=True)
    return hero_pool, top10_pool


async def resolve_featured_bundle(
    session: AsyncSession,
    *,
    auto_hero_pool: list[dict[str, Any]] | None = None,
    auto_top10_pool: list[dict[str, Any]] | None = None,
    include_adult: bool = True,
    publish_status: str | None = "published",
) -> dict[str, dict[str, list[dict[str, Any]]]]:
    """Resolve both Hero Banner and Top 10 slots for all 6 categories."""
    slots = list(
        (
            await session.execute(
                select(FeaturedSlotModel).order_by(
                    FeaturedSlotModel.section,
                    FeaturedSlotModel.category,
                    FeaturedSlotModel.position,
                )
            )
        )
        .scalars()
        .all()
    )
    pinned_media = await _load_pinned_media_map(
        session, slots, include_adult=include_adult, publish_status=publish_status
    )

    if auto_hero_pool is None or auto_top10_pool is None:
        fetched_hero, fetched_top10 = await fetch_auto_candidate_pool(
            session, include_adult=include_adult, publish_status=publish_status
        )
        hero_pool = auto_hero_pool if auto_hero_pool is not None else fetched_hero
        top10_pool = auto_top10_pool if auto_top10_pool is not None else fetched_top10
    else:
        hero_pool = sorted(_dedupe_items(auto_hero_pool), key=_hero_sort_key, reverse=True)
        top10_pool = sorted(_dedupe_items(auto_top10_pool), key=_top10_sort_key, reverse=True)

    grouped: dict[tuple[str, str], dict[int, dict[str, Any]]] = {}
    for slot in slots:
        item = pinned_media.get((slot.media_type, slot.media_id))
        if not item:
            continue
        grouped.setdefault((slot.section, slot.category), {})[slot.position] = item

    premieres_pool = hero_pool
    popular_pool = sorted(_dedupe_items(hero_pool + top10_pool), key=_popular_search_sort_key, reverse=True)

    out: dict[str, dict[str, list[dict[str, Any]]]] = {
        "hero": {},
        "top10": {},
        "premieres": {},
        "popular_search": {},
    }
    for section, pool in (
        ("hero", hero_pool),
        ("top10", top10_pool),
        ("premieres", premieres_pool),
        ("popular_search", popular_pool),
    ):
        for category in VALID_CATEGORIES:
            cat_auto = [item for item in pool if item_matches_category(item, category)]
            cat_pinned = grouped.get((section, category), {})
            out[section][category] = merge_featured_slots(cat_pinned, cat_auto, limit=MAX_SLOTS)

    return out
