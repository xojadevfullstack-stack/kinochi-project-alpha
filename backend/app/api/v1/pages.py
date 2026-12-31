import asyncio
import logging
import re
import time
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_

logger = logging.getLogger(__name__)


def slugify(text: str) -> str:
    text = text.lower()
    text = re.sub(r'[^a-z0-9]+', '-', text)
    return text.strip('-')

from app.api.deps import (
    get_db_session,
    get_current_admin,
    get_admin_or_bot,
    resolve_publish_status,
    get_movie_service,
    get_series_service,
)
from app.api.limiter import limiter
from app.application.movies.service import MovieService
from app.application.series.series_service import SeriesService
from app.infrastructure.db.repositories.movie_repo import MovieRepositoryImpl
from app.infrastructure.db.repositories.series_repository import SeriesRepository
from app.infrastructure.telegram.telegram_client import telegram_client
from app.infrastructure.db.models.page import PageModel, page_movie_table, page_series_table
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import SeriesModel
from app.core.cache import get_cache, set_cache, delete_cache_pattern, invalidate_media_cache

router = APIRouter(prefix="/pages", tags=["pages"])

# ── Schemas ──────────────────────────────────────────────────────
class PageCreate(BaseModel):
    title: str
    slug: str
    is_active: bool = True

class PageUpdate(BaseModel):
    title: str | None = None
    slug: str | None = None
    is_active: bool | None = None

class PageResponse(BaseModel):
    id: int
    title: str
    slug: str
    is_active: bool
    movies_count: int = 0
    series_count: int = 0

    model_config = {"from_attributes": True}

class PaginatedPagesResponse(BaseModel):
    items: list[PageResponse]
    total: int

class PageContentAction(BaseModel):
    movie_ids: list[int] = []
    series_ids: list[int] = []

class BulkReassignRequest(BaseModel):
    movie_ids: list[int] = []
    series_ids: list[int] = []
    target_page_ids: list[int] = []
    replace: bool = True


# ── Endpoints ────────────────────────────────────────────────────

@router.post("", response_model=PageResponse, status_code=status.HTTP_201_CREATED)
async def create_page(
    page_in: PageCreate,
    session: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin)
):
    """Create a new page (Admin only)."""
    clean_slug = slugify(page_in.slug or page_in.title)
    
    # Check duplicate slug
    existing = await session.scalar(select(PageModel).where(PageModel.slug == clean_slug))
    if existing:
        raise HTTPException(status_code=400, detail=f"'{clean_slug}' slugiga ega sahifa allaqachon mavjud")
        
    model = PageModel(
        title=page_in.title.strip(),
        slug=clean_slug,
        is_active=page_in.is_active
    )
    session.add(model)
    await session.commit()
    await session.refresh(model)
    await delete_cache_pattern("cache:pages:*")
    
    return PageResponse(
        id=model.id,
        title=model.title,
        slug=model.slug,
        is_active=model.is_active,
        movies_count=0,
        series_count=0
    )


@router.get("", response_model=PaginatedPagesResponse)
async def list_pages(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1),
    search: str | None = Query(None),
    is_active: bool | None = Query(None),
    session: AsyncSession = Depends(get_db_session)
):
    """List all pages with movies_count and series_count (Public / Admin)."""
    cache_key = f"cache:pages:list:{skip}:{limit}:{search}:{is_active}"
    cached = await get_cache(cache_key)
    if cached is not None:
        return cached

    # Subqueries for counts
    movie_cnt = (
        select(func.count(page_movie_table.c.movie_id))
        .where(page_movie_table.c.page_id == PageModel.id)
        .correlate(PageModel)
        .scalar_subquery()
    )
    series_cnt = (
        select(func.count(page_series_table.c.series_id))
        .where(page_series_table.c.page_id == PageModel.id)
        .correlate(PageModel)
        .scalar_subquery()
    )

    query = select(PageModel, movie_cnt.label("movies_count"), series_cnt.label("series_count"))
    count_query = select(func.count()).select_from(PageModel)

    if search:
        search_filter = or_(
            PageModel.title.ilike(f"%{search.strip()}%"),
            PageModel.slug.ilike(f"%{search.strip()}%")
        )
        query = query.where(search_filter)
        count_query = count_query.where(search_filter)

    if is_active is not None:
        query = query.where(PageModel.is_active == is_active)
        count_query = count_query.where(PageModel.is_active == is_active)

    total = await session.scalar(count_query) or 0
    query = query.order_by(PageModel.id.asc()).offset(skip).limit(limit)
    result = await session.execute(query)

    items = []
    for row in result.all():
        p_model, m_c, s_c = row
        items.append(
            PageResponse(
                id=p_model.id,
                title=p_model.title,
                slug=p_model.slug,
                is_active=p_model.is_active,
                movies_count=m_c or 0,
                series_count=s_c or 0
            )
        )

    payload = {"items": [item.model_dump(mode="json") for item in items], "total": total}
    await set_cache(cache_key, payload, 300)
    return payload


