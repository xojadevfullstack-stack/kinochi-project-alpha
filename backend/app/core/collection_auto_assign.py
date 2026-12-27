"""Automatic, fail-open collection linking & franchise creation on movie upload."""
import logging
import re
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.franchise_canon import COLLECTION_SLUG_ALIASES, find_canon_match
from app.infrastructure.db.models.collection import CollectionItemModel, CollectionModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.external.tmdb_client import tmdb_client

logger = logging.getLogger(__name__)


def _slugify(name: str) -> str:
    s = re.sub(r"['’ʻʼ`\"]", "", (name or "").lower())
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:120] or "collection"


def _split_names(raw: str | None) -> set[str]:
    if not raw:
        return set()
    return {
        re.sub(r"\s+", " ", part.strip().lower())
        for part in re.split(r"[,;/]+", raw)
        if len(part.strip()) >= 3
    }


async def _add_item_if_missing(
    session: AsyncSession,
    collection_id: int,
    movie_id: int,
    chrono_order: int,
    release_order: int,
    desc: str | None = None,
) -> bool:
    exists = (
        await session.execute(
            select(CollectionItemModel.id).where(
                CollectionItemModel.collection_id == collection_id,
                CollectionItemModel.movie_id == movie_id,
            ).limit(1)
        )
    ).scalar_one_or_none()
    if exists:
        return False
    session.add(
        CollectionItemModel(
            collection_id=collection_id,
            movie_id=movie_id,
            chronological_order=chrono_order,
            release_order=release_order,
            timeline_event_desc=desc,
            is_locked=False,
        )
    )
    await session.flush()
    return True


async def _link_canon_franchise(session: AsyncSession, movie: MovieModel) -> bool:
    canon_match = find_canon_match(movie.tmdb_id, movie.title)
    if not canon_match and movie.original_title:
        canon_match = find_canon_match(movie.tmdb_id, movie.original_title)
    if not canon_match:
        return False
    f_slug, canon_item = canon_match
    candidate_slugs = COLLECTION_SLUG_ALIASES.get(f_slug, (f_slug,))
    col = (
        await session.execute(
            select(CollectionModel).where(CollectionModel.slug.in_(candidate_slugs)).limit(1)
        )
    ).scalar_one_or_none()
    if not col:
        return False
    ci_exists = (
        await session.execute(
            select(CollectionItemModel.id).where(
                CollectionItemModel.collection_id == col.id,
                or_(
                    CollectionItemModel.movie_id == movie.id,
                    CollectionItemModel.chronological_order == canon_item["chronological_order"],
                ),
            ).limit(1)
        )
    ).scalar_one_or_none()
    if ci_exists:
        return False
    session.add(
        CollectionItemModel(
            collection_id=col.id,
            movie_id=movie.id,
            chronological_order=canon_item["chronological_order"],
            release_order=canon_item["release_order"],
            timeline_event_desc=canon_item.get("timeline_event_desc"),
            is_locked=False,
        )
    )
    await session.flush()
    return True


