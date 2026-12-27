"""
Content Lookup API endpoints (Admin only).
Allows searching TMDb and fetching movie/series metadata.
"""
from typing import Any, Literal
import logging
from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

logger = logging.getLogger(__name__)

from app.api.deps import get_current_admin, get_db_session
from app.api.limiter import limiter
from app.infrastructure.external.tmdb_client import tmdb_client
from app.infrastructure.external.translator import translator_service
from app.infrastructure.external.genre_mapper import map_tmdb_genres
from app.infrastructure.db.models.category import CategoryModel

router = APIRouter(prefix="/content-lookup", tags=["content-lookup"])


@router.get("/search")
@limiter.limit("30/minute")
async def search_content(
    request: Request,
    q: str | None = Query(None, description="Movie or series title to search"),
    query: str | None = Query(None, description="Alias for q"),
    type: str | None = Query(None, description="Type of content: movie, tv, series, anime, dorama, multfilm"),
    content_type: str | None = Query(None, description="Type of content: movie, tv, series, anime, dorama, multfilm"),
    admin: dict = Depends(get_current_admin),
) -> list[dict[str, Any]]:
    """Search for movies or TV series on TMDb."""
    if not tmdb_client.api_key:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="TMDb API kaliti serverda sozlanmagan (backend/.env faylida TMDB_API_KEY ko'rsatilib, backend qayta ishga tushirilishi kerak).",
        )

    search_query = (q or query or "").strip()
    if not search_query:
        return []
    ctype = content_type or type or "movie"
    results = await tmdb_client.search(query=search_query, content_type=ctype)
    return results


@router.get("/details/{content_type}/{tmdb_id}")
@limiter.limit("30/minute")
async def get_content_details(
    request: Request,
    content_type: str,
    tmdb_id: int,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
) -> dict[str, Any]:
    """Fetch complete metadata for a movie or series from TMDb, with Uzbek translation."""
    if not tmdb_client.api_key:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="TMDb API kaliti serverda sozlanmagan (backend/.env faylida TMDB_API_KEY ko'rsatilishi kerak).",
        )

    ctype = "tv" if content_type in ("tv", "series") else "movie"
    details = await tmdb_client.get_details(tmdb_id=tmdb_id, content_type=ctype)
    if not details:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="TMDb ma'lumotlari topilmadi yoki xizmat vaqtincha javob bermayapti.",
        )

    # 1. Translate overview to Uzbek (never leak untranslated Russian prose)
    from app.infrastructure.external.translator import contains_cyrillic_prose
    raw_overview = details.get("overview") or ""
    translated_desc, is_translated = await translator_service.translate_to_uzbek(raw_overview)
    if not is_translated and contains_cyrillic_prose(translated_desc):
        details["description"] = ""
        details["is_translated"] = False
    else:
        details["description"] = translated_desc
        details["is_translated"] = is_translated

    # 2. Translate title to Uzbek
    raw_title = details.get("title") or ""
    orig_title = details.get("original_title") or ""
    en_title = details.get("title_en") or ""
    translated_title, is_title_translated = await translator_service.translate_title_to_uzbek(
        raw_title, orig_title, en_title=en_title
    )
    details["uz_title"] = translated_title or en_title or raw_title
    details["raw_title"] = raw_title
    details["original_title"] = orig_title
    details["en_title"] = en_title
    details["title"] = translated_title if translated_title else (en_title or raw_title)
    details["is_title_translated"] = is_title_translated

    # 3. Ensure director and cast are Latin
    from app.infrastructure.external.translator import cyrillic_to_latin
    if details.get("director") and any('\u0400' <= c <= '\u04FF' for c in details["director"]):
        details["director"] = cyrillic_to_latin(details["director"])
    if details.get("cast") and any('\u0400' <= c <= '\u04FF' for c in details["cast"]):
        details["cast"] = cyrillic_to_latin(details["cast"])

    # 4. Map genres to Uzbek
    uz_genres = map_tmdb_genres(details.get("genres_raw", []))
    details["genres"] = ", ".join(uz_genres) if uz_genres else details.get("genres_str", "")

    # 5. Ensure valid release_year and year
    import datetime
    current_year = datetime.datetime.now().year
    rel_year = details.get("release_year")
    if not rel_year or not isinstance(rel_year, int) or rel_year < 1880 or rel_year > current_year + 5:
        details["release_year"] = current_year
    details["year"] = details["release_year"]

    # 6. Match category IDs from database
    suggested_category_ids: list[int] = []
    is_anime_content = content_type == "anime" or "anime" in (details.get("title") or "").lower() or "anime" in (details.get("original_title") or "").lower()
    if uz_genres or is_anime_content:
        try:
            stmt = select(CategoryModel.id, CategoryModel.name)
            res = await db.execute(stmt)
            for cat_id, cat_name in res.all():
                if is_anime_content and cat_name in ("Animatsiya", "Multfilm"):
                    continue
                if cat_name in uz_genres:
                    suggested_category_ids.append(cat_id)
                if is_anime_content and cat_name.lower() == "anime" and cat_id not in suggested_category_ids:
                    suggested_category_ids.append(cat_id)
        except Exception as e:
            logger.warning(f"Kategoriyalarni qidirishda xatolik: {e}")
    details["suggested_category_ids"] = suggested_category_ids

    return details