_HOME_BUNDLE_FRESH_TTL = 30
_HOME_BUNDLE_STALE_TTL = 1800
_home_bundle_locks: dict[str, asyncio.Lock] = {}
_home_bundle_refreshing: set[str] = set()
_home_bundle_bg_tasks: set[asyncio.Task] = set()

_HOME_SLIM_FIELDS = (
    "id",
    "title",
    "poster_url",
    "code",
    "short_code",
    "release_year",
    "release_date",
    "imdb_rating",
    "tmdb_rating",
    "genres",
    "is_18_plus",
    "trailer_url",
    "source_type",
    "custom_source_name",
    "custom_source_logo",
    "categories",
    "pages",
    "created_at",
    "publish_status",
    "views_count",
    "description",
)


def _slim_home_item(raw: dict) -> dict:
    slim = {k: raw[k] for k in _HOME_SLIM_FIELDS if k in raw}
    desc = slim.get("description")
    if isinstance(desc, str) and len(desc) > 220:
        slim["description"] = desc[:217].rstrip() + "..."
    return slim


def _serialize_items(items: list) -> list[dict]:
    serialized = [m.model_dump(mode="json") if hasattr(m, "model_dump") else m for m in items]
    return [_slim_home_item(item) if isinstance(item, dict) else item for item in serialized]


