"""Backfill multilingual title fields (original_title, title_ru, title_en, search_aliases)
and fix known canonical titles (e.g. 'Metal alximik aka uka' -> 'Po'lat alximik: Birodarlik').

Usage:
    python scripts/backfill_multilingual_titles.py           # dry-run
    python scripts/backfill_multilingual_titles.py --apply   # commit to DB
"""
import argparse
import asyncio
import os
import sys

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.join(BASE_DIR, "backend"))

from dotenv import load_dotenv

load_dotenv(os.path.join(BASE_DIR, "backend", ".env"))

from sqlalchemy import select
from app.core.cache import delete_cache_pattern
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import SeriesModel
from app.infrastructure.db.session import async_session_factory
from app.infrastructure.external.tmdb_client import tmdb_client
from app.infrastructure.external.translator import translator_service
from scraper.smart_enricher import ANIME_TITLE_MAP, build_search_aliases

CANONICAL_FIXES = {
    "metal alximik aka uka": "Po'lat alximik: Birodarlik",
    "metal alximik": "Po'lat alximik",
}


async def _fetch_tmdb_meta(sem: asyncio.Semaphore, tmdb_id: int, content_type: str) -> dict | None:
    async with sem:
        try:
            return await tmdb_client.get_details(tmdb_id=tmdb_id, content_type=content_type)
        except Exception:
            return None


async def run_backfill(apply: bool = False) -> None:
    sem = asyncio.Semaphore(4)
    updated_movies = 0
    updated_series = 0
    fixed_titles: list[str] = []

    async with async_session_factory() as session:
        movies = (await session.execute(select(MovieModel).order_by(MovieModel.id))).scalars().all()
        series_list = (await session.execute(select(SeriesModel).order_by(SeriesModel.id))).scalars().all()

        # Fetch TMDb details in parallel batches (0 Gemini quota)
        movie_tasks = [
            _fetch_tmdb_meta(sem, m.tmdb_id, "movie") if m.tmdb_id else asyncio.sleep(0, result=None)
            for m in movies
        ]
        series_tasks = [
            _fetch_tmdb_meta(sem, s.tmdb_id, "tv") if s.tmdb_id else asyncio.sleep(0, result=None)
            for s in series_list
        ]
        movie_details = await asyncio.gather(*movie_tasks)
        series_details = await asyncio.gather(*series_tasks)

        for m, det in zip(movies, movie_details):
            changed = False
            old_title = m.title
            low_title = (m.title or "").strip().lower()
            if low_title in CANONICAL_FIXES:
                new_t = CANONICAL_FIXES[low_title]
                if m.title != new_t:
                    m.title = new_t
                    fixed_titles.append(f"Movie #{m.id}: {old_title!r} -> {new_t!r}")
                    changed = True

            if det:
                ru_t = (det.get("title") or "").strip() or None
                en_t = (det.get("title_en") or "").strip() or None
                orig_t = (det.get("original_title") or "").strip() or None
                if orig_t and not m.original_title:
                    m.original_title = orig_t
                    changed = True
                if ru_t and not m.title_ru:
                    m.title_ru = ru_t
                    changed = True
                if en_t and not m.title_en:
                    m.title_en = en_t
                    changed = True

            new_aliases = build_search_aliases(
                m.title, old_title, m.original_title, m.title_ru, m.title_en, m.search_aliases
            )
            if new_aliases and new_aliases != m.search_aliases:
                m.search_aliases = new_aliases
                changed = True

            if changed:
                updated_movies += 1

        for s, det in zip(series_list, series_details):
            changed = False
            old_title = s.title
            low_title = (s.title or "").strip().lower()
            if low_title in CANONICAL_FIXES:
                new_t = CANONICAL_FIXES[low_title]
                if s.title != new_t:
                    s.title = new_t
                    fixed_titles.append(f"Series #{s.id}: {old_title!r} -> {new_t!r}")
                    changed = True
                if s.description and old_title.lower() in s.description.lower() and s.description.startswith("🍿"):
                    overview = (det or {}).get("overview") or ""
                    if overview:
                        tr_desc, tr_ok = await translator_service.translate_to_uzbek(overview)
                        if tr_ok and tr_desc:
                            s.description = tr_desc
                        else:
                            s.description = f"🍿 {new_t} seriali o'zbek tilida."
                    else:
                        s.description = f"🍿 {new_t} seriali o'zbek tilida."

            map_entry = ANIME_TITLE_MAP.get(low_title)
            if det:
                ru_t = (det.get("title") or "").strip() or None
                en_t = (det.get("title_en") or "").strip() or None
                orig_t = (det.get("original_title") or "").strip() or None
                if orig_t and not s.original_title:
                    s.original_title = orig_t
                    changed = True
                if ru_t and not s.title_ru:
                    s.title_ru = ru_t
                    changed = True
                if en_t and not s.title_en:
                    s.title_en = en_t
                    changed = True
            elif map_entry:
                if map_entry.get("orig") and not s.original_title:
                    s.original_title = map_entry["orig"]
                    changed = True
                if map_entry.get("ru") and not s.title_ru:
                    s.title_ru = map_entry["ru"]
                    changed = True
                if map_entry.get("en") and not s.title_en:
                    s.title_en = map_entry["en"]
                    changed = True

            new_aliases = build_search_aliases(
                s.title, old_title, s.original_title, s.title_ru, s.title_en, s.search_aliases
            )
            if new_aliases and new_aliases != s.search_aliases:
                s.search_aliases = new_aliases
                changed = True

            if changed:
                updated_series += 1

        print(f"DRY_RUN={not apply} movies_total={len(movies)} updated_movies={updated_movies} "
              f"series_total={len(series_list)} updated_series={updated_series}")
        for ft in fixed_titles:
            print(f"CANON_FIX: {ft}")

        if apply:
            await session.commit()
            for pat in ("cache:search:*", "cache:series:*", "cache:movies:*"):
                try:
                    await delete_cache_pattern(pat)
                except Exception:
                    pass
            print("COMMITTED_AND_CACHE_CLEARED")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Persist changes to DB")
    args = parser.parse_args()
    asyncio.run(run_backfill(apply=args.apply))
