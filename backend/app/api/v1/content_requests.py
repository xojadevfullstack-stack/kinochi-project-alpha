"""
API v1 — Content Requests & External Movie/Series Search.
Allows users to search TMDB & Kinopoisk for movies/series not currently in the platform,
and submit requests (buyurtmalar) for admins to add them.
"""
import asyncio
import datetime
import logging
import math
import re
from typing import Literal
import httpx
from fastapi import APIRouter, Depends, Query, Request, HTTPException, status
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import select, or_, func, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db_session, get_current_admin
from app.api.limiter import limiter
from app.core.config import settings
from app.core.cache import get_cache, set_cache
from app.infrastructure.db.models.content_request import ContentRequestModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import SeriesModel
from app.infrastructure.external.tmdb_client import TMDbClient
from app.infrastructure.external.translator import translator_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/content-requests", tags=["content-requests"])


# ── Pydantic Schemas ──────────────────────────────────────────────────

class ExternalSearchResultItem(BaseModel):
    tmdb_id: int | None = None
    kinopoisk_id: int | None = None
    title: str
    original_title: str | None = None
    media_type: Literal["movie", "series"] = "movie"
    release_year: int | None = None
    poster_url: str | None = None
    overview: str | None = None
    vote_average: float | None = None
    in_library: bool = False
    library_code: str | None = None  # movie code or s_{series_id}
    library_id: int | None = None
    request_count: int = 0
    is_requested: bool = False


class ExternalSearchResponse(BaseModel):
    query: str
    total: int
    results: list[ExternalSearchResultItem]


class ContentRequestCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    original_title: str | None = Field(None, max_length=255)
    media_type: Literal["movie", "series"] = "movie"
    release_year: int | None = None
    poster_url: str | None = Field(None, max_length=1024)
    overview: str | None = None
    tmdb_id: int | None = None
    kinopoisk_id: int | None = None
    preferred_language: Literal["uz", "ru", "sub", "any"] = "uz"
    user_contact: str | None = Field(None, max_length=255)
    telegram_user_id: int | None = None


class ContentRequestResponse(BaseModel):
    id: int
    title: str
    original_title: str | None = None
    media_type: str
    release_year: int | None = None
    poster_url: str | None = None
    overview: str | None = None
    tmdb_id: int | None = None
    kinopoisk_id: int | None = None
    preferred_language: str
    vote_count: int
    status: str
    created_at: str
    admin_notes: str | None = None
    user_contact: str | None = None

    model_config = ConfigDict(from_attributes=True)


class ContentRequestListResponse(BaseModel):
    total: int
    items: list[ContentRequestResponse]


# ── Helper for Kinopoisk Search ───────────────────────────────────────

async def search_kinopoisk(query: str, limit: int = 5) -> list[dict]:
    """Search Kinopoisk Unofficial API if API key is configured."""
    kp_key = getattr(settings, "KINOPOISK_API_KEY", "").strip()
    if not kp_key:
        return []

    cache_key = f"cache:kp:search:{query.lower()}"
    cached = await get_cache(cache_key)
    if cached is not None:
        return cached

    url = "https://kinopoiskapiunofficial.tech/api/v2.1/films/search-by-keyword"
    headers = {"X-API-KEY": kp_key, "Accept": "application/json"}
    params = {"keyword": query, "page": 1}

    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.get(url, headers=headers, params=params)
            if resp.status_code == 200:
                data = resp.json()
                films = data.get("films", [])[:limit]
                results = []
                for f in films:
                    film_id = f.get("filmId")
                    title = f.get("nameRu") or f.get("nameEn") or "Nomsiz"
                    year_raw = f.get("year")
                    try:
                        year = int(year_raw) if year_raw and str(year_raw).isdigit() else None
                    except Exception:
                        year = None
                    results.append({
                        "kinopoisk_id": film_id,
                        "title": title,
                        "original_title": f.get("nameEn"),
                        "media_type": "series" if "сериал" in str(f.get("description", "")).lower() else "movie",
                        "release_year": year,
                        "poster_url": f.get("posterUrlPreview") or f.get("posterUrl"),
                        "overview": f.get("description"),
                        "vote_average": float(f.get("rating")) if f.get("rating") and str(f.get("rating")).replace(".", "", 1).isdigit() else None,
                    })
                await set_cache(cache_key, results, 300)
                return results
    except Exception as e:
        logger.warning(f"Kinopoisk search failed: {e}")
    return []