async def _build_home_bundle_payload_parallel(
    publish_status: str | None,
    include_adult: bool,
    concurrency: int = 4,
) -> dict:
    """Assemble home-bundle concurrently using bounded per-query DB sessions."""
    from app.api.v1.collections import fetch_active_collections
    from app.infrastructure.db import session as db_session_module

    sem = asyncio.Semaphore(max(1, concurrency))

    async def _run_movie(**kwargs):
        async with sem:
            async with db_session_module.async_session_factory() as s:
                items, _ = await MovieService(MovieRepositoryImpl(s)).list_movies(**kwargs)
                return _serialize_items(items)

    async def _run_series(**kwargs):
        async with sem:
            async with db_session_module.async_session_factory() as s:
                items, _ = await SeriesService(SeriesRepository(s), telegram_client).get_all_series(**kwargs)
                return _serialize_items(items)

    async def _run_pages():
        async with sem:
            async with db_session_module.async_session_factory() as s:
                return await list_pages(skip=0, limit=100, search=None, is_active=None, session=s)

    async def _run_collections():
        async with sem:
            async with db_session_module.async_session_factory() as s:
                return await fetch_active_collections(s)

    async def _run_featured():
        from app.core.curation import resolve_featured_bundle

        async with sem:
            async with db_session_module.async_session_factory() as s:
                return await resolve_featured_bundle(
                    s, include_adult=include_adult, publish_status=publish_status
                )

    (
        movies_items,
        series_items,
        global_movies,
        global_series,
        top10_movies,
        top10_series,
        top10_global_movies,
        top10_global_series,
        pages_payload,
        collections,
        featured_bundle,
    ) = await asyncio.gather(
        _run_movie(skip=0, limit=20, exclude_paged=True, exclude_anime=True, publish_status=publish_status, include_adult=include_adult),
        _run_series(skip=0, limit=20, exclude_paged=True, exclude_anime=True, publish_status=publish_status, include_adult=include_adult),
        _run_movie(skip=0, limit=10, publish_status=publish_status, include_adult=include_adult),
        _run_series(skip=0, limit=10, publish_status=publish_status, include_adult=include_adult),
        _run_movie(skip=0, limit=20, exclude_paged=True, exclude_anime=True, sort="latest", publish_status=publish_status, include_adult=include_adult),
        _run_series(skip=0, limit=20, exclude_paged=True, exclude_anime=True, sort="latest", publish_status=publish_status, include_adult=include_adult),
        _run_movie(skip=0, limit=10, sort="latest", publish_status=publish_status, include_adult=include_adult),
        _run_series(skip=0, limit=10, sort="latest", publish_status=publish_status, include_adult=include_adult),
        _run_pages(),
        _run_collections(),
        _run_featured(),
    )

    all_pages = pages_payload.get("items") or []
    excluded_slugs = {"seriallar", "kinolar", "series", "movies"}
    target_pages = [
        p for p in all_pages
        if str(p.get("slug") or "").lower().strip() not in excluded_slugs
        and str(p.get("title") or "").lower().strip() not in {"seriallar", "kinolar"}
    ]

    async def _fetch_dynamic_page(page: dict) -> dict:
        p_id = page["id"]
        p_movies, p_series, p_top_movies, p_top_series = await asyncio.gather(
            _run_movie(skip=0, limit=15, page_id=p_id, publish_status=publish_status, include_adult=include_adult),
            _run_series(skip=0, limit=15, page_id=p_id, publish_status=publish_status, include_adult=include_adult),
            _run_movie(skip=0, limit=15, page_id=p_id, sort="latest", publish_status=publish_status, include_adult=include_adult),
            _run_series(skip=0, limit=15, page_id=p_id, sort="latest", publish_status=publish_status, include_adult=include_adult),
        )
        return {
            "page": page,
            "movies": p_movies,
            "series": p_series,
            "top_movies": p_top_movies,
            "top_series": p_top_series,
        }

    dynamic_pages = list(await asyncio.gather(*[_fetch_dynamic_page(p) for p in target_pages]))
    return {
        "movies": movies_items,
        "series": series_items,
        "global_movies": global_movies,
        "global_series": global_series,
        "top10_movies": top10_movies,
        "top10_series": top10_series,
        "top10_global_movies": top10_global_movies,
        "top10_global_series": top10_global_series,
        "pages": all_pages,
        "collections": collections,
        "dynamic_pages": dynamic_pages,
        "featured": featured_bundle,
    }


