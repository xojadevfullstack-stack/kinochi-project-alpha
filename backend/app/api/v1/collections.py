"""
API v1 — Collections and Franchises endpoints.
Supports Dual Timeline Ordering (Chronological Story vs Release Date),
Category Types (Franchise, Thematic, Actor, Genre, Country),
and Collection Subscriptions with Smart Notifications.
"""
import html
import json
import logging
from typing import Literal
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status, Header
from pydantic import BaseModel
from sqlalchemy import select, func, or_, and_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload, noload

from app.api.deps import get_db_session, get_current_admin, get_admin_or_bot, get_current_user_optional, verify_telegram_user_ownership
from app.api.limiter import limiter
from app.infrastructure.db.models.collection import CollectionModel, CollectionItemModel
from app.infrastructure.db.models.collection_subscription import CollectionSubscriptionModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import SeriesModel
from app.infrastructure.external.tmdb_client import tmdb_client
from app.core.cache import get_cache, set_cache, delete_cache_pattern
from app.core.config import settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/collections", tags=["collections"])


# ── Schemas ──────────────────────────────────────────────────────
class CollectionItemMovieSummary(BaseModel):
    id: int
    title: str
    original_title: str | None = None
    code: str
    poster_url: str | None = None
    release_year: int | None = None
    imdb_rating: float | None = None
    tmdb_rating: float | None = None
    genres: str | None = None
    duration_minutes: int | None = None
    model_config = {"from_attributes": True}


class CollectionItemSeriesSummary(BaseModel):
    id: int
    title: str
    poster_url: str | None = None
    release_year: int | None = None
    imdb_rating: float | None = None
    tmdb_rating: float | None = None
    model_config = {"from_attributes": True}


class CollectionItemResponse(BaseModel):
    id: int
    collection_id: int
    movie_id: int | None = None
    series_id: int | None = None
    chronological_order: int
    release_order: int
    timeline_event_desc: str | None = None
    is_locked: bool
    movie: CollectionItemMovieSummary | None = None
    series: CollectionItemSeriesSummary | None = None
    model_config = {"from_attributes": True}


class CollectionResponse(BaseModel):
    id: int
    name: str
    slug: str
    description: str | None = None
    poster_url: str | None = None
    banner_url: str | None = None
    is_franchise: bool
    category_type: str | None = "franchise"
    is_active: bool
    sort_order: int
    items_count: int = 0
    posters: list[str] = []
    model_config = {"from_attributes": True}


class CollectionDetailResponse(CollectionResponse):
    items: list[CollectionItemResponse] = []


class MovieFranchiseContextResponse(BaseModel):
    collection_id: int
    collection_name: str
    collection_slug: str
    is_franchise: bool
    current_chronological_order: int
    current_release_order: int
    timeline_event_desc: str | None = None
    total_parts: int
    prev_item: CollectionItemResponse | None = None
    next_item: CollectionItemResponse | None = None
    timeline_items: list[CollectionItemResponse] = []


class CollectionCreate(BaseModel):
    name: str
    slug: str
    description: str | None = None
    poster_url: str | None = None
    banner_url: str | None = None
    is_franchise: bool = True
    category_type: str = "franchise"
    is_active: bool = True
    sort_order: int = 0


class CollectionUpdate(BaseModel):
    name: str | None = None
    slug: str | None = None
    description: str | None = None
    poster_url: str | None = None
    banner_url: str | None = None
    is_franchise: bool | None = None
    category_type: str | None = None
    is_active: bool | None = None
    sort_order: int | None = None


class CollectionItemCreate(BaseModel):
    movie_id: int | None = None
    series_id: int | None = None
    chronological_order: int = 1
    release_order: int = 1
    timeline_event_desc: str | None = None
    is_locked: bool = True
    notify_subscribers: bool = False


class CollectionItemUpdate(BaseModel):
    chronological_order: int | None = None
    release_order: int | None = None
    timeline_event_desc: str | None = None
    is_locked: bool | None = None


class SubscribeCollectionRequest(BaseModel):
    telegram_user_id: int | None = None


class CollectionSubscriptionStatusResponse(BaseModel):
    is_subscribed: bool
    collection_id: int
    telegram_user_id: int


class NotifyNewCollectionItemRequest(BaseModel):
    movie_id: int | None = None
    series_id: int | None = None
    custom_message: str | None = None


class ReorderCollectionItemsRequest(BaseModel):
    item_ids: list[int]


class BatchCollectionItemEntry(BaseModel):
    movie_id: int | None = None
    series_id: int | None = None
    release_order: int | None = None
    timeline_event_desc: str | None = None
    is_locked: bool = True


class BatchCollectionItemsRequest(BaseModel):
    items: list[BatchCollectionItemEntry]


class SyncCollectionMembershipsRequest(BaseModel):
    movie_id: int | None = None
    series_id: int | None = None
    collection_ids: list[int] = []


def normalize_collection_category(
    category_type: str | None,
    is_franchise: bool | None = None,
) -> tuple[str, bool]:
    """Normalize legacy/alias collection types so admin, backend, and website stay aligned."""
    raw = (category_type or "").strip().lower()
    if raw in ("thematic", "theme"):
        return ("theme", False)
    if raw in ("actor", "director", "composer", "writer", "studio"):
        return (raw, False)
    if raw == "chronology":
        return ("chronology", True)
    if raw == "franchise":
        return ("franchise", bool(is_franchise) if is_franchise is not None else False)
    if not raw:
        return ("chronology", True) if is_franchise else ("theme", False)
    return (raw, bool(is_franchise) if is_franchise is not None else False)


async def _fetch_collection_summaries(
    db: AsyncSession,
    *,
    active_only: bool,
    franchise_only: bool = False,
    category_type: str | None = None,
    published_items_only: bool = True,
) -> list[CollectionResponse]:
    """Shared batch query for active public collections and full admin collections list."""
    query = select(CollectionModel).options(
        noload(CollectionModel.items),
        noload(CollectionModel.subscriptions),
    )
    if active_only:
        query = query.where(CollectionModel.is_active.is_(True))
    if franchise_only:
        query = query.where(CollectionModel.is_franchise.is_(True))
    if category_type and category_type != "all":
        norm_cat, _ = normalize_collection_category(category_type, None)
        if norm_cat == "theme":
            query = query.where(CollectionModel.category_type.in_(["theme", "thematic"]))
        else:
            query = query.where(CollectionModel.category_type == norm_cat)
    query = query.order_by(CollectionModel.sort_order.asc(), CollectionModel.id.asc())

    collections = (await db.execute(query)).scalars().all()
    if not collections:
        return []

    collection_ids = [c.id for c in collections]
    item_filter = [CollectionItemModel.collection_id.in_(collection_ids)]
    if published_items_only:
        item_filter.append(
            or_(
                and_(CollectionItemModel.movie_id.is_not(None), MovieModel.publish_status == "published"),
                and_(CollectionItemModel.series_id.is_not(None), SeriesModel.publish_status == "published"),
            )
        )
    else:
        item_filter.append(
            or_(
                and_(CollectionItemModel.movie_id.is_not(None), MovieModel.id.is_not(None)),
                and_(CollectionItemModel.series_id.is_not(None), SeriesModel.id.is_not(None)),
            )
        )

    counts_res = await db.execute(
        select(CollectionItemModel.collection_id, func.count(CollectionItemModel.id))
        .outerjoin(MovieModel, CollectionItemModel.movie_id == MovieModel.id)
        .outerjoin(SeriesModel, CollectionItemModel.series_id == SeriesModel.id)
        .where(*item_filter)
        .group_by(CollectionItemModel.collection_id)
    )
    counts_map = dict(counts_res.all())

    poster_expr = func.coalesce(MovieModel.poster_url, SeriesModel.poster_url)
    ranked_subq = (
        select(
            CollectionItemModel.collection_id.label("col_id"),
            poster_expr.label("poster"),
            func.row_number()
            .over(
                partition_by=CollectionItemModel.collection_id,
                order_by=CollectionItemModel.chronological_order.asc(),
            )
            .label("rn"),
        )
        .outerjoin(MovieModel, CollectionItemModel.movie_id == MovieModel.id)
        .outerjoin(SeriesModel, CollectionItemModel.series_id == SeriesModel.id)
        .where(*item_filter, poster_expr.is_not(None), poster_expr != "")
        .subquery()
    )
    posters_res = await db.execute(
        select(ranked_subq.c.col_id, ranked_subq.c.poster)
        .where(ranked_subq.c.rn <= 3)
        .order_by(ranked_subq.c.col_id, ranked_subq.c.rn.asc())
    )
    posters_map: dict[int, list[str]] = {}
    for col_id, poster_url in posters_res.all():
        if poster_url:
            p_list = posters_map.setdefault(col_id, [])
            if poster_url not in p_list:
                p_list.append(poster_url)

    resp: list[CollectionResponse] = []
    for c in collections:
        norm_cat, _ = normalize_collection_category(getattr(c, "category_type", None), c.is_franchise)
        posters = list(posters_map.get(c.id, []))
        while len(posters) < 3:
            fallback = c.poster_url or c.banner_url
            if fallback:
                posters.append(fallback)
            else:
                break
        resp.append(
            CollectionResponse(
                id=c.id,
                name=c.name,
                slug=c.slug,
                description=c.description,
                poster_url=c.poster_url,
                banner_url=c.banner_url,
                is_franchise=c.is_franchise,
                category_type=norm_cat,
                is_active=c.is_active,
                sort_order=c.sort_order,
                items_count=counts_map.get(c.id, 0),
                posters=posters,
            )
        )
    return resp


