"""API v1 — Statistics, view tracking, analytics & TMDb insights endpoints."""
from datetime import datetime, timezone
from typing import Any, List, Literal, Optional
from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy import select, func, desc, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db_session, get_current_admin, get_current_user_optional
from app.api.v1.donor_channels import DonorLiveActivityResponse, get_donor_live_activity
from app.api.limiter import limiter
from app.core.analytics import get_analytics_overview, record_media_view
from app.core.cache import get_cache, set_cache
from app.core.year_review import (
    TASHKENT_TZ,
    get_personal_year_review,
    get_platform_year_review,
    get_year_review_window,
    is_year_review_open,
)
from app.infrastructure.db.models.content_request import ContentRequestModel
from app.infrastructure.db.models.donor_channel import DonorChannelModel
from app.infrastructure.db.models.ingest_item import IngestItemModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.rejected_item import RejectedItemModel
from app.infrastructure.db.models.report import ReportModel
from app.infrastructure.db.models.search_miss import SearchMissLogModel
from app.infrastructure.db.models.series import SeriesModel
from app.infrastructure.db.models.user import UserModel
from app.infrastructure.db.query_filters import build_media_breakdown, count_published_media_breakdown
from app.infrastructure.external.tmdb_client import TMDB_IMAGE_BASE, TMDbClient

router = APIRouter(prefix="/statistics", tags=["statistics"])


class RecentContentItem(BaseModel):
    id: int
    title: str
    type: str  # "kino" | "serial"
    status: str
    poster_url: Optional[str] = None
    created_at: datetime


class MediaBreakdownItem(BaseModel):
    key: str
    label: str
    count: int
    share_pct: float
    target_pct: float


class ActiveUploadItem(BaseModel):
    title: str
    media_type: str
    source: str
    elapsed_sec: int = 0
    is_donor: bool = False
    stage: str | None = None
    progress_pct: int | None = None


class DashboardStatsResponse(BaseModel):
    total_users: int
    new_users_today: int
    total_movies: int
    total_series: int
    total_catalog: int = 0
    media_breakdown: List[MediaBreakdownItem] = []
    active_uploads: List[ActiveUploadItem] = []
    donor_activity: DonorLiveActivityResponse | None = None
    recent_items: List[RecentContentItem]


class TrackViewRequest(BaseModel):
    media_type: Literal["movie", "series"]
    movie_id: int | None = None
    series_id: int | None = None
    episode_id: int | None = None
    source: Literal["web", "bot", "stream"] = "web"


class TrackViewResponse(BaseModel):
    recorded: bool