async def _build_home_bundle_payload(
    session: AsyncSession,
    movie_service: MovieService,
    series_service: SeriesService,
    publish_status: str | None,
    include_adult: bool,
) -> dict:
    """Assemble all homepage catalog slices, pages, and collections into one payload."""
    if isinstance(movie_service, MovieService) and isinstance(series_service, SeriesService):
        return await _build_home_bundle_payload_parallel(
            publish_status=publish_status,
            include_adult=include_adult,
        )

    from app.api.v1.collections import fetch_active_collections

    movies_items, _ = await movie_service.list_movies(
        skip=0, limit=20, exclude_paged=True, exclude_anime=True,
        publish_status=publish_status, include_adult=include_adult,
    )
    series_items, _ = await series_service.get_all_series(
        skip=0, limit=20, exclude_paged=True, exclude_anime=True,
        publish_status=publish_status, include_adult=include_adult,
    )
    global_movies, _ = await movie_service.list_movies(
        skip=0, limit=10, publish_status=publish_status, include_adult=include_adult,
    )
    global_series, _ = await series_service.get_all_series(
        skip=0, limit=10, publish_status=publish_status, include_adult=include_adult,
    )
    top10_movies, _ = await movie_service.list_movies(
        skip=0, limit=20, exclude_paged=True, exclude_anime=True,
        sort="latest", publish_status=publish_status, include_adult=include_adult,
    )
    top10_series, _ = await series_service.get_all_series(
        skip=0, limit=20, exclude_paged=True, exclude_anime=True,
        sort="latest", publish_status=publish_status, include_adult=include_adult,
    )
    top10_global_movies, _ = await movie_service.list_movies(
        skip=0, limit=10, sort="latest", publish_status=publish_status, include_adult=include_adult,
    )
    top10_global_series, _ = await series_service.get_all_series(
        skip=0, limit=10, sort="latest", publish_status=publish_status, include_adult=include_adult,
    )
    pages_payload = await list_pages(skip=0, limit=100, search=None, is_active=None, session=session)
    all_pages = pages_payload.get("items") or []
    collections = await fetch_active_collections(session)

    excluded_slugs = {"seriallar", "kinolar", "series", "movies"}
    dynamic_pages = []
    for page in all_pages:
        slug = str(page.get("slug") or "").lower().strip()
        title = str(page.get("title") or "").lower().strip()
        if slug in excluded_slugs or title in {"seriallar", "kinolar"}:
            continue
        p_id = page["id"]
        p_movies, _ = await movie_service.list_movies(
            skip=0, limit=15, page_id=p_id, publish_status=publish_status, include_adult=include_adult,
        )
        p_series, _ = await series_service.get_all_series(
            skip=0, limit=15, page_id=p_id, publish_status=publish_status, include_adult=include_adult,
        )
        p_top_movies, _ = await movie_service.list_movies(
            skip=0, limit=15, page_id=p_id, sort="latest", publish_status=publish_status, include_adult=include_adult,
        )
        p_top_series, _ = await series_service.get_all_series(
            skip=0, limit=15, page_id=p_id, sort="latest", publish_status=publish_status, include_adult=include_adult,
        )
        dynamic_pages.append({
            "page": page,
            "movies": _serialize_items(p_movies),
            "series": _serialize_items(p_series),
            "top_movies": _serialize_items(p_top_movies),
            "top_series": _serialize_items(p_top_series),
        })

    from app.core.curation import resolve_featured_bundle
    featured_bundle = await resolve_featured_bundle(
        session, include_adult=include_adult, publish_status=publish_status
    )

    return {
        "movies": _serialize_items(movies_items),
        "series": _serialize_items(series_items),
        "global_movies": _serialize_items(global_movies),
        "global_series": _serialize_items(global_series),
        "top10_movies": _serialize_items(top10_movies),
        "top10_series": _serialize_items(top10_series),
        "top10_global_movies": _serialize_items(top10_global_movies),
        "top10_global_series": _serialize_items(top10_global_series),
        "pages": all_pages,
        "collections": collections,
        "dynamic_pages": dynamic_pages,
        "featured": featured_bundle,
    }


async def _refresh_home_bundle_bg(cache_key: str, publish_status: str | None, include_adult: bool) -> None:
    if cache_key in _home_bundle_refreshing:
        return
    _home_bundle_refreshing.add(cache_key)
    try:
        lock = _home_bundle_locks.setdefault(cache_key, asyncio.Lock())
        async with lock:
            from app.infrastructure.db.session import async_session_factory
            from app.infrastructure.db.repositories.movie_repo import MovieRepositoryImpl
            from app.infrastructure.db.repositories.series_repository import SeriesRepository

            async with async_session_factory() as bg_session:
                movie_svc = MovieService(MovieRepositoryImpl(bg_session))
                series_svc = SeriesService(SeriesRepository(bg_session), telegram_client)
                payload = await _build_home_bundle_payload(
                    session=bg_session,
                    movie_service=movie_svc,
                    series_service=series_svc,
                    publish_status=publish_status,
                    include_adult=include_adult,
                )
                await set_cache(
                    cache_key,
                    {"payload": payload, "fresh_until": time.time() + _HOME_BUNDLE_FRESH_TTL},
                    _HOME_BUNDLE_STALE_TTL,
                )
    except Exception as exc:
        logger.warning("Background home-bundle refresh failed (%s): %s", cache_key, exc)
    finally:
        _home_bundle_refreshing.discard(cache_key)


def _schedule_home_bundle_refresh(cache_key: str, publish_status: str | None, include_adult: bool) -> None:
    if cache_key in _home_bundle_refreshing:
        return
    task = asyncio.create_task(_refresh_home_bundle_bg(cache_key, publish_status, include_adult))
    _home_bundle_bg_tasks.add(task)
    task.add_done_callback(_home_bundle_bg_tasks.discard)