async def fetch_active_collections(
    db: AsyncSession,
    franchise_only: bool = False,
    category_type: str | None = None,
) -> list[dict]:
    """Fetch and cache active collections with item counts and preview posters."""
    cache_key = f"cache:collections:list:{franchise_only}:{category_type}"
    cached = await get_cache(cache_key)
    if cached is not None:
        return cached

    resp = await _fetch_collection_summaries(
        db,
        active_only=True,
        franchise_only=franchise_only,
        category_type=category_type,
        published_items_only=True,
    )
    response_data = [item.model_dump(mode="json") for item in resp]
    await set_cache(cache_key, response_data, 300)
    return response_data


# ── Public Endpoints ─────────────────────────────────────────────
@router.get("", response_model=list[CollectionResponse])
@limiter.limit("120/minute")
async def list_collections(
    request: Request,
    franchise_only: bool = False,
    category_type: str | None = None,
    db: AsyncSession = Depends(get_db_session),
):
    """List all active collections / cinematic franchises (Public)."""
    return await fetch_active_collections(db, franchise_only=franchise_only, category_type=category_type)


@router.get("/admin/all", response_model=list[CollectionResponse])
async def list_collections_admin(
    category_type: str | None = None,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """List all collections (active + inactive) with total item counts for Admin Panel."""
    return await _fetch_collection_summaries(
        db,
        active_only=False,
        category_type=category_type,
        published_items_only=False,
    )


@router.get("/admin/memberships")
async def get_item_collection_memberships_admin(
    movie_id: int | None = Query(None),
    series_id: int | None = Query(None),
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """Return all collection IDs containing the given movie or series (Admin only)."""
    if (movie_id is None) == (series_id is None):
        raise HTTPException(
            status_code=400,
            detail="movie_id yoki series_id dan faqat bittasi ko'rsatilishi kerak",
        )
    col_filter = (
        CollectionItemModel.movie_id == movie_id
        if movie_id is not None
        else CollectionItemModel.series_id == series_id
    )
    rows = (
        await db.execute(
            select(CollectionItemModel.id, CollectionItemModel.collection_id)
            .where(col_filter)
            .order_by(CollectionItemModel.collection_id.asc(), CollectionItemModel.id.asc())
        )
    ).all()
    return {
        "collection_ids": [row.collection_id for row in rows],
        "items": [{"id": row.id, "collection_id": row.collection_id} for row in rows],
    }


@router.put("/admin/memberships")
async def sync_item_collection_memberships_admin(
    payload: SyncCollectionMembershipsRequest,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """Sync which collections contain a movie or series in one transaction (Admin only)."""
    if (payload.movie_id is None) == (payload.series_id is None):
        raise HTTPException(
            status_code=400,
            detail="movie_id yoki series_id dan faqat bittasi ko'rsatilishi kerak",
        )

    if payload.movie_id is not None:
        if not await db.get(MovieModel, payload.movie_id):
            raise HTTPException(status_code=404, detail="Kino topilmadi")
        col_filter = CollectionItemModel.movie_id == payload.movie_id
    else:
        if not await db.get(SeriesModel, payload.series_id):
            raise HTTPException(status_code=404, detail="Serial topilmadi")
        col_filter = CollectionItemModel.series_id == payload.series_id

    target_ids = list(dict.fromkeys(int(cid) for cid in payload.collection_ids))
    valid_target_ids: set[int] = set()
    if target_ids:
        found = (
            await db.execute(select(CollectionModel.id).where(CollectionModel.id.in_(target_ids)))
        ).scalars().all()
        valid_target_ids = set(found)

    existing_rows = (
        await db.execute(select(CollectionItemModel).where(col_filter))
    ).scalars().all()
    existing_by_col = {r.collection_id: r for r in existing_rows}

    to_remove = [r for cid, r in existing_by_col.items() if cid not in valid_target_ids]
    for row in to_remove:
        await db.delete(row)

    to_add_ids = [cid for cid in target_ids if cid in valid_target_ids and cid not in existing_by_col]
    added = 0
    if to_add_ids:
        max_rows = (
            await db.execute(
                select(
                    CollectionItemModel.collection_id,
                    func.coalesce(func.max(CollectionItemModel.chronological_order), 0),
                    func.coalesce(func.max(CollectionItemModel.release_order), 0),
                )
                .where(CollectionItemModel.collection_id.in_(to_add_ids))
                .group_by(CollectionItemModel.collection_id)
            )
        ).all()
        order_map = {r[0]: (int(r[1]), int(r[2])) for r in max_rows}
        for cid in to_add_ids:
            max_c, max_r = order_map.get(cid, (0, 0))
            db.add(
                CollectionItemModel(
                    collection_id=cid,
                    movie_id=payload.movie_id,
                    series_id=payload.series_id,
                    chronological_order=max_c + 1,
                    release_order=max_r + 1,
                    is_locked=True,
                )
            )
            added += 1

    await db.commit()
    await delete_cache_pattern("cache:collections:*")
    await delete_cache_pattern("cache:pages:*")
    final_ids = sorted((set(existing_by_col.keys()) - {r.collection_id for r in to_remove}) | set(to_add_ids))
    return {
        "success": True,
        "added": added,
        "removed": len(to_remove),
        "collection_ids": final_ids,
    }


@router.get("/admin/{collection_id}/detail", response_model=CollectionDetailResponse)
async def get_collection_admin_detail(
    collection_id: int,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """Get collection details including draft/pending items for Admin management."""
    col = await db.get(CollectionModel, collection_id)
    if not col:
        raise HTTPException(status_code=404, detail="To'plam topilmadi")

    items_query = (
        select(CollectionItemModel)
        .where(CollectionItemModel.collection_id == col.id)
        .options(
            selectinload(CollectionItemModel.movie),
            selectinload(CollectionItemModel.series),
        )
        .order_by(CollectionItemModel.chronological_order.asc(), CollectionItemModel.id.asc())
    )
    items = [
        it for it in (await db.execute(items_query)).scalars().all()
        if it.movie is not None or it.series is not None
    ]
    norm_cat, _ = normalize_collection_category(getattr(col, "category_type", None), col.is_franchise)
    return CollectionDetailResponse(
        id=col.id,
        name=col.name,
        slug=col.slug,
        description=col.description,
        poster_url=col.poster_url,
        banner_url=col.banner_url,
        is_franchise=col.is_franchise,
        category_type=norm_cat,
        is_active=col.is_active,
        sort_order=col.sort_order,
        items_count=len(items),
        items=[CollectionItemResponse.model_validate(it) for it in items],
    )


@router.get("/{slug_or_id}", response_model=CollectionDetailResponse)
@limiter.limit("120/minute")
async def get_collection(
    request: Request,
    slug_or_id: str,
    sort: Literal["chronological", "release"] = "chronological",
    db: AsyncSession = Depends(get_db_session),
):
    """
    Get collection details and ordered items (Public).
    Supports ?sort=chronological (Story Timeline) vs ?sort=release (Release Date).
    """
    cache_key = f"cache:collections:detail:{slug_or_id}:{sort}"
    cached = await get_cache(cache_key)
    if cached:
        return cached

    query = select(CollectionModel).options(
        noload(CollectionModel.items),
        noload(CollectionModel.subscriptions),
    ).where(CollectionModel.is_active.is_(True))
    if slug_or_id.isdigit():
        query = query.where(CollectionModel.id == int(slug_or_id))
    else:
        query = query.where(CollectionModel.slug == slug_or_id)

    res = await db.execute(query)
    col = res.scalar_one_or_none()
    if not col:
        raise HTTPException(status_code=404, detail="To'plam topilmadi")

    # Fetch items with eager loading of movie and series
    order_col = (
        CollectionItemModel.chronological_order
        if sort == "chronological"
        else CollectionItemModel.release_order
    )
    items_query = (
        select(CollectionItemModel)
        .where(CollectionItemModel.collection_id == col.id)
        .options(
            selectinload(CollectionItemModel.movie),
            selectinload(CollectionItemModel.series),
        )
        .order_by(order_col.asc(), CollectionItemModel.id.asc())
    )
    items_res = await db.execute(items_query)
    raw_items = items_res.scalars().all()

    # Filter out unpublished items and orphaned items for public view
    visible_items = []
    for it in raw_items:
        if it.movie:
            if getattr(it.movie, "publish_status", None) == "published":
                visible_items.append(it)
        elif it.series:
            if getattr(it.series, "publish_status", None) == "published":
                visible_items.append(it)

    item_responses = [CollectionItemResponse.model_validate(it) for it in visible_items]

    norm_cat, _ = normalize_collection_category(getattr(col, "category_type", None), col.is_franchise)
    detail = CollectionDetailResponse(
        id=col.id,
        name=col.name,
        slug=col.slug,
        description=col.description,
        poster_url=col.poster_url,
        banner_url=col.banner_url,
        is_franchise=col.is_franchise,
        category_type=norm_cat,
        is_active=col.is_active,
        sort_order=col.sort_order,
        items_count=len(visible_items),
        items=item_responses,
    )

    response_data = detail.model_dump(mode="json")
    await set_cache(cache_key, response_data, 300)
    return detail


@router.get("/movie-context/{movie_code}", response_model=MovieFranchiseContextResponse)
@limiter.limit("120/minute")
async def get_movie_franchise_context(
    request: Request,
    movie_code: str,
    db: AsyncSession = Depends(get_db_session),
):
    """
    Returns franchise timeline navigation for a movie page (Previous / Next Part, Timeline).
    """
    cache_key = f"cache:collections:movie_context:v3:{movie_code}"
    cached = await get_cache(cache_key)
    if cached is not None:
        if cached.get("_not_found"):
            raise HTTPException(status_code=404, detail=cached.get("detail") or "Franshiza topilmadi")
        return cached

    # Find the movie
    movie_res = await db.execute(select(MovieModel).where(MovieModel.code == movie_code))
    movie = movie_res.scalar_one_or_none()
    if not movie:
        await set_cache(cache_key, {"_not_found": True, "detail": "Kino topilmadi"}, 180)
        raise HTTPException(status_code=404, detail="Kino topilmadi")

    # Find ALL active collections this movie belongs to (avoid MultipleResultsFound!)
    pairs = (
        await db.execute(
            select(CollectionItemModel, CollectionModel)
            .join(CollectionModel, CollectionModel.id == CollectionItemModel.collection_id)
            .where(
                CollectionItemModel.movie_id == movie.id,
                CollectionModel.is_active.is_(True),
            )
        )
    ).all()
    if not pairs:
        await set_cache(cache_key, {"_not_found": True, "detail": "Ushbu film hech qanday to'plamga kiritilmagan"}, 180)
        raise HTTPException(status_code=404, detail="Ushbu film hech qanday to'plamga kiritilmagan")

    # Strictly keep real franchise / chronology collections (never actor/director/composer/writer/studio/theme)
    franchise_pairs = [
        p for p in pairs
        if (p[1].category_type or "").strip().lower() in ("franchise", "chronology")
    ]
    if not franchise_pairs:
        await set_cache(cache_key, {"_not_found": True, "detail": "Ushbu film hech qanday franshizaga kiritilmagan"}, 180)
        raise HTTPException(status_code=404, detail="Ushbu film hech qanday franshizaga kiritilmagan")

    # Prefer franchise > chronology, then deterministic collection id
    def _col_priority(pair: tuple[CollectionItemModel, CollectionModel]) -> tuple[int, int]:
        ctype = (pair[1].category_type or "").strip().lower()
        rank = 0 if ctype == "franchise" else 1
        return (rank, pair[1].id)

    current_item, col = min(franchise_pairs, key=_col_priority)

    # Fetch all items in chronological order
    all_items_res = await db.execute(
        select(CollectionItemModel)
        .where(CollectionItemModel.collection_id == col.id)
        .options(
            selectinload(CollectionItemModel.movie),
            selectinload(CollectionItemModel.series),
        )
        .order_by(CollectionItemModel.chronological_order.asc(), CollectionItemModel.id.asc())
    )
    raw_items = all_items_res.scalars().all()
    all_items = [
        it for it in raw_items
        if (it.movie and getattr(it.movie, "publish_status", None) == "published") or
           (it.series and getattr(it.series, "publish_status", None) == "published")
    ]

    current_idx = -1
    for i, it in enumerate(all_items):
        if it.id == current_item.id:
            current_idx = i
            break

    prev_item = all_items[current_idx - 1] if current_idx > 0 else None
    next_item = all_items[current_idx + 1] if current_idx >= 0 and current_idx < len(all_items) - 1 else None

    context = MovieFranchiseContextResponse(
        collection_id=col.id,
        collection_name=col.name,
        collection_slug=col.slug,
        is_franchise=col.is_franchise,
        current_chronological_order=current_item.chronological_order,
        current_release_order=current_item.release_order,
        timeline_event_desc=current_item.timeline_event_desc,
        total_parts=len(all_items),
        prev_item=CollectionItemResponse.model_validate(prev_item) if prev_item else None,
        next_item=CollectionItemResponse.model_validate(next_item) if next_item else None,
        timeline_items=[CollectionItemResponse.model_validate(it) for it in all_items],
    )

    response_data = context.model_dump(mode="json")
    await set_cache(cache_key, response_data, 300)
    return context


# ── Subscriptions & Smart Notifications ──────────────────────────
@router.post("/{collection_id}/subscribe", response_model=CollectionSubscriptionStatusResponse)
@limiter.limit("60/minute")
async def toggle_collection_subscription(
    request: Request,
    collection_id: int,
    payload: SubscribeCollectionRequest,
    current_user: dict | None = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_db_session),
    x_bot_secret: str | None = Header(None, alias="X-Bot-Secret"),
):
    """
    Toggle subscription for a user on a franchise / collection.
    Supports both Telegram bot (via telegram_user_id) and Web users (via Auth token).
    If subscribed -> unregisters. If not -> registers.
    """
    col = await db.get(CollectionModel, collection_id)
    if not col:
        raise HTTPException(status_code=404, detail="To'plam topilmadi")

    tg_id = payload.telegram_user_id
    if not tg_id and current_user and current_user.get("telegram_id"):
        tg_id = current_user["telegram_id"]

    if not tg_id:
        raise HTTPException(status_code=401, detail="Obuna bo'lish uchun Telegram orqali kiring")

    verify_telegram_user_ownership(tg_id, current_user=current_user, x_bot_secret=x_bot_secret)

    stmt = select(CollectionSubscriptionModel).where(
        CollectionSubscriptionModel.collection_id == collection_id,
        CollectionSubscriptionModel.telegram_user_id == tg_id,
    )
    res = await db.execute(stmt)
    existing = res.scalar_one_or_none()

    if existing:
        await db.delete(existing)
        await db.commit()
        return CollectionSubscriptionStatusResponse(
            is_subscribed=False,
            collection_id=collection_id,
            telegram_user_id=tg_id,
        )
    else:
        new_sub = CollectionSubscriptionModel(
            collection_id=collection_id,
            telegram_user_id=tg_id,
        )
        db.add(new_sub)
        await db.commit()
        return CollectionSubscriptionStatusResponse(
            is_subscribed=True,
            collection_id=collection_id,
            telegram_user_id=tg_id,
        )


@router.get("/{collection_id}/subscription-status", response_model=CollectionSubscriptionStatusResponse)
async def check_collection_subscription(
    collection_id: int,
    telegram_user_id: int | None = Query(None),
    current_user: dict | None = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_db_session),
    x_bot_secret: str | None = Header(None, alias="X-Bot-Secret"),
):
    """Check if user is subscribed to franchise / collection updates (bot or web)."""
    tg_id = telegram_user_id
    if not tg_id and current_user and current_user.get("telegram_id"):
        tg_id = current_user["telegram_id"]

    if not tg_id:
        return CollectionSubscriptionStatusResponse(
            is_subscribed=False,
            collection_id=collection_id,
            telegram_user_id=0,
        )

    verify_telegram_user_ownership(tg_id, current_user=current_user, x_bot_secret=x_bot_secret)

    stmt = select(CollectionSubscriptionModel).where(
        CollectionSubscriptionModel.collection_id == collection_id,
        CollectionSubscriptionModel.telegram_user_id == tg_id,
    )
    res = await db.execute(stmt)
    existing = res.scalar_one_or_none()
    return CollectionSubscriptionStatusResponse(
        is_subscribed=bool(existing),
        collection_id=collection_id,
        telegram_user_id=tg_id,
    )


async def broadcast_new_collection_item_notification(
    db: AsyncSession,
    collection_id: int,
    movie_id: int | None = None,
    series_id: int | None = None,
    custom_message: str | None = None,
) -> dict:
    """
    Broadcast Smart Notification message to all subscribed users of this collection.
    Includes franchise context, chronological position, previous part quick-jump, and watch button.
    """
    col = await db.get(CollectionModel, collection_id)
    if not col:
        return {"success": False, "notified_count": 0, "message": "To'plam topilmadi"}

    stmt = select(CollectionSubscriptionModel.telegram_user_id).where(
        CollectionSubscriptionModel.collection_id == collection_id
    )
    res = await db.execute(stmt)
    subscribers = res.scalars().all()

    if not subscribers:
        return {"success": True, "notified_count": 0, "message": "Hech qanday obunachi yo'q"}

    col_name = html.escape(col.name)
    is_franchise = col.is_franchise or (getattr(col, "category_type", None) == "franchise")
    type_label = "FRANSHIZADA" if is_franchise else "TO'PLAMDA"

    movie = await db.get(MovieModel, movie_id) if movie_id else None
    series = await db.get(SeriesModel, series_id) if series_id else None

    # Get all items in collection to compute total count and previous part
    all_items_res = await db.execute(
        select(CollectionItemModel)
        .where(CollectionItemModel.collection_id == collection_id)
        .order_by(CollectionItemModel.chronological_order.asc(), CollectionItemModel.id.asc())
    )
    all_items = all_items_res.scalars().all()
    total_parts = len(all_items)

    prev_item_title = None
    prev_item_code = None
    current_order = 1

    poster_url = None
    if movie:
        if movie.poster_url:
            poster_url = movie.poster_url
        for idx, it in enumerate(all_items):
            if it.movie_id == movie.id:
                current_order = it.chronological_order
                if idx > 0 and all_items[idx - 1].movie_id:
                    pm = await db.get(MovieModel, all_items[idx - 1].movie_id)
                    if pm:
                        prev_item_title = pm.title
                        prev_item_code = pm.code
                break

        m_title = html.escape(movie.title)
        m_year = f" ({movie.release_year})" if movie.release_year else ""
        rating_str = f"⭐️ IMDb: <b>{movie.imdb_rating}</b> | " if movie.imdb_rating else ""
        dur_str = f"⏱ {movie.runtime} daqiqa\n" if movie.runtime else "\n"
        order_str = f"🔢 <b>Xronologiya bo'yicha:</b> {current_order}-qism (jami {total_parts} ta)\n"

        text = (
            f"🔔 <b>{type_label} YANGI QISM!</b>\n\n"
            f"🎬 <b>{m_title}{m_year}</b>\n"
            f"📂 Franshiza: <b>{col_name}</b>\n"
            f"{order_str}"
            f"{rating_str}{dur_str}\n"
            f"🔑 Film kodi: <code>{movie.code}</code>\n\n"
            f"<i>Tomosha qilish uchun quyidagi tugmani bosing yoki kodni botga yuboring!</i>"
        )
    elif series:
        if series.poster_url:
            poster_url = series.poster_url
        s_title = html.escape(series.title)
        text = (
            f"🔔 <b>{type_label} YANGI SERIAL!</b>\n\n"
            f"🎬 <b>{s_title}</b>\n"
            f"📂 Franshiza: <b>{col_name}</b>\n\n"
            f"📺 Serial kodi: <code>s_{series.id}</code>\n\n"
            f"<i>Tomosha qilish uchun quyidagi tugmani bosing!</i>"
        )
    else:
        if col.poster_url:
            poster_url = col.poster_url
        msg_body = html.escape(custom_message) if custom_message else "Yangi qism yuklandi!"
        text = (
            f"🔔 <b>{col_name}</b> to'plamida yangilanish!\n\n"
            f"{msg_body}\n\n"
            f"<i>Barcha qismlarni ko'rish uchun pastdagi tugmani bosing!</i>"
        )

    if not poster_url and col.poster_url:
        poster_url = col.poster_url

    # Inline keyboard buttons
    inline_kb = []
    if movie:
        inline_kb.append([
            {"text": f"▶️ Yangi {current_order}-qism qo'shildi", "callback_data": f"watch_m_{movie.code}"}
        ])
        if prev_item_code and prev_item_title:
            short_t = prev_item_title[:18] + ("..." if len(prev_item_title) > 18 else "")
            inline_kb.append([
                {"text": f"⏮ Oldingi qism: {short_t}", "callback_data": f"watch_m_{prev_item_code}"}
            ])
    elif series:
        inline_kb.append([
            {"text": f"▶️ Yangi serial qo'shildi: {series.title[:22]}", "callback_data": f"search_series_{series.id}"}
        ])

    inline_kb.append([
        {"text": f"📚 Barcha qismlar ({total_parts} ta)", "callback_data": f"col_view_{col.id}"}
    ])

    base_site = getattr(settings, "WEBSITE_URL", "https://kinochi-project-alpha.vercel.app").rstrip("/")
    if not base_site or "localhost" in base_site or "127.0.0.1" in base_site:
        base_site = "https://kinochi-project-alpha.vercel.app"

    inline_kb.append([
        {"text": "🌐 Saytda ko'rish", "url": f"{base_site}/collections/{col.slug}"},
        {"text": "🔕 Obunani bekor qilish", "callback_data": f"sub_col_{col.id}"}
    ])

    sent_count = 0
    bot_token = settings.BOT_TOKEN
    send_photo_url = f"https://api.telegram.org/bot{bot_token}/sendPhoto"
    send_message_url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

    has_poster = bool(poster_url and str(poster_url).startswith("http"))

    async with httpx.AsyncClient(timeout=15.0) as client:
        for uid in subscribers:
            sent_this = False
            # 1. Try sending Photo with Caption
            if has_poster:
                try:
                    p_resp = await client.post(send_photo_url, json={
                        "chat_id": uid,
                        "photo": poster_url,
                        "caption": text,
                        "parse_mode": "HTML",
                        "reply_markup": json.dumps({"inline_keyboard": inline_kb})
                    })
                    if p_resp.status_code == 200 and p_resp.json().get("ok"):
                        sent_count += 1
                        sent_this = True
                    else:
                        logger.debug(f"sendPhoto for {uid} status {p_resp.status_code}: {p_resp.text}")
                except Exception as p_err:
                    logger.debug(f"sendPhoto failed for {uid}, falling back to sendMessage: {p_err}")

            # 2. Fallback to sendMessage if photo not available or failed
            if not sent_this:
                try:
                    resp = await client.post(send_message_url, json={
                        "chat_id": uid,
                        "text": text,
                        "parse_mode": "HTML",
                        "reply_markup": json.dumps({"inline_keyboard": inline_kb})
                    })
                    if resp.status_code == 200 and resp.json().get("ok"):
                        sent_count += 1
                except Exception as e:
                    logger.warning(f"Error sending collection update notification to {uid}: {e}")

    logger.info(f"Broadcasted collection {collection_id} notification to {sent_count}/{len(subscribers)} subscribers")
    return {
        "success": True,
        "notified_count": sent_count,
        "total_subscribers": len(subscribers)
    }


@router.post("/{collection_id}/notify-new-item")
async def notify_collection_subscribers_endpoint(
    collection_id: int,
    payload: NotifyNewCollectionItemRequest,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_admin_or_bot),
):
    """
    Broadcast 'Yangi film qo'shildi 🔔' smart notification to all subscribed users of this collection.
    """
    res = await broadcast_new_collection_item_notification(
        db=db,
        collection_id=collection_id,
        movie_id=payload.movie_id,
        series_id=payload.series_id,
        custom_message=payload.custom_message,
    )
    if not res.get("success") and res.get("message") == "To'plam topilmadi":
        raise HTTPException(status_code=404, detail="To'plam topilmadi")
    return res


# ── Admin Endpoints ──────────────────────────────────────────────
@router.post("", response_model=CollectionResponse, status_code=status.HTTP_201_CREATED)
async def create_collection(
    data: CollectionCreate,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """Create a new collection or franchise (Admin only)."""
    exists_res = await db.execute(select(CollectionModel).where(CollectionModel.slug == data.slug))
    if exists_res.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Bunday slug'li to'plam allaqachon mavjud")

    norm_cat, norm_franchise = normalize_collection_category(data.category_type, data.is_franchise)
    payload_dict = data.model_dump()
    payload_dict["category_type"] = norm_cat
    payload_dict["is_franchise"] = norm_franchise
    col = CollectionModel(**payload_dict)
    db.add(col)
    await db.commit()
    await db.refresh(col)
    await delete_cache_pattern("cache:collections:*")
    await delete_cache_pattern("cache:pages:*")
    return CollectionResponse.model_validate(col)


@router.put("/{collection_id}", response_model=CollectionResponse)
async def update_collection(
    collection_id: int,
    data: CollectionUpdate,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """Update collection details (Admin only)."""
    col = await db.get(CollectionModel, collection_id)
    if not col:
        raise HTTPException(status_code=404, detail="To'plam topilmadi")

    update_dict = data.model_dump(exclude_unset=True)
    if "category_type" in update_dict or "is_franchise" in update_dict:
        norm_cat, norm_franchise = normalize_collection_category(
            update_dict.get("category_type", col.category_type),
            update_dict.get("is_franchise", col.is_franchise),
        )
        update_dict["category_type"] = norm_cat
        update_dict["is_franchise"] = norm_franchise
    for k, v in update_dict.items():
        setattr(col, k, v)

    await db.commit()
    await db.refresh(col)
    await delete_cache_pattern("cache:collections:*")
    await delete_cache_pattern("cache:pages:*")
    return CollectionResponse.model_validate(col)


@router.delete("/{collection_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_collection(
    collection_id: int,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """Delete a collection and its items (Admin only)."""
    col = await db.get(CollectionModel, collection_id)
    if not col:
        raise HTTPException(status_code=404, detail="To'plam topilmadi")

    await db.delete(col)
    await db.commit()
    await delete_cache_pattern("cache:collections:*")
    await delete_cache_pattern("cache:pages:*")
    return None


@router.post("/{collection_id}/items", response_model=CollectionItemResponse, status_code=status.HTTP_201_CREATED)
async def add_item_to_collection(
    collection_id: int,
    data: CollectionItemCreate,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_admin_or_bot),
):
    """Add a movie or series to a collection (Admin or Bot). Triggers smart notification if requested."""
    col = await db.get(CollectionModel, collection_id)
    if not col:
        raise HTTPException(status_code=404, detail="To'plam topilmadi")

    item_dict = data.model_dump(exclude={"notify_subscribers"})
    item = CollectionItemModel(collection_id=collection_id, **item_dict)
    db.add(item)
    await db.commit()
    await db.refresh(item)
    await delete_cache_pattern("cache:collections:*")

    # Smart Notification Broadcast if requested
    if data.notify_subscribers:
        try:
            await broadcast_new_collection_item_notification(
                db=db,
                collection_id=collection_id,
                movie_id=data.movie_id,
                series_id=data.series_id,
            )
        except Exception as e:
            logger.warning(f"Error broadcasting collection notification: {e}")

    return CollectionItemResponse.model_validate(item)


@router.post("/{collection_id}/items/batch")
async def batch_add_items_to_collection(
    collection_id: int,
    payload: BatchCollectionItemsRequest,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_admin_or_bot),
):
    """Add multiple movies or series to a collection in one request, skipping duplicates."""
    col = await db.get(CollectionModel, collection_id)
    if not col:
        raise HTTPException(status_code=404, detail="To'plam topilmadi")

    existing_rows = (
        await db.execute(
            select(CollectionItemModel).where(CollectionItemModel.collection_id == collection_id)
        )
    ).scalars().all()
    existing_movies = {r.movie_id for r in existing_rows if r.movie_id is not None}
    existing_series = {r.series_id for r in existing_rows if r.series_id is not None}
    next_chrono = max((r.chronological_order for r in existing_rows), default=0) + 1
    next_release = max((r.release_order for r in existing_rows), default=0) + 1

    added = 0
    skipped = 0
    for entry in payload.items:
        if entry.movie_id is not None:
            if entry.movie_id in existing_movies:
                skipped += 1
                continue
            existing_movies.add(entry.movie_id)
        elif entry.series_id is not None:
            if entry.series_id in existing_series:
                skipped += 1
                continue
            existing_series.add(entry.series_id)
        else:
            skipped += 1
            continue

        db.add(
            CollectionItemModel(
                collection_id=collection_id,
                movie_id=entry.movie_id,
                series_id=entry.series_id,
                chronological_order=next_chrono,
                release_order=entry.release_order if entry.release_order is not None else next_release,
                timeline_event_desc=entry.timeline_event_desc,
                is_locked=entry.is_locked,
            )
        )
        next_chrono += 1
        next_release += 1
        added += 1

    await db.commit()
    await delete_cache_pattern("cache:collections:*")
    return {
        "success": True,
        "added": added,
        "skipped": skipped,
        "total_items": len(existing_rows) + added,
    }


@router.put("/items/{item_id}", response_model=CollectionItemResponse)
async def update_collection_item(
    item_id: int,
    data: CollectionItemUpdate,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """Update ordering or lock status of an item (Admin only)."""
    item = await db.get(CollectionItemModel, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="To'plam elementi topilmadi")

    update_dict = data.model_dump(exclude_unset=True)
    requested_order = update_dict.pop("chronological_order", None)
    for k, v in update_dict.items():
        setattr(item, k, v)

    if requested_order is not None:
        siblings = (
            await db.execute(
                select(CollectionItemModel)
                .where(CollectionItemModel.collection_id == item.collection_id)
                .order_by(CollectionItemModel.chronological_order.asc(), CollectionItemModel.id.asc())
            )
        ).scalars().all()
        others = [s for s in siblings if s.id != item.id]
        target_idx = max(0, min(int(requested_order) - 1, len(others)))
        others.insert(target_idx, item)
        for idx, row in enumerate(others, start=1):
            row.chronological_order = idx

    await db.commit()
    await delete_cache_pattern("cache:collections:*")
    await delete_cache_pattern("cache:pages:*")
    reloaded = (
        await db.execute(
            select(CollectionItemModel)
            .where(CollectionItemModel.id == item.id)
            .options(selectinload(CollectionItemModel.movie), selectinload(CollectionItemModel.series))
        )
    ).scalar_one()
    return CollectionItemResponse.model_validate(reloaded)


@router.delete("/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_collection_item(
    item_id: int,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """Remove an item from a collection (Admin only)."""
    item = await db.get(CollectionItemModel, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="To'plam elementi topilmadi")

    await db.delete(item)
    await db.commit()
    await delete_cache_pattern("cache:collections:*")
    await delete_cache_pattern("cache:pages:*")
    return None


@router.put("/{collection_id}/reorder")
async def reorder_collection_items(
    collection_id: int,
    payload: ReorderCollectionItemsRequest,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """Update chronological_order of collection items in bulk (drag-and-drop)."""
    col = await db.get(CollectionModel, collection_id)
    if not col:
        raise HTTPException(status_code=404, detail="To'plam topilmadi")

    res = await db.execute(
        select(CollectionItemModel).where(CollectionItemModel.collection_id == collection_id)
    )
    items_by_id = {it.id: it for it in res.scalars().all()}
    sync_release_order = (col.category_type or "").strip().lower() != "chronology"
    order = 1
    seen: set[int] = set()
    for item_id in payload.item_ids:
        if item_id in items_by_id and item_id not in seen:
            items_by_id[item_id].chronological_order = order
            if sync_release_order:
                items_by_id[item_id].release_order = order
            seen.add(item_id)
            order += 1

    await db.commit()
    await delete_cache_pattern("cache:collections:*")
    await delete_cache_pattern("cache:pages:*")
    return {"success": True, "reordered": len(seen)}


@router.post("/{collection_id}/auto-fill-canon")
async def auto_fill_collection_from_canon(
    collection_id: int,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """Auto-populate a collection from CANON_FRANCHISES blueprint by matching catalog TMDb IDs."""
    from app.core.franchise_canon import CANON_FRANCHISES

    col = await db.get(CollectionModel, collection_id)
    if not col:
        raise HTTPException(status_code=404, detail="To'plam topilmadi")

    blueprint = CANON_FRANCHISES.get(col.slug)
    if not blueprint:
        available = ", ".join(CANON_FRANCHISES.keys())
        raise HTTPException(
            status_code=404,
            detail=f"'{col.slug}' uchun tayyor Canon shabloni topilmadi. Mavjud sluglar: {available}",
        )

    existing_rows = (
        await db.execute(
            select(CollectionItemModel).where(CollectionItemModel.collection_id == collection_id)
        )
    ).scalars().all()
    existing_movie_ids = {r.movie_id for r in existing_rows if r.movie_id is not None}

    tmdb_ids = [int(it["tmdb_id"]) for it in blueprint["items"] if it.get("tmdb_id")]
    movies_by_tmdb: dict[int, MovieModel] = {}
    if tmdb_ids:
        m_rows = (
            await db.execute(select(MovieModel).where(MovieModel.tmdb_id.in_(tmdb_ids)))
        ).scalars().all()
        for m in m_rows:
            if m.tmdb_id:
                movies_by_tmdb[int(m.tmdb_id)] = m

    added = 0
    matched = 0
    for canon_item in blueprint["items"]:
        tid = canon_item.get("tmdb_id")
        movie = movies_by_tmdb.get(int(tid)) if tid else None
        if not movie:
            continue
        matched += 1
        if movie.id in existing_movie_ids:
            continue
        db.add(
            CollectionItemModel(
                collection_id=collection_id,
                movie_id=movie.id,
                chronological_order=int(canon_item.get("chronological_order", 1)),
                release_order=int(canon_item.get("release_order", 1)),
                timeline_event_desc=canon_item.get("timeline_event_desc"),
                is_locked=False,
            )
        )
        existing_movie_ids.add(movie.id)
        added += 1

    await db.commit()
    await delete_cache_pattern("cache:collections:*")
    return {
        "success": True,
        "added": added,
        "matched": matched,
        "total_blueprint": len(blueprint["items"]),
    }


class TmdbCollectionPreviewRequest(BaseModel):
    mode: Literal[
        "franchise", "actor", "director", "composer", "writer",
        "studio", "keyword", "similar", "country", "discover",
    ]
    tmdb_id: int = 0
    collection_id: int | None = None
    country: str | None = None
    language: str | None = None
    year: int | None = None
    min_rating: float | None = None
    content_type: Literal["movie", "series", "both"] = "both"


class LocalFilterAutoFillRequest(BaseModel):
    genre: str | None = None
    release_year: int | None = None
    min_rating: float | None = None
    content_type: Literal["movie", "series", "both"] = "movie"
    max_items: int = 200


async def _build_tmdb_collection_preview(
    payload: TmdbCollectionPreviewRequest,
    db: AsyncSession,
) -> dict:
    if payload.mode == "franchise":
        meta = await tmdb_client.get_collection_details(payload.tmdb_id)
        if not meta:
            raise HTTPException(status_code=404, detail="TMDb franshiza topilmadi")
        raw_items = [{**p, "content_type": "movie", "role": "Part"} for p in meta.get("parts") or []]
        suggested_name = meta.get("name") or f"Franshiza #{payload.tmdb_id}"
        description = meta.get("overview") or None
        poster_url, banner_url = meta.get("poster_url"), meta.get("banner_url")
        category_type, is_franchise = "franchise", True
    elif payload.mode in ("actor", "director", "composer", "writer"):
        person = await tmdb_client.get_person_details(payload.tmdb_id)
        credits = await tmdb_client.get_person_combined_credits(payload.tmdb_id)
        if not person and not credits:
            raise HTTPException(status_code=404, detail="TMDb shaxs topilmadi")
        want_role = "cast" if payload.mode == "actor" else payload.mode
        raw_items = [c for c in (credits or []) if c.get("role_type") == want_role]
        suggested_name = (person or {}).get("name") or f"Person #{payload.tmdb_id}"
        description = ((person or {}).get("biography") or "")[:400] or None
        poster_url, banner_url = (person or {}).get("photo_url"), None
        category_type, is_franchise = payload.mode, False
    elif payload.mode == "studio":
        raw_items = await tmdb_client.discover_by_filters(
            company_id=payload.tmdb_id, content_type=payload.content_type, pages=4
        )
        suggested_name = f"Studiya #{payload.tmdb_id}"
        description, poster_url, banner_url = None, None, None
        category_type, is_franchise = "studio", False
    elif payload.mode == "keyword":
        raw_items = await tmdb_client.discover_by_filters(
            keyword_id=payload.tmdb_id, content_type=payload.content_type, pages=4
        )
        suggested_name = f"Mavzu #{payload.tmdb_id}"
        description, poster_url, banner_url = None, None, None
        category_type, is_franchise = "theme", False
    elif payload.mode == "similar":
        raw_items = await tmdb_client.get_similar_items(
            payload.tmdb_id, content_type="series" if payload.content_type == "series" else "movie"
        )
        suggested_name = f"O'xshashlar #{payload.tmdb_id}"
        description, poster_url, banner_url = None, None, None
        category_type, is_franchise = "theme", False
    else:
        raw_items = await tmdb_client.discover_by_filters(
            country=payload.country,
            language=payload.language,
            year=payload.year,
            min_rating=payload.min_rating,
            content_type=payload.content_type,
            pages=4,
        )
        cc = (payload.country or "").strip().upper()
        _country_names = {
            ("TR", "movie"): "Turk kinolari",
            ("TR", "series"): "Turk seriallari",
            ("TR", "both"): "Turkiya kino va seriallari",
            ("IN", "movie"): "Hind kinolari",
            ("IN", "series"): "Hind seriallari",
            ("IN", "both"): "Hind kino va seriallari",
            ("KR", "movie"): "Koreya kinolari",
            ("KR", "series"): "Doramalar",
            ("KR", "both"): "Doramalar (Koreya)",
            ("JP", "movie"): "Yaponiya kinolari",
            ("JP", "series"): "Yaponiya seriallari",
            ("JP", "both"): "Yaponiya kino va seriallari",
        }
        suggested_name = _country_names.get((cc, payload.content_type)) or payload.country or str(payload.year or "TMDb saralash")
        description, poster_url, banner_url = None, None, None
        category_type, is_franchise = "theme", False

    movie_tids = [int(x["tmdb_id"]) for x in raw_items if x.get("content_type") == "movie" and x.get("tmdb_id")]
    series_tids = [int(x["tmdb_id"]) for x in raw_items if x.get("content_type") == "series" and x.get("tmdb_id")]
    movies_by_tid = {}
    if movie_tids:
        for m in (await db.execute(select(MovieModel).where(MovieModel.tmdb_id.in_(movie_tids)))).scalars().all():
            if m.tmdb_id:
                movies_by_tid[int(m.tmdb_id)] = m
    series_by_tid = {}
    if series_tids:
        for s in (await db.execute(select(SeriesModel).where(SeriesModel.tmdb_id.in_(series_tids)))).scalars().all():
            if s.tmdb_id:
                series_by_tid[int(s.tmdb_id)] = s

    existing_movies: set[int] = set()
    existing_series: set[int] = set()
    if payload.collection_id:
        for r in (await db.execute(select(CollectionItemModel).where(CollectionItemModel.collection_id == payload.collection_id))).scalars().all():
            if r.movie_id:
                existing_movies.add(r.movie_id)
            if r.series_id:
                existing_series.add(r.series_id)

    matched_items, missing_items = [], []
    seen_local: set[tuple[str, int]] = set()
    # For country mode, include local DB items already tagged with matching country categories
    # because TMDb discover(pages=4) only returns ~80 globally popular titles (~20% DB overlap).
    if payload.mode == "country" and payload.country:
        from app.infrastructure.db.models.category import CategoryModel

        cc = payload.country.strip().upper()
        local_cat_slugs: list[str] = []
        if cc == "TR":
            if payload.content_type in ("movie", "both"):
                local_cat_slugs.append("turk-kinolari")
            if payload.content_type in ("series", "both"):
                local_cat_slugs.append("turk-seriallari")
        elif cc == "IN":
            if payload.content_type in ("movie", "both"):
                local_cat_slugs.append("hind-kinolari")
        elif cc == "KR":
            if payload.content_type in ("series", "both"):
                local_cat_slugs.append("doramalar")
        if local_cat_slugs:
            if payload.content_type in ("movie", "both") and ("turk-kinolari" in local_cat_slugs or "hind-kinolari" in local_cat_slugs):
                m_slugs = [s for s in local_cat_slugs if s in ("turk-kinolari", "hind-kinolari")]
                m_q = (
                    select(MovieModel)
                    .join(MovieModel.categories)
                    .where(CategoryModel.slug.in_(m_slugs))
                    .distinct()
                )
                if payload.year:
                    m_q = m_q.where(MovieModel.release_year == payload.year)
                if payload.min_rating is not None:
                    m_q = m_q.where(MovieModel.imdb_rating >= payload.min_rating)
                for lm in (await db.execute(m_q)).scalars().all():
                    if ("movie", lm.id) in seen_local:
                        continue
                    seen_local.add(("movie", lm.id))
                    matched_items.append({
                        "kind": "movie",
                        "movie_id": lm.id,
                        "series_id": None,
                        "tmdb_id": lm.tmdb_id,
                        "title": lm.title,
                        "code": getattr(lm, "code", None),
                        "release_year": lm.release_year,
                        "poster_url": lm.poster_url,
                        "publish_status": lm.publish_status,
                        "role": "Category",
                        "chronological_order": len(matched_items) + 1,
                        "release_order": len(matched_items) + 1,
                        "already_in_collection": lm.id in existing_movies,
                    })
            if payload.content_type in ("series", "both") and ("turk-seriallari" in local_cat_slugs or "doramalar" in local_cat_slugs):
                s_slugs = [s for s in local_cat_slugs if s in ("turk-seriallari", "doramalar")]
                s_q = (
                    select(SeriesModel)
                    .join(SeriesModel.categories)
                    .where(CategoryModel.slug.in_(s_slugs))
                    .distinct()
                )
                if payload.year:
                    s_q = s_q.where(SeriesModel.release_year == payload.year)
                if payload.min_rating is not None:
                    s_q = s_q.where(SeriesModel.imdb_rating >= payload.min_rating)
                for ls in (await db.execute(s_q)).scalars().all():
                    if ("series", ls.id) in seen_local:
                        continue
                    seen_local.add(("series", ls.id))
                    matched_items.append({
                        "kind": "series",
                        "movie_id": None,
                        "series_id": ls.id,
                        "tmdb_id": ls.tmdb_id,
                        "title": ls.title,
                        "code": f"s_{ls.id}",
                        "release_year": ls.release_year,
                        "poster_url": ls.poster_url,
                        "publish_status": ls.publish_status,
                        "role": "Category",
                        "chronological_order": len(matched_items) + 1,
                        "release_order": len(matched_items) + 1,
                        "already_in_collection": ls.id in existing_series,
                    })
    for idx, entry in enumerate(raw_items, start=1):
        tid = int(entry["tmdb_id"])
        ctype = entry.get("content_type", "movie")
        local = movies_by_tid.get(tid) if ctype == "movie" else series_by_tid.get(tid)
        if local:
            if (ctype, local.id) in seen_local:
                continue
            seen_local.add((ctype, local.id))
            matched_items.append({
                "kind": ctype,
                "movie_id": local.id if ctype == "movie" else None,
                "series_id": local.id if ctype == "series" else None,
                "tmdb_id": tid,
                "title": local.title,
                "code": getattr(local, "code", f"s_{local.id}"),
                "release_year": local.release_year or entry.get("release_year"),
                "poster_url": local.poster_url or entry.get("poster_url"),
                "publish_status": local.publish_status,
                "role": entry.get("role"),
                "chronological_order": len(matched_items) + 1,
                "release_order": idx,
                "already_in_collection": (local.id in existing_movies) if ctype == "movie" else (local.id in existing_series),
            })
        else:
            missing_items.append({
                "kind": ctype,
                "tmdb_id": tid,
                "title": entry.get("title"),
                "release_year": entry.get("release_year"),
                "role": entry.get("role"),
                "poster_url": entry.get("poster_url"),
            })

    return {
        "mode": payload.mode,
        "tmdb_id": payload.tmdb_id,
        "suggested_name": suggested_name,
        "description": description,
        "poster_url": poster_url,
        "banner_url": banner_url,
        "category_type": category_type,
        "is_franchise": is_franchise,
        "matched_items": matched_items,
        "missing_items": missing_items[:30],
        "stats": {
            "total_tmdb": len(raw_items),
            "matched_count": len(matched_items),
            "missing_count": len(missing_items),
            "movies_count": sum(1 for x in matched_items if x["kind"] == "movie"),
            "series_count": sum(1 for x in matched_items if x["kind"] == "series"),
        },
    }


@router.get("/tmdb/search")
@limiter.limit("30/minute")
async def search_tmdb_for_collection(
    request: Request,
    mode: Literal[
        "franchise", "actor", "director", "composer", "writer",
        "studio", "keyword", "similar",
    ] = Query("franchise"),
    q: str = Query(..., min_length=2, max_length=120),
    admin: dict = Depends(get_current_admin),
):
    """Search TMDb franchises, people, studios, keywords, or seed titles to build collections."""
    if mode == "franchise":
        return await tmdb_client.search_collection(q)
    if mode == "studio":
        return await tmdb_client.search_company(q)
    if mode == "keyword":
        return await tmdb_client.search_keyword(q)
    if mode == "similar":
        hits = await tmdb_client.search(q, content_type="movie")
        return [
            {
                "id": h.get("tmdb_id") or h.get("id"),
                "name": f"{h.get('title') or ''} ({h.get('release_year') or '?'})",
                "overview": h.get("original_title") or "",
                "poster_url": h.get("poster_url"),
            }
            for h in (hits or [])[:12]
            if h.get("tmdb_id") or h.get("id")
        ]
    return await tmdb_client.search_person(q)


@router.post("/tmdb/preview")
@limiter.limit("20/minute")
async def preview_tmdb_collection(
    request: Request,
    payload: TmdbCollectionPreviewRequest,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """Preview matched local catalog items and missing TMDb items before saving."""
    return await _build_tmdb_collection_preview(payload, db)


@router.post("/{collection_id}/auto-fill-tmdb")
@limiter.limit("15/minute")
async def auto_fill_collection_from_tmdb(
    collection_id: int,
    request: Request,
    payload: TmdbCollectionPreviewRequest,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """Add matched TMDb items (franchise, person, studio, keyword, similar, discover) without touching locked items."""
    col = await db.get(CollectionModel, collection_id)
    if not col:
        raise HTTPException(status_code=404, detail="To'plam topilmadi")
    preview = await _build_tmdb_collection_preview(
        payload.model_copy(update={"collection_id": collection_id}),
        db,
    )
    existing_rows = (
        await db.execute(select(CollectionItemModel).where(CollectionItemModel.collection_id == collection_id))
    ).scalars().all()
    next_order = max((r.chronological_order for r in existing_rows), default=0) + 1
    sync_rel = (col.category_type or "").strip().lower() != "chronology"
    added = skipped = 0
    for item in preview["matched_items"]:
        if item["already_in_collection"]:
            skipped += 1
            continue
        db.add(CollectionItemModel(
            collection_id=collection_id,
            movie_id=item["movie_id"],
            series_id=item["series_id"],
            chronological_order=next_order,
            release_order=next_order if sync_rel else int(item["release_order"]),
            timeline_event_desc=f"{item['release_year']}-yil" if item.get("release_year") else None,
            is_locked=False,
        ))
        next_order += 1
        added += 1
    await db.commit()
    await delete_cache_pattern("cache:collections:*")
    await delete_cache_pattern("cache:pages:*")
    return {
        "success": True,
        "added": added,
        "skipped": skipped,
        "matched": preview["stats"]["matched_count"],
        "missing_count": preview["stats"]["missing_count"],
    }


class AutoCreateTmdbCollectionRequest(TmdbCollectionPreviewRequest):
    name: str | None = None
    slug: str | None = None
    category_type: str | None = None
    is_active: bool = True


@router.post("/auto-create-tmdb", status_code=status.HTTP_201_CREATED)
@limiter.limit("15/minute")
async def auto_create_collection_from_tmdb(
    request: Request,
    payload: AutoCreateTmdbCollectionRequest,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """Create a new collection (with proper plural category_type) and populate it from TMDb in one call."""
    import re as _re

    preview = await _build_tmdb_collection_preview(payload, db)
    col_name = (payload.name or "").strip() or preview["suggested_name"]
    raw_slug = (payload.slug or "").strip() or _re.sub(
        r"[^a-z0-9]+", "-", _re.sub(r"['’ʻʼ`\"]", "", col_name.lower())
    ).strip("-")
    if not raw_slug:
        raw_slug = f"col-{payload.mode}-{payload.tmdb_id}"

    cat_raw = payload.category_type or preview["category_type"]
    norm_cat, norm_is_fr = normalize_collection_category(cat_raw, preview["is_franchise"])

    col = (
        await db.execute(select(CollectionModel).where(CollectionModel.slug == raw_slug).limit(1))
    ).scalar_one_or_none()
    created = False
    if not col:
        col = CollectionModel(
            name=col_name,
            slug=raw_slug,
            description=preview.get("description"),
            poster_url=preview.get("poster_url"),
            banner_url=preview.get("banner_url"),
            category_type=norm_cat,
            is_franchise=norm_is_fr,
            is_active=payload.is_active,
            sort_order=0,
        )
        db.add(col)
        await db.flush()
        created = True

    existing_rows = (
        await db.execute(select(CollectionItemModel).where(CollectionItemModel.collection_id == col.id))
    ).scalars().all()
    existing_movies = {r.movie_id for r in existing_rows if r.movie_id is not None}
    existing_series = {r.series_id for r in existing_rows if r.series_id is not None}
    next_order = max((r.chronological_order for r in existing_rows), default=0) + 1
    sync_rel = norm_cat != "chronology"
    added = skipped = 0
    for item in preview["matched_items"]:
        if (item["movie_id"] and item["movie_id"] in existing_movies) or (
            item["series_id"] and item["series_id"] in existing_series
        ):
            skipped += 1
            continue
        db.add(CollectionItemModel(
            collection_id=col.id,
            movie_id=item["movie_id"],
            series_id=item["series_id"],
            chronological_order=next_order,
            release_order=next_order if sync_rel else int(item["release_order"]),
            timeline_event_desc=f"{item['release_year']}-yil" if item.get("release_year") else None,
            is_locked=False,
        ))
        next_order += 1
        added += 1

    await db.commit()
    await delete_cache_pattern("cache:collections:*")
    await delete_cache_pattern("cache:pages:*")
    return {
        "success": True,
        "id": col.id,
        "name": col.name,
        "slug": col.slug,
        "category_type": col.category_type,
        "created": created,
        "added": added,
        "skipped": skipped,
        "missing_count": preview["stats"]["missing_count"],
    }


@router.post("/{collection_id}/auto-fill-filter")
@limiter.limit("15/minute")
async def auto_fill_collection_from_local_filter(
    collection_id: int,
    request: Request,
    payload: LocalFilterAutoFillRequest,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """Populate a collection directly from local DB by genre/year/min_rating (0 TMDb calls, idempotent)."""
    col = await db.get(CollectionModel, collection_id)
    if not col:
        raise HTTPException(status_code=404, detail="To'plam topilmadi")
    if not payload.genre and not payload.release_year and payload.min_rating is None:
        raise HTTPException(status_code=400, detail="Kamida bitta filtr (genre, release_year yoki min_rating) kiriting")

    existing_rows = (
        await db.execute(select(CollectionItemModel).where(CollectionItemModel.collection_id == collection_id))
    ).scalars().all()
    existing_movies = {r.movie_id for r in existing_rows if r.movie_id is not None}
    existing_series = {r.series_id for r in existing_rows if r.series_id is not None}
    next_order = max((r.chronological_order for r in existing_rows), default=0) + 1
    cap = max(1, min(payload.max_items, 300))

    candidates: list[tuple[str, int, int | None]] = []
    if payload.content_type in ("movie", "both"):
        q = select(MovieModel).where(MovieModel.publish_status == "published")
        if payload.release_year:
            q = q.where(MovieModel.release_year == int(payload.release_year))
        if payload.min_rating is not None:
            q = q.where(MovieModel.imdb_rating >= float(payload.min_rating))
        if payload.genre:
            q = q.where(MovieModel.genres.ilike(f"%{payload.genre.strip()}%"))
        q = q.order_by(MovieModel.release_year.desc().nullslast(), MovieModel.imdb_rating.desc().nullslast(), MovieModel.id.desc()).limit(cap)
        for m in (await db.execute(q)).scalars().all():
            candidates.append(("movie", m.id, m.release_year))

    if payload.content_type in ("series", "both") and len(candidates) < cap:
        sq = select(SeriesModel).where(SeriesModel.publish_status == "published")
        if payload.release_year:
            sq = sq.where(SeriesModel.release_year == int(payload.release_year))
        if payload.min_rating is not None:
            sq = sq.where(SeriesModel.imdb_rating >= float(payload.min_rating))
        sq = sq.order_by(SeriesModel.release_year.desc().nullslast(), SeriesModel.imdb_rating.desc().nullslast(), SeriesModel.id.desc()).limit(cap - len(candidates))
        for s in (await db.execute(sq)).scalars().all():
            candidates.append(("series", s.id, s.release_year))

    added = skipped = 0
    for kind, obj_id, rel_year in candidates:
        if (kind == "movie" and obj_id in existing_movies) or (kind == "series" and obj_id in existing_series):
            skipped += 1
            continue
        db.add(CollectionItemModel(
            collection_id=collection_id,
            movie_id=obj_id if kind == "movie" else None,
            series_id=obj_id if kind == "series" else None,
            chronological_order=next_order,
            release_order=next_order,
            timeline_event_desc=f"{rel_year}-yil" if rel_year else None,
            is_locked=False,
        ))
        if kind == "movie":
            existing_movies.add(obj_id)
        else:
            existing_series.add(obj_id)
        next_order += 1
        added += 1

    await db.commit()
    await delete_cache_pattern("cache:collections:*")
    await delete_cache_pattern("cache:pages:*")
    return {"success": True, "added": added, "skipped": skipped, "matched": len(candidates)}