# ── Endpoints ─────────────────────────────────────────────────────────

_TRASH_TITLE_RE = re.compile(
    r"(?:\b(?:porn|porno|xxx|hentai|erotic|erotica|sex\s+parody|porn\s+parody|"
    r"step\s+daughter|stepsister|stepmom|naughty\s+america|brazzers|"
    r"official\s+podcast|podcast|making\s+of|how\s+.+\s+was\s+made|"
    r"behind\s+the\s+scenes|vip\s+challenge|table\s+read|blooper|bloopers|"
    r"gag\s+reel|featurette|promo\s+special|fireplace|yule\s+log|in\s+conversation)\b|"
    r"как\s+создавался|как\s+создавалась|фильм\s+о\s+фильме|за\s+кадром|о\s+сериале|камин|벽난로|이야기)",
    re.IGNORECASE,
)


def _looks_uzbek_query(q: str) -> bool:
    """Detect Uzbek Latin apostrophes or Uzbek Cyrillic characters."""
    return any(ch in "ўқғҳЎҚҒҲ'’‘ʻʼ" for ch in q)


def _normalize_tmdb_item(item: dict, default_type: Literal["movie", "series"]) -> dict:
    raw_ct = item.get("content_type")
    if raw_ct in ("series", "tv"):
        m_type: Literal["movie", "series"] = "series"
    elif raw_ct == "movie":
        m_type = "movie"
    else:
        m_type = default_type
    return {
        "tmdb_id": item.get("tmdb_id") or item.get("id"),
        "title": item.get("title") or "Nomsiz",
        "original_title": item.get("original_title"),
        "media_type": m_type,
        "release_year": item.get("release_year"),
        "release_date": item.get("release_date") or "",
        "poster_url": item.get("poster_url"),
        "overview": item.get("overview"),
        "vote_average": item.get("vote_average"),
        "vote_count": int(item.get("vote_count") or 0),
        "popularity": float(item.get("popularity") or 0.0),
        "adult": bool(item.get("adult", False)),
    }


def _is_trash_external_item(item: dict, query_lower: str, strict_poster: bool = False) -> bool:
    """Drop adult content, podcasts/making-of/fireplace fluff, junk ratings, and posterless obscure entries."""
    if item.get("adult"):
        return True
    combined = f"{item.get('title') or ''} {item.get('original_title') or ''}".strip()
    if combined and _TRASH_TITLE_RE.search(combined):
        if not any(kw in query_lower for kw in ("podcast", "making", "behind", "parody", "xxx", "porn", "fireplace")):
            return True
    vote_avg = float(item.get("vote_average") or 0.0)
    vote_cnt = int(item.get("vote_count") or 0)
    if not item.get("poster_url") and vote_avg == 0.0 and vote_cnt == 0:
        return True
    if strict_poster and not item.get("poster_url") and vote_cnt < 10:
        return True
    if 0.0 < vote_avg < 3.0 and vote_cnt < 25:
        return True
    return False


def _score_external_item(item: dict, query_terms: list[str], current_year: int) -> float:
    title_l = (item.get("title") or "").strip().lower()
    orig_l = (item.get("original_title") or "").strip().lower()
    score = 0.0
    for term in query_terms:
        tl = term.strip().lower()
        if not tl:
            continue
        if title_l == tl or orig_l == tl:
            score = max(score, 1000.0)
        elif title_l == f"the {tl}" or orig_l == f"the {tl}":
            score = max(score, 900.0)
        elif title_l.startswith(tl) or orig_l.startswith(tl):
            score = max(score, 400.0)
        elif tl in title_l or tl in orig_l:
            score = max(score, 150.0)
    if item.get("poster_url"):
        score += 40.0
    vote_cnt = int(item.get("vote_count") or 0)
    vote_avg = float(item.get("vote_average") or 0.0)
    pop = float(item.get("popularity") or 0.0)
    score += math.log1p(max(vote_cnt, 0)) * 18.0 + min(max(pop, 0.0), 200.0) * 0.4
    if vote_cnt >= 5:
        score += vote_avg * 2.0
    elif vote_cnt == 0 and vote_avg == 0.0:
        score -= 30.0
    rel_year = item.get("release_year")
    if isinstance(rel_year, int) and rel_year > current_year + 2 and vote_cnt == 0:
        score -= 60.0
    return score