async def prewarm_home_bundles() -> None:
    """Warm default homepage bundle caches in background at startup so first visitors skip cold DB waits."""
    for include_adult in (False, True):
        key = f"cache:pages:home-bundle:{include_adult}:published"
        await _refresh_home_bundle_bg(key, "published", include_adult)


@router.get("/home-bundle")
@limiter.limit("120/minute")
async def get_home_bundle(
    request: Request,
    include_adult: bool = Query(True, description="Include 18+ content"),
    publish_status: str | None = Depends(resolve_publish_status),
    session: AsyncSession = Depends(get_db_session),
    movie_service: MovieService = Depends(get_movie_service),
    series_service: SeriesService = Depends(get_series_service),
):
    """Single cached payload (single-flight + SWR) for website Home SSR."""
    cache_key = f"cache:pages:home-bundle:{include_adult}:{publish_status}"
    cached = await get_cache(cache_key)
    if cached is not None:
        if isinstance(cached, dict) and "payload" in cached and "fresh_until" in cached:
            if time.time() >= float(cached["fresh_until"]):
                _schedule_home_bundle_refresh(cache_key, publish_status, include_adult)
            return cached["payload"]
        return cached

    lock = _home_bundle_locks.setdefault(cache_key, asyncio.Lock())
    async with lock:
        cached = await get_cache(cache_key)
        if cached is not None:
            if isinstance(cached, dict) and "payload" in cached and "fresh_until" in cached:
                return cached["payload"]
            return cached

        payload = await _build_home_bundle_payload(
            session=session,
            movie_service=movie_service,
            series_service=series_service,
            publish_status=publish_status,
            include_adult=include_adult,
        )
        await set_cache(
            cache_key,
            {"payload": payload, "fresh_until": time.time() + _HOME_BUNDLE_FRESH_TTL},
            _HOME_BUNDLE_STALE_TTL,
        )
        return payload


@router.post("/internal/invalidate-cache")
async def internal_invalidate_pages_cache(
    actor: dict = Depends(get_admin_or_bot),
):
    """Clear stale home-bundle and catalog caches immediately when background workers publish."""
    await invalidate_media_cache("all")
    return {"success": True}


@router.get("/{page_id_or_slug}/content")
async def get_page_content(
    page_id_or_slug: str,
    publish_status: str | None = Depends(resolve_publish_status),
    session: AsyncSession = Depends(get_db_session)
):
    """Get all movies and series attached to a specific page."""
    if page_id_or_slug.isdigit():
        page_stmt = select(PageModel).where(PageModel.id == int(page_id_or_slug))
    else:
        page_stmt = select(PageModel).where(PageModel.slug == page_id_or_slug)

    res = await session.execute(page_stmt)
    page = res.scalar_one_or_none()
    if not page:
        raise HTTPException(status_code=404, detail="Sahifa topilmadi")

    # Fetch attached movies
    movie_stmt = (
        select(MovieModel)
        .join(page_movie_table, page_movie_table.c.movie_id == MovieModel.id)
        .where(page_movie_table.c.page_id == page.id)
    )
    if publish_status is not None:
        movie_stmt = movie_stmt.where(MovieModel.publish_status == publish_status)
    from app.infrastructure.db.query_filters import build_catalog_order_by

    movie_stmt = movie_stmt.order_by(*build_catalog_order_by(MovieModel, None))
    movies_res = await session.execute(movie_stmt)
    movies = movies_res.scalars().all()

    # Fetch attached series
    series_stmt = (
        select(SeriesModel)
        .join(page_series_table, page_series_table.c.series_id == SeriesModel.id)
        .where(page_series_table.c.page_id == page.id)
    )
    if publish_status is not None:
        series_stmt = series_stmt.where(SeriesModel.publish_status == publish_status)
    series_stmt = series_stmt.order_by(*build_catalog_order_by(SeriesModel, None))
    series_res = await session.execute(series_stmt)
    series_list = series_res.scalars().all()

    return {
        "page": {
            "id": page.id,
            "title": page.title,
            "slug": page.slug,
            "is_active": page.is_active,
            "movies_count": len(movies),
            "series_count": len(series_list),
        },
        "movies": [
            {
                "id": m.id,
                "title": m.title,
                "code": getattr(m, "code", None),
                "year": getattr(m, "year", None),
                "poster_url": getattr(m, "poster_url", None),
                "genres": getattr(m, "genres", None),
                "publish_status": getattr(m, "publish_status", None),
            }
            for m in movies
        ],
        "series": [
            {
                "id": s.id,
                "title": s.title,
                "code": getattr(s, "code", None),
                "year": getattr(s, "year", None),
                "poster_url": getattr(s, "poster_url", None),
                "genres": getattr(s, "genres", None),
                "publish_status": getattr(s, "publish_status", None),
            }
            for s in series_list
        ],
    }


