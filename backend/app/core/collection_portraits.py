"""Automatic TMDb portrait resolution for people collections (actor/director/composer/writer)."""
from __future__ import annotations

import logging
import re
from collections import defaultdict
from difflib import SequenceMatcher
from typing import Any

from sqlalchemy import or_, select

from app.core.cache import delete_cache_pattern
from app.infrastructure.db.models.collection import CollectionItemModel, CollectionModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import SeriesModel
from app.infrastructure.external.tmdb_client import tmdb_client

logger = logging.getLogger(__name__)

PERSON_COLLECTION_TYPES = frozenset({"actor", "director", "composer", "writer"})
_ROLE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "actor": ("aktyor",),
    "director": ("rejissyor",),
    "composer": ("bastakor",),
    "writer": ("ssenariy", "muallif"),
}
_CYR_TO_LAT = str.maketrans({
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo",
    "ж": "j", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "x", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "",
    "ы": "i", "ь": "", "э": "e", "ю": "yu", "я": "ya",
})
_ATTEMPTED_PORTRAIT_IDS: set[int] = set()


def _normalize_person_name(name: str | None) -> str:
    if not name:
        return ""
    cleaned = re.sub(r"\([^)]*\)", " ", name.lower())
    cleaned = cleaned.translate(_CYR_TO_LAT)
    cleaned = cleaned.replace("h", "x").replace("'", "").replace("’", "")
    cleaned = re.sub(r"[^a-z0-9\s]", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _role_matches(category_type: str, role: str | None) -> bool:
    role_low = (role or "").lower()
    keywords = _ROLE_KEYWORDS.get(category_type, ())
    return any(kw in role_low for kw in keywords)


def resolve_person_portrait_from_credits(
    category_type: str,
    collection_name: str,
    credits_lists: list[list[dict[str, Any]]],
) -> str | None:
    """Pick the most frequent role-matching TMDb person with a photo, tie-broken by name similarity."""
    target = _normalize_person_name(collection_name)
    stats: dict[int, dict[str, Any]] = defaultdict(lambda: {"count": 0, "photo": None, "names": set()})

    for credits in credits_lists:
        seen_in_item: set[int] = set()
        for member in credits or []:
            pid = member.get("id")
            photo = (member.get("photo_url") or "").strip()
            if not pid or not photo or pid in seen_in_item:
                continue
            if not _role_matches(category_type, member.get("role")):
                continue
            seen_in_item.add(int(pid))
            entry = stats[int(pid)]
            entry["count"] += 1
            entry["photo"] = photo
            norm = _normalize_person_name(member.get("name"))
            if norm:
                entry["names"].add(norm)

    if not stats:
        return None

    best_score = (-1.0, -1, -1.0)
    best_photo: str | None = None
    for entry in stats.values():
        sim = 0.0
        if target and entry["names"]:
            sim = max(SequenceMatcher(None, target, n).ratio() for n in entry["names"])
            if target in entry["names"] or any(target in n or n in target for n in entry["names"]):
                sim = max(sim, 0.95)
        name_boost = 1.0 if sim >= 0.72 else 0.0
        score = (name_boost, entry["count"], sim)
        if score > best_score:
            best_score = score
            best_photo = entry["photo"]
    return best_photo


async def run_collection_portraits_backfill_tick(session_factory, batch: int = 10) -> int:
    """Fill missing TMDb portraits (`poster_url`) on active people collections."""
    async with session_factory() as session:
        query = (
            select(CollectionModel)
            .where(
                CollectionModel.is_active.is_(True),
                CollectionModel.category_type.in_(sorted(PERSON_COLLECTION_TYPES)),
                or_(CollectionModel.poster_url.is_(None), CollectionModel.poster_url == ""),
            )
            .order_by(CollectionModel.id.asc())
            .limit(batch + len(_ATTEMPTED_PORTRAIT_IDS))
        )
        all_cols = (await session.execute(query)).scalars().all()
        cols = [c for c in all_cols if c.id not in _ATTEMPTED_PORTRAIT_IDS][:batch]
        if not cols:
            return 0

        col_ids = [c.id for c in cols]
        rows_res = await session.execute(
            select(
                CollectionItemModel.collection_id,
                MovieModel.tmdb_id,
                SeriesModel.tmdb_id,
            )
            .outerjoin(MovieModel, CollectionItemModel.movie_id == MovieModel.id)
            .outerjoin(SeriesModel, CollectionItemModel.series_id == SeriesModel.id)
            .where(CollectionItemModel.collection_id.in_(col_ids))
        )
        linked: dict[int, list[tuple[int, str]]] = defaultdict(list)
        for cid, movie_tid, series_tid in rows_res.all():
            if movie_tid:
                linked[cid].append((int(movie_tid), "movie"))
            elif series_tid:
                linked[cid].append((int(series_tid), "series"))

        updated = 0
        for col in cols:
            _ATTEMPTED_PORTRAIT_IDS.add(col.id)
            credits_lists: list[list[dict[str, Any]]] = []
            for tid, kind in linked.get(col.id, [])[:5]:
                try:
                    data = await tmdb_client.get_credits_and_details(tid, kind=kind)
                    if data and data.get("items"):
                        credits_lists.append(data["items"])
                except Exception as exc:
                    logger.debug("Portrait credits fetch failed for col=%s tmdb=%s: %s", col.id, tid, exc)
            photo = resolve_person_portrait_from_credits(col.category_type, col.name, credits_lists)
            if not photo:
                try:
                    clean_q = re.sub(r"\([^)]*\)", "", col.name).strip()
                    matches = await tmdb_client.search_person(clean_q) if clean_q else []
                    photo = next((m.get("photo_url") for m in matches if m.get("photo_url")), None)
                except Exception as exc:
                    logger.debug("Portrait search_person failed for col=%s: %s", col.id, exc)
            if photo:
                col.poster_url = photo
                updated += 1

        if updated > 0:
            await session.commit()
            await delete_cache_pattern("cache:collections:*")
            logger.info("Collection portraits backfill updated %d/%d people collections", updated, len(cols))
        return updated
