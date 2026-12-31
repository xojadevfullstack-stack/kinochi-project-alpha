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
from app.core.cache import get_cache, set_cache
from app.infrastructure.external.tmdb_client import tmdb_client
from app.infrastructure.external.translator import translator_service
from app.infrastructure.external.genre_mapper import map_tmdb_genres
from app.infrastructure.db.models.category import CategoryModel

router = APIRouter(prefix="/content-lookup", tags=["content-lookup"])


def _looks_uzbek_query(q: str) -> bool:
    """Detect Uzbek Latin apostrophes or Uzbek Cyrillic characters."""
    if any(ch in "ўқғҳЎҚҒҲ" for ch in q):
        return True
    if any(ch in "'’‘ʻʼ" for ch in q):
        return True
    return False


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
    """Search for movies or TV series on TMDb (auto-translates UZ/Cyrillic queries when needed)."""
    import asyncio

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
    if not search_query.isdigit() and (not results or (len(results) < 3 and _looks_uzbek_query(search_query))):
        alt_queries = await translator_service.translate_search_queries_for_tmdb(search_query)
        if alt_queries:
            extra_batches = await asyncio.gather(
                *(tmdb_client.search(query=aq, content_type=ctype) for aq in alt_queries[:2]),
                return_exceptions=True,
            )
            seen = {(r.get("content_type"), r.get("tmdb_id") or r.get("id")) for r in results}
            for batch in extra_batches:
                if not isinstance(batch, list):
                    continue
                for item in batch:
                    key = (item.get("content_type"), item.get("tmdb_id") or item.get("id"))
                    if key not in seen:
                        seen.add(key)
                        results.append(item)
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

    # 6. Match category IDs from database (TMDb genres + origin language/country)
    suggested_category_ids: list[int] = []
    orig_lang = str(details.get("original_language") or "").strip().lower()
    country_codes = {
        str(c).strip().upper()
        for c in (details.get("production_country_codes") or []) + (details.get("origin_country") or [])
        if c
    }
    is_tv = content_type in ("tv", "series")
    is_anime_content = content_type == "anime" or "anime" in (details.get("title") or "").lower() or "anime" in (details.get("original_title") or "").lower()
    is_turk_content = orig_lang == "tr" or "TR" in country_codes
    is_indian_content = orig_lang in ("hi", "ta", "te", "ml", "kn", "pa", "bn", "mr", "ur") or "IN" in country_codes
    is_korean_content = orig_lang == "ko" or "KR" in country_codes

    if uz_genres or is_anime_content or is_turk_content or is_indian_content or is_korean_content:
        try:
            stmt = select(CategoryModel.id, CategoryModel.name, CategoryModel.slug)
            res = await db.execute(stmt)
            rows = res.all()
            by_slug = {(sl or "").strip().lower(): cid for cid, _nm, sl in rows}
            by_name = {(nm or "").strip().lower(): cid for cid, nm, _sl in rows}
            for cat_id, cat_name, _cat_slug in rows:
                if is_anime_content and cat_name in ("Animatsiya", "Multfilm"):
                    continue
                if cat_name in uz_genres and cat_id not in suggested_category_ids:
                    suggested_category_ids.append(cat_id)
                if is_anime_content and cat_name.lower() == "anime" and cat_id not in suggested_category_ids:
                    suggested_category_ids.append(cat_id)
            if is_turk_content:
                turk_id = (
                    (by_slug.get("turk-seriallari") or by_name.get("turk seriallari"))
                    if is_tv
                    else (by_slug.get("turk-kinolari") or by_name.get("turk kinolari"))
                )
                if turk_id and turk_id not in suggested_category_ids:
                    suggested_category_ids.append(turk_id)
            if is_indian_content and not is_tv:
                hind_id = by_slug.get("hind-kinolari") or by_name.get("hind kinolari")
                if hind_id and hind_id not in suggested_category_ids:
                    suggested_category_ids.append(hind_id)
            if is_korean_content and is_tv and not is_anime_content:
                dorama_id = by_slug.get("doramalar") or by_name.get("doramalar")
                if dorama_id and dorama_id not in suggested_category_ids:
                    suggested_category_ids.append(dorama_id)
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


def _merge_aliases(existing: str | None, extras: list[str]) -> str:
    seen: set[str] = set()
    parts: list[str] = []
    for raw in [*(existing or "").split(","), *extras]:
        clean = raw.strip()
        low = clean.lower()
        if len(clean) >= 2 and low not in seen:
            seen.add(low)
            parts.append(clean)
    return ", ".join(parts[:25])