@router.post("/{page_id}/attach")
async def attach_content_to_page(
    page_id: int,
    payload: PageContentAction,
    session: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin)
):
    """Attach movies or series to a page (Admin only)."""
    result = await session.execute(select(PageModel).where(PageModel.id == page_id))
    page = result.scalar_one_or_none()
    if not page:
        raise HTTPException(status_code=404, detail="Sahifa topilmadi")

    if payload.movie_ids:
        from sqlalchemy.orm import selectinload
        stmt = select(MovieModel).options(selectinload(MovieModel.pages)).where(MovieModel.id.in_(payload.movie_ids))
        res = await session.execute(stmt)
        for m in res.scalars().all():
            if page.id not in {p.id for p in m.pages}:
                m.pages.append(page)

    if payload.series_ids:
        from sqlalchemy.orm import selectinload
        stmt = select(SeriesModel).options(selectinload(SeriesModel.pages)).where(SeriesModel.id.in_(payload.series_ids))
        res = await session.execute(stmt)
        for s in res.scalars().all():
            if page.id not in {p.id for p in s.pages}:
                s.pages.append(page)

    await session.commit()
    await delete_cache_pattern("cache:pages:*")
    await delete_cache_pattern("cache:movies:*")
    await delete_cache_pattern("cache:series:*")
    return {"success": True, "page_id": page.id, "attached_movies": len(payload.movie_ids), "attached_series": len(payload.series_ids)}


@router.post("/{page_id}/detach")
async def detach_content_from_page(
    page_id: int,
    payload: PageContentAction,
    session: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin)
):
    """Detach movies or series from a page (Admin only)."""
    result = await session.execute(select(PageModel).where(PageModel.id == page_id))
    page = result.scalar_one_or_none()
    if not page:
        raise HTTPException(status_code=404, detail="Sahifa topilmadi")

    if payload.movie_ids:
        from sqlalchemy.orm import selectinload
        stmt = select(MovieModel).options(selectinload(MovieModel.pages)).where(MovieModel.id.in_(payload.movie_ids))
        res = await session.execute(stmt)
        for m in res.scalars().all():
            m.pages = [p for p in m.pages if p.id != page.id]

    if payload.series_ids:
        from sqlalchemy.orm import selectinload
        stmt = select(SeriesModel).options(selectinload(SeriesModel.pages)).where(SeriesModel.id.in_(payload.series_ids))
        res = await session.execute(stmt)
        for s in res.scalars().all():
            s.pages = [p for p in s.pages if p.id != page.id]

    await session.commit()
    await delete_cache_pattern("cache:pages:*")
    await delete_cache_pattern("cache:movies:*")
    await delete_cache_pattern("cache:series:*")
    return {"success": True, "page_id": page.id, "detached_movies": len(payload.movie_ids), "detached_series": len(payload.series_ids)}