@router.get("/dashboard", response_model=DashboardStatsResponse)
async def get_dashboard_statistics(
    session: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
) -> DashboardStatsResponse:
    """Get aggregated statistics for admin dashboard."""
    total_users = (await session.execute(select(func.count(UserModel.id)))).scalar() or 0
    total_movies = (await session.execute(select(func.count(MovieModel.id)))).scalar() or 0
    total_series = (await session.execute(select(func.count(SeriesModel.id)))).scalar() or 0
    breakdown_counts = await count_published_media_breakdown(session)
    media_breakdown = [MediaBreakdownItem(**row) for row in build_media_breakdown(breakdown_counts)]
    total_catalog = sum(row.count for row in media_breakdown)

    active_rows = (await session.execute(
        select(
            IngestItemModel.title,
            IngestItemModel.media_type,
            IngestItemModel.source,
            IngestItemModel.updated_at,
        )
        .where(IngestItemModel.status == "in_progress")
        .order_by(desc(IngestItemModel.updated_at))
        .limit(5)
    )).all()
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    active_uploads = [
        ActiveUploadItem(
            title=r.title or "Noma'lum",
            media_type=(r.media_type or "movie").lower(),
            source=(r.source or "unknown").lower(),
            elapsed_sec=max(0, int((now_utc - (r.updated_at.replace(tzinfo=None) if r.updated_at else now_utc)).total_seconds())),
        )
        for r in active_rows
    ]
    donor_act = await get_donor_live_activity(session)
    if donor_act.get("state") == "running":
        active_uploads.insert(
            0,
            ActiveUploadItem(
                title=str(donor_act.get("title") or donor_act.get("channel_title") or "Donor media"),
                media_type=str(donor_act.get("media_type") or "movie"),
                source=f"donor:{donor_act.get('channel_ref') or 'kanal'}",
                elapsed_sec=int(donor_act.get("elapsed_sec") or 0),
                is_donor=True,
                stage=donor_act.get("stage"),
                progress_pct=int(donor_act.get("progress_pct") or 20),
            ),
        )

    today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).replace(tzinfo=None)
    new_users_today = (await session.execute(
        select(func.count(UserModel.id)).where(UserModel.joined_at >= today_start)
    )).scalar() or 0

    recent_movies_rows = (await session.execute(
        select(
            MovieModel.id,
            MovieModel.title,
            MovieModel.poster_url,
            MovieModel.created_at
        ).order_by(desc(MovieModel.created_at)).limit(5)
    )).all()

    recent_series_rows = (await session.execute(
        select(
            SeriesModel.id,
            SeriesModel.title,
            SeriesModel.poster_url,
            SeriesModel.status,
            SeriesModel.created_at
        ).order_by(desc(SeriesModel.created_at)).limit(5)
    )).all()

    items: List[RecentContentItem] = []
    for m in recent_movies_rows:
        items.append(RecentContentItem(
            id=m.id,
            title=m.title,
            type="kino",
            status="Faol",
            poster_url=m.poster_url,
            created_at=m.created_at,
        ))

    for s in recent_series_rows:
        status_label = "Faol"
        if s.status:
            status_lower = s.status.lower()
            if status_lower in ["ongoing", "jarayonda"]:
                status_label = "Jarayonda"
            elif status_lower in ["completed", "yakunlangan", "tamomlangan"]:
                status_label = "Tugallangan"
            else:
                status_label = s.status
        items.append(RecentContentItem(
            id=s.id,
            title=s.title,
            type="serial",
            status=status_label,
            poster_url=s.poster_url,
            created_at=s.created_at,
        ))

    items.sort(key=lambda x: x.created_at, reverse=True)
    recent_items = items[:5]

    return DashboardStatsResponse(
        total_users=total_users,
        new_users_today=new_users_today,
        total_movies=total_movies,
        total_series=total_series,
        total_catalog=total_catalog,
        media_breakdown=media_breakdown,
        active_uploads=active_uploads,
        donor_activity=DonorLiveActivityResponse(**donor_act),
        recent_items=recent_items,
    )


@router.post("/track-view", response_model=TrackViewResponse)
@limiter.limit("60/minute")
async def track_media_view(
    request: Request,
    payload: TrackViewRequest,
    session: AsyncSession = Depends(get_db_session),
) -> TrackViewResponse:
    """Record a view from website/stream with IP deduplication."""
    target_id = payload.movie_id or payload.series_id or payload.episode_id
    if not target_id:
        return TrackViewResponse(recorded=False)

    client_ip = request.client.host if request.client else "unknown"
    dedup_key = f"{payload.source}:{client_ip}:{payload.media_type}:{target_id}"
    recorded = await record_media_view(
        session,
        media_type=payload.media_type,
        movie_id=payload.movie_id,
        series_id=payload.series_id,
        episode_id=payload.episode_id,
        source=payload.source,
        dedup_key=dedup_key,
        dedup_ttl_seconds=3600,
    )
    return TrackViewResponse(recorded=recorded)


@router.get("/analytics")
async def get_admin_analytics(
    days: int = Query(7, ge=0, le=365, description="0=barchasi, 1=bugun, 7=hafta, 30=oy"),
    session: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
) -> dict[str, Any]:
    """Full analytics overview: top viewed movies/series, active users, requests, daily trend."""
    cache_key = f"cache:stats:analytics:{days}"
    cached = await get_cache(cache_key)
    if cached:
        return cached

    data = await get_analytics_overview(session, days=days)
    await set_cache(cache_key, data, ttl_seconds=120)
    return data