def _dedupe_append(target: list[dict], items: list[dict], seen: set[tuple[str, int | str]]) -> None:
    for it in items:
        key = (it["media_type"], it.get("tmdb_id") or it["title"].lower())
        if key not in seen:
            seen.add(key)
            target.append(it)


@router.get("/external-search", response_model=ExternalSearchResponse)
@limiter.limit("60/minute")
async def external_search(
    request: Request,
    q: str = Query(..., min_length=1, max_length=100, description="Kino yoki serial nomi"),
    media_type: Literal["all", "movie", "series"] = Query("all", description="Kontent turi"),
    limit: int = Query(15, ge=1, le=30),
    db: AsyncSession = Depends(get_db_session),
):
    """
    Search TMDB & Kinopoisk databases for movies/series.
    Supports Uzbek queries by expanding via EN/RU translation when direct hits are scarce,
    filters adult/trash entries, ranks by relevance & popularity, and translates titles to Uzbek.
    Cross-checks with local database to see if already present in library,
    and returns vote/request status so users can request missing ones.
    """
    clean_q = q.strip()
    if not clean_q:
        return ExternalSearchResponse(query=q, total=0, results=[])

    cache_key = f"cache:ext_search:v6:{media_type}:{clean_q.lower()}:{limit}"
    cached = await get_cache(cache_key)
    if cached:
        return cached

    tmdb = TMDbClient()
    raw_results: list[dict] = []
    seen_raw: set[tuple[str, int | str]] = set()

    async def _fetch_tmdb_pair(search_q: str) -> tuple[list[dict], list[dict]]:
        tasks = []
        kinds: list[Literal["movie", "series"]] = []
        if media_type in ("all", "movie"):
            tasks.append(tmdb.search(search_q, content_type="movie"))
            kinds.append("movie")
        if media_type in ("all", "series"):
            tasks.append(tmdb.search(search_q, content_type="tv"))
            kinds.append("series")
        batches = await asyncio.gather(*tasks, return_exceptions=True)
        movies_out: list[dict] = []
        tv_out: list[dict] = []
        for kind, batch in zip(kinds, batches):
            if isinstance(batch, BaseException):
                logger.error(f"Error querying TMDB ({kind}) for '{search_q}': {batch}")
                continue
            for item in batch[:limit]:
                norm = _normalize_tmdb_item(item, kind)
                if norm["media_type"] == "series":
                    tv_out.append(norm)
                else:
                    movies_out.append(norm)
        return movies_out, tv_out

    def _interleave(movies_list: list[dict], tv_list: list[dict]) -> list[dict]:
        if media_type != "all":
            return [*movies_list, *tv_list]
        out: list[dict] = []
        for idx in range(max(len(movies_list), len(tv_list))):
            if idx < len(movies_list):
                out.append(movies_list[idx])
            if idx < len(tv_list):
                out.append(tv_list[idx])
        return out

    # 1. Direct TMDB search (movie & tv in parallel)
    direct_movies, direct_tv = await _fetch_tmdb_pair(clean_q)
    is_uz_query = _looks_uzbek_query(clean_q)

    # 1b. Expand Uzbek/Cyrillic/translit queries into EN/RU when direct hits are scarce or Uzbek
    alt_queries: list[str] = []
    alt_movies: list[dict] = []
    alt_tv: list[dict] = []
    if not clean_q.isdigit() and (len(direct_movies) + len(direct_tv) < 5 or is_uz_query):
        try:
            alt_queries = await translator_service.translate_search_queries_for_tmdb(clean_q)
        except Exception as e:
            logger.warning(f"Query translation failed for '{clean_q}': {e}")
            alt_queries = []
        if alt_queries:
            alt_pairs = await asyncio.gather(
                *(_fetch_tmdb_pair(aq) for aq in alt_queries[:2]),
                return_exceptions=True,
            )
            for pair in alt_pairs:
                if isinstance(pair, tuple):
                    alt_movies.extend(pair[0])
                    alt_tv.extend(pair[1])

    # Interleave movies and series so movies never starve series under [:limit],
    # and keep translated hits ahead of stray direct matches for Uzbek queries.
    if is_uz_query or not (direct_movies or direct_tv):
        _dedupe_append(raw_results, _interleave(alt_movies, alt_tv), seen_raw)
        _dedupe_append(raw_results, _interleave(direct_movies, direct_tv), seen_raw)
    else:
        _dedupe_append(raw_results, _interleave(direct_movies, direct_tv), seen_raw)
        _dedupe_append(raw_results, _interleave(alt_movies, alt_tv), seen_raw)

    # Drop adult, podcast/making-of/fireplace fluff, junk ratings, and posterless obscure items
    q_lower = clean_q.lower()
    has_rich_poster_or_votes = any(r.get("poster_url") or (r.get("vote_count") or 0) >= 10 for r in raw_results)
    raw_results = [
        r for r in raw_results if not _is_trash_external_item(r, q_lower, strict_poster=has_rich_poster_or_votes)
    ]

    # Rank by relevance & popularity when TMDB popularity/vote signals exist
    has_real_signals = any((r.get("vote_count") or 0) > 0 or (r.get("popularity") or 0.0) > 0.0 for r in raw_results)
    if has_real_signals:
        query_terms = [clean_q, *alt_queries[:2]]
        current_year = datetime.datetime.now().year
        raw_results.sort(
            key=lambda r: _score_external_item(r, query_terms, current_year),
            reverse=True,
        )

        # Expand official TMDB franchise collections for top matching movies (e.g. Boyka -> Undisputed 1-4)
        if media_type in ("all", "movie"):
            top_movie_ids = [
                r["tmdb_id"] for r in raw_results if r["media_type"] == "movie" and r.get("tmdb_id")
            ][:2]
            if top_movie_ids:
                details_list = await asyncio.gather(
                    *(tmdb.get_details(mid, kind="movie") for mid in top_movie_ids),
                    return_exceptions=True,
                )
                collection_ids: list[int] = []
                for det in details_list:
                    if isinstance(det, dict):
                        btc = det.get("belongs_to_collection")
                        cid = btc.get("id") if isinstance(btc, dict) else None
                        if cid and cid not in collection_ids:
                            collection_ids.append(cid)
                if collection_ids:
                    col_list = await asyncio.gather(
                        *(tmdb.get_collection_details(cid) for cid in collection_ids[:2]),
                        return_exceptions=True,
                    )
                    franchise_parts: list[dict] = []
                    for col in col_list:
                        if not isinstance(col, dict):
                            continue
                        for part in col.get("parts") or []:
                            norm = _normalize_tmdb_item(part, "movie")
                            if not _is_trash_external_item(norm, q_lower, strict_poster=has_rich_poster_or_votes):
                                franchise_parts.append(norm)
                    if franchise_parts:
                        franchise_ids = {fp["tmdb_id"] for fp in franchise_parts if fp.get("tmdb_id")}
                        _dedupe_append(raw_results, franchise_parts, seen_raw)
                        raw_results.sort(
                            key=lambda r: _score_external_item(r, query_terms, current_year)
                            + (300.0 if r["media_type"] == "movie" and r.get("tmdb_id") in franchise_ids else 0.0),
                            reverse=True,
                        )

        # Keep the top relevant `limit` items, then present them newest -> oldest
        selected_raw = raw_results[:limit]
        selected_raw.sort(
            key=lambda r: (
                int(r.get("release_year") or 0),
                r.get("release_date") or "",
                float(r.get("popularity") or 0.0),
                int(r.get("vote_count") or 0),
            ),
            reverse=True,
        )
        raw_results = selected_raw

    # 2. Kinopoisk Search if needed
    if len(raw_results) < 5:
        kp_res = await search_kinopoisk(clean_q, limit=5)
        for kp in kp_res:
            # avoid duplicates if title matches
            if not any(r["title"].lower() == kp["title"].lower() for r in raw_results):
                raw_results.append(kp)

    if not raw_results:
        res = ExternalSearchResponse(query=clean_q, total=0, results=[])
        return res

    # 3. Cross-reference with internal database
    tmdb_ids = [r["tmdb_id"] for r in raw_results if r.get("tmdb_id")]

    # Check movies (published only so pending items don't falsely appear in library)
    local_movies_map: dict[int, MovieModel] = {}
    if tmdb_ids:
        m_stmt = select(MovieModel).where(
            MovieModel.tmdb_id.in_(tmdb_ids),
            MovieModel.publish_status == "published",
        )
        m_res = await db.execute(m_stmt)
        for m in m_res.scalars().all():
            if m.tmdb_id:
                local_movies_map[m.tmdb_id] = m

    # Check series (published only so pending items don't falsely appear in library)
    local_series_map: dict[int, SeriesModel] = {}
    if tmdb_ids:
        s_stmt = select(SeriesModel).where(
            SeriesModel.tmdb_id.in_(tmdb_ids),
            SeriesModel.publish_status == "published",
        )
        s_res = await db.execute(s_stmt)
        for s in s_res.scalars().all():
            if s.tmdb_id:
                local_series_map[s.tmdb_id] = s

    # Check existing user requests
    requests_map: dict[int, ContentRequestModel] = {}
    if tmdb_ids:
        req_stmt = select(ContentRequestModel).where(
            ContentRequestModel.tmdb_id.in_(tmdb_ids),
            ContentRequestModel.status.in_(["pending", "in_review"]),
        )
        req_res = await db.execute(req_stmt)
        for req_item in req_res.scalars().all():
            if req_item.tmdb_id:
                requests_map[req_item.tmdb_id] = req_item

    # Build final items
    final_items: list[ExternalSearchResultItem] = []
    seen_unique: set[str] = set()

    for item in raw_results:
        t_id = item.get("tmdb_id")
        m_type = item.get("media_type", "movie")
        u_key = f"{m_type}:{t_id or item.get('title')}"
        if u_key in seen_unique:
            continue
        seen_unique.add(u_key)

        in_lib = False
        lib_code = None
        lib_id = None
        display_title = item.get("title") or "Nomsiz"
        orig_title = item.get("original_title")

        if t_id and m_type == "movie" and t_id in local_movies_map:
            in_lib = True
            lib_code = local_movies_map[t_id].code
            lib_id = local_movies_map[t_id].id
            if local_movies_map[t_id].title:
                display_title = local_movies_map[t_id].title
        elif t_id and m_type == "series" and t_id in local_series_map:
            in_lib = True
            lib_code = f"s_{local_series_map[t_id].id}"
            lib_id = local_series_map[t_id].id
            if local_series_map[t_id].title:
                display_title = local_series_map[t_id].title

        req_count = 0
        is_req = False
        if t_id and t_id in requests_map:
            req_count = requests_map[t_id].vote_count
            is_req = True

        final_items.append(
            ExternalSearchResultItem(
                tmdb_id=t_id,
                kinopoisk_id=item.get("kinopoisk_id"),
                title=display_title,
                original_title=orig_title,
                media_type=m_type,
                release_year=item.get("release_year"),
                poster_url=item.get("poster_url"),
                overview=item.get("overview"),
                vote_average=item.get("vote_average"),
                in_library=in_lib,
                library_code=lib_code,
                library_id=lib_id,
                request_count=req_count,
                is_requested=is_req,
            )
        )

    trimmed_items = final_items[:limit]

    # Batch-translate titles for items not already in our Uzbek DB
    to_translate = [
        {
            "key": f"{it.media_type}:{it.tmdb_id or it.kinopoisk_id or idx}",
            "title": it.title,
            "original_title": it.original_title,
        }
        for idx, it in enumerate(trimmed_items)
        if not it.in_library
    ]
    if to_translate:
        try:
            uz_map = await translator_service.translate_titles_batch_to_uzbek(to_translate)
            for idx, it in enumerate(trimmed_items):
                if it.in_library:
                    continue
                k = f"{it.media_type}:{it.tmdb_id or it.kinopoisk_id or idx}"
                uz_title = uz_map.get(k)
                if uz_title and "{" not in uz_title and "}" not in uz_title:
                    if not it.original_title:
                        it.original_title = it.title
                    it.title = uz_title
        except Exception as e:
            logger.warning(f"Batch Uzbek title translation skipped for '{clean_q}': {e}")

    response = ExternalSearchResponse(
        query=clean_q,
        total=len(trimmed_items),
        results=trimmed_items,
    )

    # Cache for 2 minutes
    await set_cache(cache_key, response.model_dump(mode="json"), 120)
    return response