@router.get("/{slug}", response_model=PageResponse)
async def get_page(
    slug: str,
    session: AsyncSession = Depends(get_db_session)
):
    """Get page by slug (Public)."""
    movie_cnt = (
        select(func.count(page_movie_table.c.movie_id))
        .where(page_movie_table.c.page_id == PageModel.id)
        .correlate(PageModel)
        .scalar_subquery()
    )
    series_cnt = (
        select(func.count(page_series_table.c.series_id))
        .where(page_series_table.c.page_id == PageModel.id)
        .correlate(PageModel)
        .scalar_subquery()
    )

    if slug.isdigit():
        stmt = select(PageModel, movie_cnt.label("movies_count"), series_cnt.label("series_count")).where(PageModel.id == int(slug))
    else:
        stmt = select(PageModel, movie_cnt.label("movies_count"), series_cnt.label("series_count")).where(PageModel.slug == slug)

    result = await session.execute(stmt)
    row = result.first()
    if not row:
        raise HTTPException(status_code=404, detail="Page not found")
        
    p_model, m_c, s_c = row
    return PageResponse(
        id=p_model.id,
        title=p_model.title,
        slug=p_model.slug,
        is_active=p_model.is_active,
        movies_count=m_c or 0,
        series_count=s_c or 0
    )


@router.put("/{page_id}", response_model=PageResponse)
async def update_page(
    page_id: int,
    page_in: PageUpdate,
    session: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin)
):
    """Update a page (Admin only)."""
    result = await session.execute(select(PageModel).where(PageModel.id == page_id))
    page = result.scalar_one_or_none()
    if not page:
        raise HTTPException(status_code=404, detail="Page not found")
        
    update_data = page_in.model_dump(exclude_unset=True)
    if "slug" in update_data and update_data["slug"]:
        update_data["slug"] = slugify(update_data["slug"])
        
    for key, value in update_data.items():
        setattr(page, key, value)
        
    await session.commit()
    await session.refresh(page)
    await delete_cache_pattern("cache:pages:*")
    
    # Get current counts
    m_count = await session.scalar(
        select(func.count(page_movie_table.c.movie_id)).where(page_movie_table.c.page_id == page.id)
    ) or 0
    s_count = await session.scalar(
        select(func.count(page_series_table.c.series_id)).where(page_series_table.c.page_id == page.id)
    ) or 0

    return PageResponse(
        id=page.id,
        title=page.title,
        slug=page.slug,
        is_active=page.is_active,
        movies_count=m_count,
        series_count=s_count
    )


@router.delete("/{page_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_page(
    page_id: int,
    session: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin)
):
    """Delete a page (Admin only)."""
    result = await session.execute(select(PageModel).where(PageModel.id == page_id))
    page = result.scalar_one_or_none()
    if not page:
        raise HTTPException(status_code=404, detail="Page not found")
        
    await session.delete(page)
    await session.commit()
    await delete_cache_pattern("cache:pages:*")


@router.post("/bulk-reassign")
async def bulk_reassign_pages(
    payload: BulkReassignRequest,
    session: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin)
):
    """Search & Mark bulk reassignment of movies/series to specific page(s)."""
    target_pages = []
    if payload.target_page_ids:
        res = await session.execute(select(PageModel).where(PageModel.id.in_(payload.target_page_ids)))
        target_pages = list(res.scalars().all())

    # Update Movies
    if payload.movie_ids:
        from sqlalchemy.orm import selectinload
        stmt = select(MovieModel).options(selectinload(MovieModel.pages)).where(MovieModel.id.in_(payload.movie_ids))
        res = await session.execute(stmt)
        movies = res.scalars().all()
        for m in movies:
            if payload.replace:
                m.pages = list(target_pages)
            else:
                existing_ids = {p.id for p in m.pages}
                for tp in target_pages:
                    if tp.id not in existing_ids:
                        m.pages.append(tp)

    # Update Series
    if payload.series_ids:
        from sqlalchemy.orm import selectinload
        stmt = select(SeriesModel).options(selectinload(SeriesModel.pages)).where(SeriesModel.id.in_(payload.series_ids))
        res = await session.execute(stmt)
        series_list = res.scalars().all()
        for s in series_list:
            if payload.replace:
                s.pages = list(target_pages)
            else:
                existing_ids = {p.id for p in s.pages}
                for tp in target_pages:
                    if tp.id not in existing_ids:
                        s.pages.append(tp)

    await session.commit()
    await delete_cache_pattern("cache:pages:*")
    await delete_cache_pattern("cache:movies:*")
    await delete_cache_pattern("cache:series:*")

    return {
        "success": True,
        "movies_updated": len(payload.movie_ids),
        "series_updated": len(payload.series_ids),
        "target_pages": [p.title for p in target_pages]
    }
