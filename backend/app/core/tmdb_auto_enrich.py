"""Automatic, fail-open TMDb extension enrichment for new uploads and background catalog backfill."""
import asyncio
import logging
from datetime import date
from typing import Any

from sqlalchemy import and_, inspect as sa_inspect, or_, select
from sqlalchemy.orm import selectinload

from app.core.cache import delete_cache_pattern
from app.infrastructure.db.models.category import CategoryModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import SeriesModel
from app.infrastructure.external.genre_mapper import map_tmdb_genres
from app.infrastructure.external.tmdb_client import search_youtube_trailer, tmdb_client

logger = logging.getLogger(__name__)

_ATTEMPTED_KEYS: set[tuple[str, int]] = set()
_MAX_ATTEMPTED_CACHE = 5000


def clear_attempted_cache() -> None:
    """Clear in-memory attempted enrichment cache (used in tests and manual resets)."""
    _ATTEMPTED_KEYS.clear()


def parse_tmdb_release_date(raw: Any) -> date | None:
    """Parse an ISO YYYY-MM-DD prefix from TMDb release_date/first_air_date safely."""
    if isinstance(raw, date):
        return raw
    if not raw:
        return None
    s = str(raw).strip()[:10]
    if len(s) != 10:
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None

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


async def enrich_model_tmdb_extensions_safe(
    session: Any,
    model: Any,
    content_type: str,
) -> bool:
    """
    Fail-open enrichment of logo_url, backdrop_url, age_rating, digital_release_date,
    imdb_id, and search_aliases inside a nested SAVEPOINT so uploads never fail.
    """
    tid = getattr(model, "tmdb_id", None)
    if not tid:
        return False
    ctype = "series" if content_type in ("tv", "series") else "movie"
    changed = False
    try:
        img = await tmdb_client.get_images_meta(int(tid), ctype)
        cert = await tmdb_client.get_certification_and_releases(int(tid), ctype)
        alts = await tmdb_client.get_alternative_titles(int(tid), ctype)
        ext = await tmdb_client.get_external_ids(int(tid), ctype)

        unloaded = sa_inspect(model).unloaded
        can_touch_cats = "categories" not in unloaded
        need_trailer = not (getattr(model, "trailer_url", None) or "").strip()
        need_genres = ctype == "movie" and not (getattr(model, "genres", None) or "").strip()
        need_cats = can_touch_cats and not (getattr(model, "categories", None) or [])
        need_release_date = getattr(model, "release_date", None) is None

        details: dict[str, Any] | None = None
        if need_trailer or need_genres or need_cats or need_release_date:
            details = await tmdb_client.get_details(int(tid), kind="tv" if ctype == "series" else "movie")

        parsed_release_date: date | None = None
        if need_release_date and details:
            raw_rel = details.get("release_date") or details.get("first_air_date")
            parsed_release_date = parse_tmdb_release_date(raw_rel)

        mapped_genres: list[str] = []
        if details:
            raw_g = details.get("genres_raw") or details.get("genres") or []
            if isinstance(raw_g, str):
                raw_g = [x.strip() for x in raw_g.split(",") if x.strip()]
            norm_g = [{"name": x} if isinstance(x, str) else x for x in raw_g if isinstance(x, (str, dict))]
            mapped_genres = map_tmdb_genres(norm_g) if norm_g else []

        cand_trailer: str | None = None
        if need_trailer:
            cand_trailer = (details or {}).get("trailer_url") or None
            if not cand_trailer:
                cand_trailer = await search_youtube_trailer(
                    title=(details or {}).get("title_en") or getattr(model, "title", ""),
                    year=getattr(model, "release_year", None),
                    orig_title=(details or {}).get("original_title"),
                    alt_title=getattr(model, "title", None),
                )

        matched_cats: list[CategoryModel] = []
        if need_cats and mapped_genres:
            all_cats = (await session.execute(select(CategoryModel))).scalars().all()
            for c in all_cats:
                cname = (c.name or "").lower()
                if any(g.lower() in cname or cname in g.lower() for g in mapped_genres):
                    matched_cats.append(c)

        async with session.begin_nested():
            if img.get("logo_url") and not getattr(model, "logo_url", None):
                model.logo_url = img["logo_url"]
                changed = True
            if img.get("backdrop_url") and not getattr(model, "backdrop_url", None):
                model.backdrop_url = img["backdrop_url"]
                changed = True
            if cert.get("age_rating") and not getattr(model, "age_rating", None):
                model.age_rating = cert["age_rating"]
                changed = True
            if cert.get("digital_release_date") and not getattr(model, "digital_release_date", None):
                model.digital_release_date = cert["digital_release_date"]
                changed = True
            if ext.get("imdb_id") and not getattr(model, "imdb_id", None):
                model.imdb_id = ext["imdb_id"]
                changed = True
            if alts:
                merged = _merge_aliases(getattr(model, "search_aliases", None), alts)
                if merged and merged != (getattr(model, "search_aliases", None) or ""):
                    model.search_aliases = merged
                    changed = True
            if need_trailer and cand_trailer:
                model.trailer_url = cand_trailer
                changed = True
            if need_genres and mapped_genres:
                model.genres = ", ".join(mapped_genres)
                changed = True
            if need_cats and matched_cats:
                model.categories = matched_cats
                changed = True
            if parsed_release_date is not None and getattr(model, "release_date", None) is None:
                model.release_date = parsed_release_date
                if not getattr(model, "release_year", None):
                    model.release_year = parsed_release_date.year
                changed = True
            if changed:
                await session.flush()
    except Exception as exc:
        logger.warning("Auto-enrich TMDb extensions failed for %s #%s (tmdb=%s): %s", ctype, getattr(model, "id", None), tid, exc)
        return False
    return changed