@router.get("/duplicates")
@limiter.limit("60/minute")
async def check_duplicates(
    request: Request,
    title: str = Query(..., min_length=1, description="Title to search for duplicates"),
    tmdb_id: int | None = Query(None, description="TMDb ID to check exact match"),
    original_title: str | None = Query(None, description="Original title to check"),
    year: int | None = Query(None, description="Release year"),
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
) -> dict[str, list[dict[str, Any]]]:
    """Check database for exact and similar existing movies or series."""
    from sqlalchemy import or_
    from app.infrastructure.db.models.movie import MovieModel
    from app.infrastructure.db.models.series import SeriesModel

    exact_matches: list[dict[str, Any]] = []
    similar_matches: list[dict[str, Any]] = []
    exact_movie_ids: set[int] = set()
    exact_series_ids: set[int] = set()

    # 1. Exact match by tmdb_id
    if tmdb_id:
        m_stmt = select(MovieModel).where(MovieModel.tmdb_id == tmdb_id)
        m_res = await db.execute(m_stmt)
        for m in m_res.scalars().all():
            exact_matches.append({
                "type": "movie",
                "id": m.id,
                "title": m.title,
                "code": m.code,
                "release_year": m.release_year,
                "tmdb_id": m.tmdb_id,
                "match_reason": "tmdb_id",
            })
            exact_movie_ids.add(m.id)

        s_stmt = select(SeriesModel).where(SeriesModel.tmdb_id == tmdb_id)
        s_res = await db.execute(s_stmt)
        for s in s_res.scalars().all():
            exact_matches.append({
                "type": "series",
                "id": s.id,
                "title": s.title,
                "code": f"s_{s.id}",
                "release_year": s.release_year,
                "tmdb_id": s.tmdb_id,
                "match_reason": "tmdb_id",
            })
            exact_series_ids.add(s.id)

    # 2. Similar matches by title or original_title
    clean_title = title.strip()
    title_terms = [clean_title]
    if original_title and original_title.strip() and original_title.strip().lower() != clean_title.lower():
        title_terms.append(original_title.strip())

    # Search in movies
    movie_conds = []
    for t in title_terms:
        movie_conds.append(MovieModel.title.ilike(f"%{t}%"))
        movie_conds.append(MovieModel.original_title.ilike(f"%{t}%"))

    sim_m_stmt = select(MovieModel).where(or_(*movie_conds)).limit(10)
    sim_m_res = await db.execute(sim_m_stmt)
    for m in sim_m_res.scalars().all():
        if m.id not in exact_movie_ids:
            is_exact_title = (
                m.title.lower() == clean_title.lower()
                or (m.original_title and m.original_title.lower() == clean_title.lower())
            )
            item = {
                "type": "movie",
                "id": m.id,
                "title": m.title,
                "code": m.code,
                "release_year": m.release_year,
                "tmdb_id": m.tmdb_id,
                "match_reason": "exact_title" if is_exact_title else "similar_title",
            }
            if is_exact_title and not tmdb_id:
                exact_matches.append(item)
                exact_movie_ids.add(m.id)
            else:
                similar_matches.append(item)

    # Search in series
    series_conds = []
    for t in title_terms:
        series_conds.append(SeriesModel.title.ilike(f"%{t}%"))

    sim_s_stmt = select(SeriesModel).where(or_(*series_conds)).limit(10)
    sim_s_res = await db.execute(sim_s_stmt)
    for s in sim_s_res.scalars().all():
        if s.id not in exact_series_ids:
            is_exact_title = s.title.lower() == clean_title.lower()
            item = {
                "type": "series",
                "id": s.id,
                "title": s.title,
                "code": f"s_{s.id}",
                "release_year": s.release_year,
                "tmdb_id": s.tmdb_id,
                "match_reason": "exact_title" if is_exact_title else "similar_title",
            }
            if is_exact_title and not tmdb_id:
                exact_matches.append(item)
                exact_series_ids.add(s.id)
            else:
                similar_matches.append(item)

    return {
        "exact": exact_matches,
        "similar": similar_matches,
    }

@router.post("/translate")
@limiter.limit("60/minute")
async def translate_metadata(
    request: Request,
    payload: dict[str, Any] = Body(...),
    admin: dict = Depends(get_current_admin),
) -> dict[str, Any]:
    """Translate movie/series title and description to natural Uzbek (Latin script)."""
    title = (payload.get("title") or "").strip()
    original_title = (payload.get("original_title") or "").strip()
    description = (payload.get("description") or "").strip()

    uz_title = title
    if title:
        trans_title, _ = await translator_service.translate_title_to_uzbek(title, original_title)
        if trans_title:
            uz_title = trans_title

    uz_desc = description
    if description:
        trans_desc, _ = await translator_service.translate_to_uzbek(description)
        if trans_desc:
            uz_desc = trans_desc

    return {
        "title": uz_title,
        "description": uz_desc,
        "original_title": original_title,
    }