async def _enrich_single_model(model: Any, ctype: str) -> dict[str, Any]:
    tid = getattr(model, "tmdb_id", None)
    if not tid:
        return {"id": model.id, "updated": False, "reason": "no_tmdb_id"}
    img = await tmdb_client.get_images_meta(int(tid), ctype)
    cert = await tmdb_client.get_certification_and_releases(int(tid), ctype)
    alts = await tmdb_client.get_alternative_titles(int(tid), ctype)
    ext = await tmdb_client.get_external_ids(int(tid), ctype)

    if img.get("logo_url"):
        model.logo_url = img["logo_url"]
    if img.get("backdrop_url"):
        model.backdrop_url = img["backdrop_url"]
    if cert.get("age_rating"):
        model.age_rating = cert["age_rating"]
    if cert.get("digital_release_date"):
        model.digital_release_date = cert["digital_release_date"]
    if ext.get("imdb_id"):
        model.imdb_id = ext["imdb_id"]
    from app.core.tmdb_auto_enrich import parse_tmdb_release_date

    details = None
    if getattr(model, "release_date", None) is None:
        details = await tmdb_client.get_details(int(tid), kind="tv" if ctype in ("tv", "series") else "movie")
    parsed_rd = parse_tmdb_release_date((details or {}).get("release_date") or (details or {}).get("first_air_date"))
    if parsed_rd is not None:
        model.release_date = parsed_rd
        if not getattr(model, "release_year", None):
            model.release_year = parsed_rd.year
    if alts:
        model.search_aliases = _merge_aliases(getattr(model, "search_aliases", None), alts)
    return {
        "id": model.id,
        "tmdb_id": tid,
        "updated": True,
        "logo_url": getattr(model, "logo_url", None),
        "backdrop_url": getattr(model, "backdrop_url", None),
        "age_rating": getattr(model, "age_rating", None),
        "digital_release_date": getattr(model, "digital_release_date", None),
        "release_date": model.release_date.isoformat() if getattr(model, "release_date", None) else None,
        "imdb_id": getattr(model, "imdb_id", None),
        "search_aliases": getattr(model, "search_aliases", None),
    }


@router.get("/recommendations/{content_type}/{item_id}")
@limiter.limit("60/minute")
async def get_local_tmdb_recommendations(
    request: Request,
    content_type: Literal["movie", "series"],
    item_id: int,
    limit: int = Query(12, ge=1, le=24),
    db: AsyncSession = Depends(get_db_session),
) -> list[dict[str, Any]]:
    """Return ONLY published local catalog items recommended by TMDb."""
    from app.infrastructure.db.models.movie import MovieModel
    from app.infrastructure.db.models.series import SeriesModel

    model_cls = MovieModel if content_type == "movie" else SeriesModel
    cache_key = f"cache:recs:{content_type}:{item_id}:{limit}"
    cached = await get_cache(cache_key)
    if cached is not None:
        return cached

    item = await db.get(model_cls, item_id)
    if not item or not item.tmdb_id:
        await set_cache(cache_key, [], ttl_seconds=300)
        return []
    recs = await tmdb_client.get_similar_items(int(item.tmdb_id), content_type=content_type)
    rec_tids = [int(r["tmdb_id"]) for r in recs if r.get("tmdb_id") and int(r["tmdb_id"]) != int(item.tmdb_id)]
    if not rec_tids:
        await set_cache(cache_key, [], ttl_seconds=300)
        return []
    rows = (
        await db.execute(
            select(model_cls).where(
                model_cls.tmdb_id.in_(rec_tids),
                model_cls.publish_status == "published",
            )
        )
    ).scalars().all()
    by_tid = {int(r.tmdb_id): r for r in rows if r.tmdb_id}
    out = []
    for tid in rec_tids:
        r = by_tid.get(tid)
        if not r:
            continue
        out.append({
            "id": r.id,
            "content_type": content_type,
            "is_series": content_type == "series",
            "title": r.title,
            "code": getattr(r, "code", None),
            "poster_url": r.poster_url,
            "trailer_url": getattr(r, "trailer_url", None),
            "release_year": r.release_year,
            "imdb_rating": r.imdb_rating,
            "tmdb_rating": getattr(r, "tmdb_rating", None),
            "genres": getattr(r, "genres", None),
            "is_18_plus": bool(getattr(r, "is_18_plus", False)),
            "age_rating": getattr(r, "age_rating", None),
        })
        if len(out) >= limit:
            break
    await set_cache(cache_key, out, ttl_seconds=600 if out else 300)
    return out