async def run_auto_enrich_backfill_tick(
    session_factory: Any,
    batch_per_type: int = 15,
) -> dict[str, int]:
    """Enrich one gentle batch of published movies and series missing TMDb extension fields."""
    if len(_ATTEMPTED_KEYS) > _MAX_ATTEMPTED_CACHE:
        _ATTEMPTED_KEYS.clear()

    stats = {"movies_checked": 0, "movies_updated": 0, "series_checked": 0, "series_updated": 0}
    async with session_factory() as session:
        for ctype, model_cls, key_prefix in (
            ("movie", MovieModel, "movies"),
            ("series", SeriesModel, "series"),
        ):
            attempted_ids = [item_id for (ct, item_id) in _ATTEMPTED_KEYS if ct == ctype]
            missing_clauses = [
                model_cls.logo_url.is_(None),
                model_cls.age_rating.is_(None),
                model_cls.imdb_id.is_(None),
                model_cls.release_date.is_(None),
                model_cls.trailer_url.is_(None),
                model_cls.trailer_url == "",
                ~model_cls.categories.any(),
            ]
            if ctype == "movie":
                missing_clauses.extend([model_cls.genres.is_(None), model_cls.genres == ""])
            conds = [
                model_cls.tmdb_id.is_not(None),
                model_cls.publish_status == "published",
                or_(*missing_clauses),
            ]
            if attempted_ids:
                conds.append(model_cls.id.not_in(attempted_ids))
            rows = (
                await session.execute(
                    select(model_cls)
                    .options(selectinload(model_cls.categories))
                    .where(and_(*conds))
                    .order_by(model_cls.id.desc())
                    .limit(batch_per_type)
                )
            ).scalars().all()
            updated = 0
            for row in rows:
                _ATTEMPTED_KEYS.add((ctype, int(row.id)))
                stats[f"{key_prefix}_checked"] += 1
                if await enrich_model_tmdb_extensions_safe(session, row, ctype):
                    updated += 1
                await asyncio.sleep(0.15)
            if updated > 0:
                await session.commit()
                await delete_cache_pattern(f"cache:{key_prefix}:*")
                stats[f"{key_prefix}_updated"] = updated
    return stats


async def tmdb_auto_enrich_loop(
    session_factory: Any,
    initial_delay_sec: int = 45,
    interval_sec: int = 60,
    idle_sleep_sec: int = 3600,
    batch_per_type: int = 15,
) -> None:
    """Gentle background loop that backfills all existing catalog items without manual clicking."""
    await asyncio.sleep(initial_delay_sec)
    while True:
        try:
            res = await run_auto_enrich_backfill_tick(session_factory, batch_per_type=batch_per_type)
            try:
                from app.core.collection_portraits import run_collection_portraits_backfill_tick
                await run_collection_portraits_backfill_tick(session_factory, batch=10)
            except Exception as p_exc:
                logger.warning("Collection portraits backfill tick error: %s", p_exc)
            try:
                from app.core.request_fulfillment import reconcile_pending_requests_tick
                await reconcile_pending_requests_tick(session_factory)
            except Exception as r_exc:
                logger.warning("Pending requests reconcile tick error: %s", r_exc)
            total_checked = res["movies_checked"] + res["series_checked"]
            if total_checked > 0:
                logger.info(
                    "TMDb auto-enrich tick: movies=%d/%d, series=%d/%d",
                    res["movies_updated"], res["movies_checked"],
                    res["series_updated"], res["series_checked"],
                )
                await asyncio.sleep(interval_sec)
            else:
                await asyncio.sleep(idle_sleep_sec)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("TMDb auto-enrich loop error: %s", exc)
            await asyncio.sleep(max(interval_sec, 120))