@router.get("/tmdb-insights")
async def get_tmdb_insights(
    category: Literal["trending_day", "trending_week", "upcoming", "now_playing", "tv_on_the_air"] = Query("trending_week"),
    page: int = Query(1, ge=1, le=5),
    session: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
) -> dict[str, Any]:
    """Fetch TMDb trending/upcoming/premieres and cross-reference against local library and requests."""
    cache_key = f"cache:stats:tmdb_insights:{category}:{page}"
    cached = await get_cache(cache_key)
    if cached:
        return cached

    client = TMDbClient()
    raw = await client.get_feed(category=category, page=page)
    results = raw.get("results") or []

    tmdb_ids = [int(r["id"]) for r in results if r.get("id")]
    movie_map: dict[int, tuple[int, str | None]] = {}
    series_map: dict[int, int] = {}
    request_map: dict[int, tuple[int, int, str]] = {}

    if tmdb_ids:
        m_rows = (
            await session.execute(
                select(MovieModel.tmdb_id, MovieModel.id, MovieModel.short_code, MovieModel.code)
                .where(MovieModel.tmdb_id.in_(tmdb_ids))
            )
        ).all()
        for r in m_rows:
            if r.tmdb_id is not None:
                movie_map[int(r.tmdb_id)] = (r.id, r.short_code or r.code)

        s_rows = (
            await session.execute(
                select(SeriesModel.tmdb_id, SeriesModel.id).where(SeriesModel.tmdb_id.in_(tmdb_ids))
            )
        ).all()
        for r in s_rows:
            if r.tmdb_id is not None:
                series_map[int(r.tmdb_id)] = r.id

        req_rows = (
            await session.execute(
                select(
                    ContentRequestModel.tmdb_id,
                    ContentRequestModel.id,
                    ContentRequestModel.vote_count,
                    ContentRequestModel.status,
                ).where(ContentRequestModel.tmdb_id.in_(tmdb_ids))
            )
        ).all()
        for r in req_rows:
            if r.tmdb_id is not None:
                request_map[int(r.tmdb_id)] = (r.id, int(r.vote_count or 0), r.status)

    items: list[dict[str, Any]] = []
    for item in results:
        tid = item.get("id")
        if not tid:
            continue
        tid_int = int(tid)
        raw_media_type = item.get("media_type")
        if raw_media_type not in ("movie", "tv"):
            raw_media_type = "tv" if category == "tv_on_the_air" else "movie"
        norm_type = "series" if raw_media_type == "tv" else "movie"

        title = item.get("title") or item.get("name") or item.get("original_title") or item.get("original_name") or "Noma'lum"
        orig_title = item.get("original_title") or item.get("original_name")
        release_date = item.get("release_date") or item.get("first_air_date")
        release_year = int(release_date[:4]) if release_date and len(release_date) >= 4 and release_date[:4].isdigit() else None
        poster_path = item.get("poster_path")
        poster_url = f"{TMDB_IMAGE_BASE}{poster_path}" if poster_path else None

        in_library = False
        library_id: int | None = None
        library_code: str | None = None
        if norm_type == "movie" and tid_int in movie_map:
            in_library = True
            library_id, library_code = movie_map[tid_int]
        elif norm_type == "series" and tid_int in series_map:
            in_library = True
            library_id = series_map[tid_int]
            library_code = f"s_{library_id}"

        req_info = request_map.get(tid_int)
        items.append({
            "tmdb_id": tid_int,
            "media_type": norm_type,
            "title": title,
            "original_title": orig_title,
            "release_date": release_date,
            "release_year": release_year,
            "poster_url": poster_url,
            "overview": item.get("overview") or "",
            "vote_average": round(float(item.get("vote_average") or 0.0), 1),
            "vote_count": int(item.get("vote_count") or 0),
            "popularity": round(float(item.get("popularity") or 0.0), 1),
            "in_library": in_library,
            "library_id": library_id,
            "library_code": library_code,
            "is_requested": req_info is not None,
            "request_id": req_info[0] if req_info else None,
            "request_votes": req_info[1] if req_info else 0,
            "request_status": req_info[2] if req_info else None,
        })

    payload = {
        "category": category,
        "page": raw.get("page", page),
        "total_pages": min(int(raw.get("total_pages") or 1), 5),
        "total_results": int(raw.get("total_results") or len(items)),
        "items": items,
    }
    await set_cache(cache_key, payload, ttl_seconds=600)
    return payload