async def _link_or_create_tmdb_franchise(session: AsyncSession, movie: MovieModel) -> int:
    if not movie.tmdb_id:
        return 0
    details = await tmdb_client.get_details(tmdb_id=int(movie.tmdb_id), content_type="movie")
    btc = (details or {}).get("belongs_to_collection")
    col_tmdb_id = (btc or {}).get("id") if isinstance(btc, dict) else None
    if not col_tmdb_id:
        return 0

    col_meta = await tmdb_client.get_collection_details(int(col_tmdb_id))
    parts = (col_meta or {}).get("parts") or []
    part_tids = [int(p["tmdb_id"]) for p in parts if p.get("tmdb_id")]
    if not part_tids:
        return 0

    local_movies = (
        await session.execute(select(MovieModel).where(MovieModel.tmdb_id.in_(part_tids)))
    ).scalars().all()
    if not local_movies:
        return 0
    by_tid = {int(m.tmdb_id): m for m in local_movies if m.tmdb_id}
    ordered_movies = [by_tid[tid] for tid in part_tids if tid in by_tid]

    # Check if an existing franchise collection already matches slug or shares a movie
    col_name = (col_meta or {}).get("name") or btc.get("name") or f"Collection {col_tmdb_id}"
    slug = _slugify(col_name)
    col = (
        await session.execute(select(CollectionModel).where(CollectionModel.slug == slug).limit(1))
    ).scalar_one_or_none()
    if not col:
        movie_ids = [m.id for m in ordered_movies]
        shared_col_id = (
            await session.execute(
                select(CollectionItemModel.collection_id)
                .join(CollectionModel, CollectionModel.id == CollectionItemModel.collection_id)
                .where(
                    CollectionItemModel.movie_id.in_(movie_ids),
                    CollectionModel.category_type == "franchise",
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        if shared_col_id:
            col = await session.get(CollectionModel, shared_col_id)

    # Never create 1-item junk collections!
    if not col:
        if len(ordered_movies) < 2:
            return 0
        col = CollectionModel(
            name=col_name,
            slug=slug,
            description=(col_meta or {}).get("overview") or None,
            poster_url=(col_meta or {}).get("poster_url"),
            banner_url=(col_meta or {}).get("banner_url"),
            category_type="franchise",
            is_franchise=True,
            is_active=True,
            sort_order=0,
        )
        session.add(col)
        await session.flush()

    added = 0
    for idx, lm in enumerate(ordered_movies, start=1):
        desc = f"{lm.release_year}-yil" if lm.release_year else None
        if await _add_item_if_missing(session, col.id, lm.id, idx, idx, desc):
            added += 1
    return added


async def _link_existing_person_collections(session: AsyncSession, movie: MovieModel) -> int:
    cast_names = _split_names(movie.cast)
    dir_names = _split_names(movie.director)
    if not cast_names and not dir_names:
        return 0
    cols = (
        await session.execute(
            select(CollectionModel).where(
                CollectionModel.is_active.is_(True),
                CollectionModel.category_type.in_(("actor", "director")),
            )
        )
    ).scalars().all()
    added = 0
    for col in cols:
        target = (col.name or "").strip().lower()
        if not target or target == "noma'lum":
            continue
        matched = (col.category_type == "actor" and target in cast_names) or (
            col.category_type == "director" and target in dir_names
        )
        if not matched:
            continue
        max_order = (
            await session.execute(
                select(CollectionItemModel.chronological_order)
                .where(CollectionItemModel.collection_id == col.id)
                .order_by(CollectionItemModel.chronological_order.desc())
                .limit(1)
            )
        ).scalar_one_or_none() or 0
        next_ord = int(max_order) + 1
        desc = f"{movie.release_year}-yil" if movie.release_year else None
        if await _add_item_if_missing(session, col.id, movie.id, next_ord, next_ord, desc):
            added += 1
    return added


async def auto_assign_series_collections(session: AsyncSession, series: object) -> int:
    """
    Fail-open collection auto-assignment for series on create/update:
    matches existing active 'actor' / 'director' collections by exact full name.
    """
    series_id = getattr(series, "id", None)
    if not series_id:
        return 0
    cast_names = _split_names(getattr(series, "cast", None))
    dir_names = _split_names(getattr(series, "director", None))
    if not cast_names and not dir_names:
        return 0
    added = 0
    try:
        async with session.begin_nested():
            cols = (
                await session.execute(
                    select(CollectionModel).where(
                        CollectionModel.is_active.is_(True),
                        CollectionModel.category_type.in_(("actor", "director")),
                    )
                )
            ).scalars().all()
            for col in cols:
                target = (col.name or "").strip().lower()
                if not target or target == "noma'lum":
                    continue
                matched = (col.category_type == "actor" and target in cast_names) or (
                    col.category_type == "director" and target in dir_names
                )
                if not matched:
                    continue
                exists = (
                    await session.execute(
                        select(CollectionItemModel.id).where(
                            CollectionItemModel.collection_id == col.id,
                            CollectionItemModel.series_id == series_id,
                        ).limit(1)
                    )
                ).scalar_one_or_none()
                if exists:
                    continue
                max_order = (
                    await session.execute(
                        select(CollectionItemModel.chronological_order)
                        .where(CollectionItemModel.collection_id == col.id)
                        .order_by(CollectionItemModel.chronological_order.desc())
                        .limit(1)
                    )
                ).scalar_one_or_none() or 0
                next_ord = int(max_order) + 1
                rel_year = getattr(series, "release_year", None)
                session.add(
                    CollectionItemModel(
                        collection_id=col.id,
                        series_id=series_id,
                        chronological_order=next_ord,
                        release_order=next_ord,
                        timeline_event_desc=f"{rel_year}-yil" if rel_year else None,
                        is_locked=False,
                    )
                )
                added += 1
            if added:
                await session.flush()
    except Exception as exc:
        logger.warning("Auto-assign collection failed for series #%s: %s", series_id, exc)
        return 0
    return added


async def auto_assign_movie_collections(session: AsyncSession, movie: MovieModel) -> int:
    """
    Fail-open collection auto-assignment on movie create/sync:
    1) Canonical blueprint (including slug aliases like fast-and-furious -> forsaj).
    2) TMDb belongs_to_collection: links to existing franchise OR auto-creates when >= 2 local parts exist.
    3) Exact full-name match against existing active 'actor' / 'director' collections.
    """
    total = 0
    for step in (_link_canon_franchise, _link_or_create_tmdb_franchise, _link_existing_person_collections):
        try:
            async with session.begin_nested():
                res = await step(session, movie)
                total += int(res or 0)
        except Exception as exc:
            logger.warning("Auto-assign collection step %s failed for movie #%s: %s", step.__name__, movie.id, exc)
    return total