@router.post("", status_code=status.HTTP_201_CREATED)
@limiter.limit("15/minute")
async def create_or_vote_content_request(
    request: Request,
    payload: ContentRequestCreate,
    db: AsyncSession = Depends(get_db_session),
):
    """
    Submit a request to add a missing movie or series.
    If the movie is already requested, increments the vote count.
    """
    clean_title = (payload.title or "").strip()
    if payload.tmdb_id and (not clean_title or clean_title.startswith("TMDb #")):
        try:
            tmdb_client = TMDbClient()
            kind = "tv" if payload.media_type == "series" else "movie"
            details = await tmdb_client.get_details(payload.tmdb_id, kind=kind)
            if details:
                clean_title = details.get("title") or clean_title
                if not payload.original_title:
                    payload.original_title = details.get("original_title")
                if not payload.release_year:
                    payload.release_year = details.get("release_year")
                if not payload.poster_url:
                    payload.poster_url = details.get("poster_url")
                if not payload.overview:
                    payload.overview = details.get("overview")
        except Exception as e:
            logger.warning(f"Error pre-enriching request from tmdb #{payload.tmdb_id}: {e}")

    if not clean_title:
        clean_title = f"TMDb #{payload.tmdb_id}" if payload.tmdb_id else ""
        if not clean_title:
            raise HTTPException(status_code=400, detail="Film yoki serial nomi kiritilishi shart")

    # Check IP
    ip = request.client.host if request.client else None

    # Check if this item is already requested and pending/in_review
    existing_request: ContentRequestModel | None = None

    if payload.tmdb_id:
        stmt = select(ContentRequestModel).where(
            ContentRequestModel.tmdb_id == payload.tmdb_id,
            ContentRequestModel.media_type == payload.media_type,
            ContentRequestModel.status.in_(["pending", "in_review"]),
        ).limit(1)
        res = await db.execute(stmt)
        existing_request = res.scalar_one_or_none()

    if not existing_request:
        # Check by exact title and year
        conditions = [func.lower(ContentRequestModel.title) == clean_title.lower()]
        if payload.release_year:
            conditions.append(ContentRequestModel.release_year == payload.release_year)
        conditions.append(ContentRequestModel.media_type == payload.media_type)
        conditions.append(ContentRequestModel.status.in_(["pending", "in_review"]))

        stmt = select(ContentRequestModel).where(*conditions).limit(1)
        res = await db.execute(stmt)
        existing_request = res.scalar_one_or_none()

    voter_id = str(payload.telegram_user_id or payload.user_contact or ip or "anon")

    if existing_request:
        # Check if this voter already voted to prevent duplicate/rapid spam clicking
        voter_cache_key = f"cache:voted:content_req:{existing_request.id}:{voter_id}"
        already_voted = await get_cache(voter_cache_key)
        if already_voted:
            return {
                "success": True,
                "message": f"Siz bu filmga allaqachon ovoz bergansiz! Jami ovozlar soni: {existing_request.vote_count}.",
                "request_id": existing_request.id,
                "vote_count": existing_request.vote_count,
                "already_voted": True,
                "is_new": False,
            }

        # If existing request has placeholder title or missing poster, enrich it now
        if existing_request.tmdb_id and (existing_request.title.startswith("TMDb #") or not existing_request.poster_url):
            try:
                tmdb_client = TMDbClient()
                kind = "tv" if existing_request.media_type == "series" else "movie"
                details = await tmdb_client.get_details(existing_request.tmdb_id, kind=kind)
                if details:
                    existing_request.title = details.get("title") or existing_request.title
                    existing_request.original_title = details.get("original_title") or existing_request.original_title
                    existing_request.release_year = details.get("release_year") or existing_request.release_year
                    existing_request.poster_url = details.get("poster_url") or existing_request.poster_url
                    existing_request.overview = details.get("overview") or existing_request.overview
            except Exception as e:
                logger.warning(f"Error enriching existing request #{existing_request.id}: {e}")

        existing_request.vote_count += 1
        if payload.user_contact and not existing_request.user_contact:
            existing_request.user_contact = payload.user_contact
        if payload.telegram_user_id and not existing_request.telegram_user_id:
            existing_request.telegram_user_id = payload.telegram_user_id

        await db.commit()
        await db.refresh(existing_request)
        # Lock vote for 30 days
        await set_cache(voter_cache_key, 1, 86400 * 30)

        return {
            "success": True,
            "message": f"Bu kontent avval so'ralgan! Ovozlar soni {existing_request.vote_count} taga yetdi.",
            "request_id": existing_request.id,
            "vote_count": existing_request.vote_count,
            "already_voted": False,
            "is_new": False,
        }

    # Auto-enrich details from TMDb if tmdb_id is present and title is placeholder or missing metadata
    final_title = clean_title
    final_orig_title = payload.original_title
    final_year = payload.release_year
    final_poster = payload.poster_url
    final_overview = payload.overview

    if payload.tmdb_id and (final_title.startswith("TMDb #") or not final_poster or not final_year):
        try:
            tmdb_client = TMDbClient()
            kind = "tv" if payload.media_type == "series" else "movie"
            details = await tmdb_client.get_details(payload.tmdb_id, kind=kind)
            if details:
                if final_title.startswith("TMDb #") or not final_title:
                    final_title = details.get("title") or final_title
                if not final_orig_title:
                    final_orig_title = details.get("original_title")
                if not final_year:
                    final_year = details.get("release_year")
                if not final_poster:
                    final_poster = details.get("poster_url")
                if not final_overview:
                    final_overview = details.get("overview")
        except Exception as e:
            logger.warning(f"Error enriching new request tmdb #{payload.tmdb_id}: {e}")

    # Create new request
    new_request = ContentRequestModel(
        title=final_title,
        original_title=final_orig_title,
        media_type=payload.media_type,
        release_year=final_year,
        poster_url=final_poster,
        overview=final_overview,
        tmdb_id=payload.tmdb_id,
        kinopoisk_id=payload.kinopoisk_id,
        preferred_language=payload.preferred_language,
        user_contact=payload.user_contact,
        telegram_user_id=payload.telegram_user_id,
        ip_address=ip,
        vote_count=1,
        status="pending",
    )
    db.add(new_request)
    await db.commit()
    await db.refresh(new_request)

    # Lock voter in cache for 30 days
    new_voter_cache_key = f"cache:voted:content_req:{new_request.id}:{voter_id}"
    await set_cache(new_voter_cache_key, 1, 86400 * 30)

    return {
        "success": True,
        "message": "So'rovingiz muvaffaqiyatli qabul qilindi! Tez orada platformaga qo'shish choralari ko'riladi.",
        "request_id": new_request.id,
        "vote_count": new_request.vote_count,
        "already_voted": False,
        "is_new": True,
    }