@router.get("/action-center")
async def get_action_center(
    session: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
) -> dict[str, Any]:
    """Consolidated daily operator checklist with real live counts and top missed searches."""
    draft_movies = (
        await session.execute(
            select(func.count(MovieModel.id)).where(MovieModel.publish_status != "published")
        )
    ).scalar() or 0
    draft_series = (
        await session.execute(
            select(func.count(SeriesModel.id)).where(SeriesModel.publish_status != "published")
        )
    ).scalar() or 0
    missing_poster_movies = (
        await session.execute(
            select(func.count(MovieModel.id)).where(
                or_(MovieModel.poster_url.is_(None), MovieModel.poster_url == "")
            )
        )
    ).scalar() or 0
    missing_trailer_movies = (
        await session.execute(
            select(func.count(MovieModel.id)).where(
                or_(MovieModel.trailer_url.is_(None), MovieModel.trailer_url == "")
            )
        )
    ).scalar() or 0
    open_reports = (
        await session.execute(
            select(func.count(ReportModel.id)).where(ReportModel.status == "pending")
        )
    ).scalar() or 0
    pending_requests = (
        await session.execute(
            select(func.count(ContentRequestModel.id)).where(ContentRequestModel.status == "pending")
        )
    ).scalar() or 0
    rejected_count = (
        await session.execute(
            select(func.count(RejectedItemModel.id)).where(RejectedItemModel.status == "rejected")
        )
    ).scalar() or 0
    donor_issues = (
        await session.execute(
            select(func.count(DonorChannelModel.id)).where(
                DonorChannelModel.is_active.is_(True),
                or_(
                    DonorChannelModel.last_status.in_(("error", "flood_wait", "blocked", "unauthorized")),
                    (DonorChannelModel.last_error.is_not(None) & (DonorChannelModel.last_error != "")),
                ),
            )
        )
    ).scalar() or 0
    missed_rows = (
        await session.execute(
            select(SearchMissLogModel)
            .order_by(desc(SearchMissLogModel.miss_count), desc(SearchMissLogModel.last_searched_at))
            .limit(8)
        )
    ).scalars().all()

    return {
        "draft_movies_count": int(draft_movies),
        "draft_series_count": int(draft_series),
        "missing_poster_movies": int(missing_poster_movies),
        "missing_trailer_movies": int(missing_trailer_movies),
        "open_reports_count": int(open_reports),
        "pending_requests_count": int(pending_requests),
        "rejected_count": int(rejected_count),
        "donor_issues_count": int(donor_issues),
        "top_missed_searches": [
            {
                "query_norm": r.query_norm,
                "query_display": r.query_display,
                "miss_count": int(r.miss_count or 0),
                "last_searched_at": r.last_searched_at.isoformat() if r.last_searched_at else None,
            }
            for r in missed_rows
        ],
    }


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@router.get("/year-review/{year}")
async def get_year_review(
    year: int,
    preview: bool = Query(False),
    session: AsyncSession = Depends(get_db_session),
    current_user: dict | None = Depends(get_current_user_optional),
) -> dict[str, Any]:
    """Return Year-End Review ('2026-yil sarhisobi') gated strictly to after New Year (Tashkent UTC+5)."""
    now_utc = _utcnow()
    unlock_at, window_end = get_year_review_window(year)
    now_tk = (now_utc if now_utc.tzinfo else now_utc.replace(tzinfo=timezone.utc)).astimezone(TASHKENT_TZ)

    preview_allowed = False
    if preview and current_user and current_user.get("user_id"):
        is_adm = (
            await session.execute(
                select(UserModel.is_admin).where(UserModel.id == int(current_user["user_id"]))
            )
        ).scalar_one_or_none()
        preview_allowed = bool(is_adm)

    if now_tk < unlock_at and not preview_allowed:
        return {
            "year": year,
            "unlocked": False,
            "auto_open": False,
            "mode": "locked",
            "unlock_at": unlock_at.isoformat(),
            "window_end": window_end.isoformat(),
            "platform": None,
            "personal": None,
        }

    auto_open = is_year_review_open(year, now_utc) or preview_allowed
    platform = await get_platform_year_review(session, year)
    personal = None
    if current_user and current_user.get("user_id"):
        personal = await get_personal_year_review(session, int(current_user["user_id"]), year)

    return {
        "year": year,
        "unlocked": True,
        "auto_open": auto_open,
        "mode": "personal" if personal and personal.get("total_items", 0) > 0 else "guest",
        "unlock_at": unlock_at.isoformat(),
        "window_end": window_end.isoformat(),
        "platform": platform,
        "personal": personal,
    }