@router.get("/episode-groups/{series_id}")
@limiter.limit("60/minute")
async def get_series_episode_groups(
    request: Request,
    series_id: int,
    db: AsyncSession = Depends(get_db_session),
) -> list[dict[str, Any]]:
    """Return TMDb story-arc / saga episode groups for anime and complex TV series."""
    from app.infrastructure.db.models.series import SeriesModel

    series = await db.get(SeriesModel, series_id)
    if not series or not series.tmdb_id:
        return []
    return await tmdb_client.get_episode_groups(int(series.tmdb_id))


@router.get("/external-ids/{content_type}/{item_id}")
@limiter.limit("60/minute")
async def get_item_external_ids(
    request: Request,
    content_type: Literal["movie", "series"],
    item_id: int,
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Return official IMDb/TVDB/Wikidata IDs for a local movie or series."""
    from app.infrastructure.db.models.movie import MovieModel
    from app.infrastructure.db.models.series import SeriesModel

    model_cls = MovieModel if content_type == "movie" else SeriesModel
    item = await db.get(model_cls, item_id)
    if not item or not item.tmdb_id:
        return {"imdb_id": None, "tvdb_id": None, "wikidata_id": None}
    return await tmdb_client.get_external_ids(int(item.tmdb_id), content_type)


@router.get("/changes")
@limiter.limit("20/minute")
async def get_local_tmdb_changes(
    request: Request,
    content_type: Literal["movie", "series"] = Query("movie"),
    page: int = Query(1, ge=1, le=5),
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
) -> list[dict[str, Any]]:
    """Intersect TMDb 24h /changes feed with local DB to surface updatable items."""
    from app.infrastructure.db.models.movie import MovieModel
    from app.infrastructure.db.models.series import SeriesModel

    changed_ids = await tmdb_client.get_changed_tmdb_ids(content_type=content_type, page=page)
    if not changed_ids:
        return []
    model_cls = MovieModel if content_type == "movie" else SeriesModel
    rows = (
        await db.execute(select(model_cls).where(model_cls.tmdb_id.in_(changed_ids)))
    ).scalars().all()
    return [
        {
            "id": r.id,
            "tmdb_id": r.tmdb_id,
            "title": r.title,
            "code": getattr(r, "code", None),
            "release_year": r.release_year,
            "content_type": content_type,
        }
        for r in rows[:50]
    ]


@router.post("/enrich-item/{content_type}/{item_id}")
@limiter.limit("30/minute")
async def enrich_item_tmdb_extensions(
    request: Request,
    content_type: Literal["movie", "series"],
    item_id: int,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
) -> dict[str, Any]:
    """Enrich logo_url, backdrop_url, age_rating, digital_release_date, imdb_id, and search_aliases."""
    from app.core.cache import delete_cache_pattern
    from app.infrastructure.db.models.movie import MovieModel
    from app.infrastructure.db.models.series import SeriesModel

    model_cls = MovieModel if content_type == "movie" else SeriesModel
    item = await db.get(model_cls, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Media topilmadi")
    res = await _enrich_single_model(item, content_type)
    await db.commit()
    await delete_cache_pattern(f"cache:{'movies' if content_type == 'movie' else 'series'}:*")
    return res


@router.post("/enrich-batch")
@limiter.limit("10/minute")
async def enrich_batch_tmdb_extensions(
    request: Request,
    content_type: Literal["movie", "series"] = Query("movie"),
    limit: int = Query(20, ge=1, le=25),
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
) -> dict[str, Any]:
    """Safely enrich up to 25 published items missing logo_url/age_rating/imdb_id."""
    from sqlalchemy import or_
    from app.core.cache import delete_cache_pattern
    from app.infrastructure.db.models.movie import MovieModel
    from app.infrastructure.db.models.series import SeriesModel

    model_cls = MovieModel if content_type == "movie" else SeriesModel
    rows = (
        await db.execute(
            select(model_cls)
            .where(
                model_cls.tmdb_id.is_not(None),
                model_cls.publish_status == "published",
                or_(model_cls.logo_url.is_(None), model_cls.age_rating.is_(None), model_cls.imdb_id.is_(None)),
            )
            .limit(limit)
        )
    ).scalars().all()
    updated = 0
    for row in rows:
        try:
            r = await _enrich_single_model(row, content_type)
            if r.get("updated"):
                updated += 1
        except Exception as exc:
            logger.warning("enrich-batch failed for %s #%s: %s", content_type, row.id, exc)
    await db.commit()
    await delete_cache_pattern(f"cache:{'movies' if content_type == 'movie' else 'series'}:*")
    return {"success": True, "checked": len(rows), "updated": updated}