@router.get("", response_model=ContentRequestListResponse)
@limiter.limit("60/minute")
async def list_content_requests(
    request: Request,
    status_filter: str | None = Query(None, alias="status"),
    sort: Literal["votes", "recent"] = Query("votes"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db_session),
):
    """
    List user movie & series requests.
    Supports sorting by most voted or most recent.
    """
    stmt = select(ContentRequestModel)
    if status_filter and status_filter != "all":
        stmt = stmt.where(ContentRequestModel.status == status_filter)
    elif not status_filter:
        stmt = stmt.where(ContentRequestModel.status.in_(["pending", "in_review"]))

    if sort == "votes":
        stmt = stmt.order_by(desc(ContentRequestModel.vote_count), desc(ContentRequestModel.created_at))
    else:
        stmt = stmt.order_by(desc(ContentRequestModel.created_at))

    # Total count
    count_stmt = select(func.count(ContentRequestModel.id))
    if status_filter and status_filter != "all":
        count_stmt = count_stmt.where(ContentRequestModel.status == status_filter)
    elif not status_filter:
        count_stmt = count_stmt.where(ContentRequestModel.status.in_(["pending", "in_review"]))

    total_res = await db.execute(count_stmt)
    total = total_res.scalar_one()

    # Paginate
    stmt = stmt.offset(offset).limit(limit)
    res = await db.execute(stmt)
    items = res.scalars().all()

    formatted_items = [
        ContentRequestResponse(
            id=item.id,
            title=item.title,
            original_title=item.original_title,
            media_type=item.media_type,
            release_year=item.release_year,
            poster_url=item.poster_url,
            overview=item.overview,
            tmdb_id=item.tmdb_id,
            kinopoisk_id=item.kinopoisk_id,
            preferred_language=item.preferred_language,
            vote_count=item.vote_count,
            status=item.status,
            created_at=item.created_at.isoformat() if item.created_at else "",
            admin_notes=item.admin_notes,
            user_contact=item.user_contact,
        )
        for item in items
    ]

    return ContentRequestListResponse(total=total, items=formatted_items)


class ContentRequestAdminUpdate(BaseModel):
    status: Literal["pending", "in_review", "completed", "rejected"] | None = None
    admin_notes: str | None = None
    linked_content_code: str | None = None


@router.patch("/{request_id}")
async def admin_update_content_request(
    request_id: int,
    payload: ContentRequestAdminUpdate,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """Update request status, add admin notes, or bridge to uploaded content (Admin only)."""
    stmt = select(ContentRequestModel).where(ContentRequestModel.id == request_id)
    res = await db.execute(stmt)
    item = res.scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="So'rov topilmadi")

    prev_status = item.status
    if payload.status:
        item.status = payload.status
    if payload.admin_notes is not None:
        item.admin_notes = payload.admin_notes
    if payload.linked_content_code:
        item.status = "completed"
        bridge_note = f"Yuklandi: {payload.linked_content_code}"
        if not item.admin_notes:
            item.admin_notes = bridge_note
        elif bridge_note not in item.admin_notes:
            item.admin_notes = f"{item.admin_notes} | {bridge_note}"

    await db.commit()
    await db.refresh(item)
    if prev_status != "completed" and item.status == "completed" and item.telegram_user_id:
        from app.core.request_fulfillment import notify_request_completed
        await notify_request_completed(
            telegram_user_id=item.telegram_user_id,
            title=item.title,
            media_type=item.media_type,
            code=payload.linked_content_code,
        )
    return {
        "success": True,
        "message": "So'rov muvaffaqiyatli yangilandi va kontentga ulandi",
        "item": {
            "id": item.id,
            "status": item.status,
            "admin_notes": item.admin_notes,
        }
    }


@router.delete("/{request_id}")
async def admin_delete_content_request(
    request_id: int,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """Delete a content request (Admin only)."""
    stmt = select(ContentRequestModel).where(ContentRequestModel.id == request_id)
    res = await db.execute(stmt)
    item = res.scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="So'rov topilmadi")
    await db.delete(item)
    await db.commit()
    return {"success": True, "message": "So'rov muvaffaqiyatli o'chirildi"}
