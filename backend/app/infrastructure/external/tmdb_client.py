"""
TMDb (The Movie Database) External API Client.
Fetches movie and TV series metadata, credits, posters, trailers, translations, and external IDs.
Includes conservative token-bucket rate limiter, 429 Retry-After handling, and response caching.
"""
import os
import re
import time
import asyncio
import logging
import urllib.parse
from typing import Any
import httpx
from app.core.config import settings
from app.core.cache import get_cache, set_cache

from app.infrastructure.external.translator import cyrillic_to_latin

logger = logging.getLogger(__name__)

TMDB_BASE_URL = "https://api.themoviedb.org/3"
TMDB_IMAGE_BASE = "https://image.tmdb.org/t/p/w500"

_YT_BLOCKED_WORDS = ("recap", "explained", "reaction", "gameplay", "amv", "full movie", "full episode", "1 hour", "hours")
_YT_TRAILER_WORDS = ("trailer", "teaser", "трейлер", "тизер", "treyler", "pv")


async def search_youtube_trailer(
    title: str,
    year: int | None = None,
    orig_title: str | None = None,
    alt_title: str | None = None,
) -> str | None:
    """Fallback YouTube trailer lookup when TMDb /videos has no trailer for anime/regional TV."""
    query_name = (title or orig_title or alt_title or "").strip()
    if not query_name or len(query_name) < 2:
        return None
    q = f"{query_name} {year} official trailer" if year else f"{query_name} official trailer"
    ref_tokens = {
        w.lower()
        for src in (title, orig_title, alt_title)
        if src
        for w in re.findall(r"[A-Za-z0-9']{3,}", src)
        if w.lower() not in {"the", "and", "with", "for", "from", "who"}
    }
    try:
        async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
            resp = await client.get(
                f"https://www.youtube.com/results?search_query={urllib.parse.quote(q)}",
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
            )
            if resp.status_code != 200:
                return None
    except Exception as exc:
        logger.debug("YouTube trailer fallback HTTP error: %s", exc)
        return None

    matches = re.findall(
        r'"videoRenderer":\{"videoId":"([A-Za-z0-9_-]{11})".*?"title":\{"runs":\[\{"text":"([^"]+)"',
        resp.text,
    )
    for vid, vtitle in matches[:12]:
        low = vtitle.lower()
        if any(b in low for b in _YT_BLOCKED_WORDS):
            continue
        if not any(t in low for t in _YT_TRAILER_WORDS):
            continue
        if ref_tokens and not any(tok in low for tok in ref_tokens):
            continue
        return f"https://www.youtube.com/watch?v={vid}"
    return None


class TMDbRateLimiter:
    """
    Asinxron token-bucket rate limiter.
    TMDb API ga so'rovlar chastotasini xavfsiz chegarada ushlab turadi.
    """
    def __init__(self, requests_per_second: float = 10.0, burst: int = 10):
        self.rate = max(1.0, requests_per_second)
        self.capacity = max(1, burst)
        self.tokens = float(self.capacity)
        self.last_update = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            elapsed = now - self.last_update
            self.last_update = now
            self.tokens = min(float(self.capacity), self.tokens + elapsed * self.rate)
            if self.tokens < 1.0:
                wait_time = (1.0 - self.tokens) / self.rate
                await asyncio.sleep(wait_time)
                self.tokens = 0.0
            else:
                self.tokens -= 1.0


class TMDbClient:
    def __init__(
        self,
        api_key: str | None = None,
        rate_limit: float | None = None,
        timeout: float | None = None,
    ):
        self._api_key = api_key
        r_limit = rate_limit or float(os.getenv("TMDB_RATE_LIMIT", "10.0"))
        self._rate_limiter = TMDbRateLimiter(requests_per_second=r_limit, burst=int(r_limit))
        self._timeout = timeout or float(os.getenv("TMDB_TIMEOUT", "10.0"))

    @property
    def api_key(self) -> str:
        if self._api_key is not None:
            return self._api_key.strip()
        return (settings.TMDB_API_KEY or "").strip()

    def _get_headers_and_params(self) -> tuple[dict[str, str], dict[str, str]]:
        headers = {"Accept": "application/json"}
        params: dict[str, str] = {}
        key = self.api_key
        if not key:
            return headers, params

        if key.startswith("ey") or len(key) > 50:
            headers["Authorization"] = f"Bearer {key}"
        else:
            params["api_key"] = key
        return headers, params

    async def _request_with_retry(
        self,
        endpoint: str,
        params: dict[str, Any],
        timeout: float | None = None,
        max_retries: int = 3,
    ) -> dict[str, Any] | None:
        """
        Rate-limited va 429 Retry-After himoyalangan xavfsiz HTTP so'rov.
        Hech qanday maxfiy API kalitlarini loglarga chiqarmaydi.
        """
        if not self.api_key:
            logger.warning("TMDB_API_KEY sozlanmagan.")
            return None

        req_timeout = timeout or self._timeout
        headers, base_params = self._get_headers_and_params()
        merged_params = {**base_params, **params}
        url = f"{TMDB_BASE_URL}/{endpoint.lstrip('/')}"

        for attempt in range(max_retries):
            await self._rate_limiter.acquire()
            try:
                async with httpx.AsyncClient(timeout=req_timeout) as client:
                    resp = await client.get(url, headers=headers, params=merged_params)
                    if resp.status_code == 200:
                        return resp.json()
                    elif resp.status_code == 429:
                        retry_after_str = resp.headers.get("Retry-After", "1.0")
                        try:
                            retry_after = float(retry_after_str)
                        except (ValueError, TypeError):
                            retry_after = 1.0
                        retry_after = min(max(retry_after, 0.5), 10.0)
                        logger.warning(
                            f"TMDb 429 Rate Limit (urinish {attempt + 1}/{max_retries}). "
                            f"{retry_after} soniya kutilmoqda..."
                        )
                        await asyncio.sleep(retry_after)
                        continue
                    elif resp.status_code == 404:
                        logger.info(f"TMDb 404: so'ralgan resurs topilmadi: {endpoint}")
                        return None
                    else:
                        logger.warning(f"TMDb so'rov xatoligi (HTTP {resp.status_code}): {resp.text[:100]}")
                        if resp.status_code in (500, 502, 503, 504) and attempt < max_retries - 1:
                            await asyncio.sleep(1.0 * (attempt + 1))
                            continue
                        return None
            except httpx.RequestError as e:
                logger.warning(f"TMDb tarmoq xatoligi (urinish {attempt + 1}/{max_retries}): {e}")
                if attempt < max_retries - 1:
                    await asyncio.sleep(1.0 * (attempt + 1))
                    continue
                from app.core.gemini_keys import record_network_error

                record_network_error()
                return None
            except Exception as e:
                logger.error(f"Kutilmagan TMDb xatoligi: {e}")
                from app.core.gemini_keys import record_network_error

                record_network_error()
                return None
        from app.core.gemini_keys import record_network_error

        record_network_error()
        return None

    async def list_top_rated(self, kind: str = "movie", page: int = 1) -> dict[str, Any]:
        """
        TMDb Top-Rated filmlar yoki seriallar ro'yxatini sahifalab oladi.
        kind: 'movie' yoki 'tv' (shuningdek 'series' ham qabul qilinadi)
        page: 1..1000
        """
        endpoint_type = "tv" if kind in ("tv", "series") else "movie"
        cache_key = f"cache:tmdb:top_rated:{endpoint_type}:{page}"
        cached = await get_cache(cache_key)
        if cached:
            return cached

        data = await self._request_with_retry(
            f"{endpoint_type}/top_rated",
            params={"page": page, "language": "ru-RU"},
        )
        if not data:
            return {"page": page, "results": [], "total_pages": 0, "total_results": 0}

        await set_cache(cache_key, data, ttl_seconds=86400)
        return data

    async def list_popular(self, kind: str = "movie", page: int = 1) -> dict[str, Any]:
        """
        TMDb Popular filmlar yoki seriallar ro'yxatini sahifalab oladi.
        kind: 'movie' yoki 'tv' (shuningdek 'series' ham qabul qilinadi)
        page: 1..1000
        """
        endpoint_type = "tv" if kind in ("tv", "series") else "movie"
        cache_key = f"cache:tmdb:popular:{endpoint_type}:{page}"
        cached = await get_cache(cache_key)
        if cached:
            return cached

        data = await self._request_with_retry(
            f"{endpoint_type}/popular",
            params={"page": page, "language": "ru-RU"},
        )
        if not data:
            return {"page": page, "results": [], "total_pages": 0, "total_results": 0}

        await set_cache(cache_key, data, ttl_seconds=86400)
        return data

    # Aliases
    async def get_popular_movies(self, page: int = 1) -> dict[str, Any]:
        return await self.list_popular("movie", page=page)

    async def get_popular_tv(self, page: int = 1) -> dict[str, Any]:
        return await self.list_popular("tv", page=page)

    async def get_top_rated_movies(self, page: int = 1) -> dict[str, Any]:
        return await self.list_top_rated("movie", page=page)

    async def get_top_rated_tv(self, page: int = 1) -> dict[str, Any]:
        return await self.list_top_rated("tv", page=page)

    async def get_feed(self, category: str = "trending_week", page: int = 1) -> dict[str, Any]:
        """Fetch trending, upcoming, now_playing, or tv_on_the_air feeds from TMDb."""
        feed_map = {
            "trending_day": ("trending/all/day", 3600),
            "trending_week": ("trending/all/week", 3600),
            "upcoming": ("movie/upcoming", 21600),
            "now_playing": ("movie/now_playing", 10800),
            "tv_on_the_air": ("tv/on_the_air", 10800),
        }
        endpoint, ttl = feed_map.get(category, ("trending/all/week", 3600))
        cache_key = f"cache:tmdb:feed:{category}:{page}"
        cached = await get_cache(cache_key)
        if cached:
            return cached

        data = await self._request_with_retry(
            endpoint,
            params={"page": page, "language": "ru-RU"},
        )
        if not data:
            return {"page": page, "results": [], "total_pages": 0, "total_results": 0}

        await set_cache(cache_key, data, ttl_seconds=ttl)
        return data

    async def get_anticipated_movies(self, limit: int = 12, page: int = 1) -> list[dict[str, Any]]:
        """Fetch most anticipated upcoming blockbusters sorted by TMDb popularity."""
        from datetime import date, timedelta

        today = date.today()
        today_str = today.isoformat()
        max_date_str = (today + timedelta(days=540)).isoformat()
        cache_key = f"cache:tmdb:anticipated:{today_str}:{page}:{limit}"
        cached = await get_cache(cache_key)
        if cached is not None:
            return cached

        data = await self._request_with_retry(
            "discover/movie",
            params={
                "language": "ru-RU",
                "sort_by": "popularity.desc",
                "include_adult": "false",
                "primary_release_date.gte": today_str,
                "primary_release_date.lte": max_date_str,
                "page": page,
            },
        )
        results = list((data or {}).get("results") or [])
        if not results and page == 1:
            fallback = await self.get_feed("upcoming", page=1)
            results = [
                r for r in (fallback.get("results") or [])
                if str(r.get("release_date") or "") >= today_str
            ]
            results.sort(key=lambda r: float(r.get("popularity") or 0.0), reverse=True)

        trimmed = [
            {**r, "media_type": "movie"}
            for r in results
            if r.get("id") and r.get("poster_path")
        ][:limit]
        await set_cache(cache_key, trimmed, ttl_seconds=21600)
        return trimmed

    async def get_anticipated_tv(self, limit: int = 12, page: int = 1) -> list[dict[str, Any]]:
        """Fetch most anticipated upcoming TV series sorted by TMDb popularity."""
        from datetime import date, timedelta

        today = date.today()
        today_str = today.isoformat()
        max_date_str = (today + timedelta(days=540)).isoformat()
        cache_key = f"cache:tmdb:anticipated_tv:{today_str}:{page}:{limit}"
        cached = await get_cache(cache_key)
        if cached is not None:
            return cached

        data = await self._request_with_retry(
            "discover/tv",
            params={
                "language": "ru-RU",
                "sort_by": "popularity.desc",
                "include_adult": "false",
                "first_air_date.gte": today_str,
                "first_air_date.lte": max_date_str,
                "page": page,
            },
        )
        results = list((data or {}).get("results") or [])
        trimmed = [
            {
                **r,
                "media_type": "series",
                "title": r.get("name") or r.get("title") or r.get("original_name") or "Noma'lum",
                "original_title": r.get("original_name") or r.get("original_title"),
                "release_date": r.get("first_air_date") or r.get("release_date"),
            }
            for r in results
            if r.get("id") and r.get("poster_path")
        ][:limit]
        await set_cache(cache_key, trimmed, ttl_seconds=21600)
        return trimmed

    async def search(self, query: str, content_type: str = "movie") -> list[dict[str, Any]]:
        """
        Search for movies or TV shows on TMDb.
        content_type: 'movie' or 'tv'
        Supports both title keywords and direct TMDb numeric IDs.
        """
        if not self.api_key:
            logger.warning("TMDB_API_KEY sozlanmagan.")
            return []

        clean_query = query.strip()
        if not clean_query:
            return []

        is_tv_pref = content_type in ("tv", "series", "anime", "dorama")
        endpoint_type = "tv" if is_tv_pref else "movie"
        other_endpoint = "movie" if is_tv_pref else "tv"
        cache_key = f"cache:tmdb:search:v5:{endpoint_type}:{clean_query.lower()}"
        cached = await get_cache(cache_key)
        if cached:
            return cached

        items: list[dict[str, Any]] = []
        seen_keys: set[str] = set()

        # Direct numeric ID check - queries BOTH TV and Movie to prevent missing anime/serials
        if clean_query.isdigit():
            direct_id = int(clean_query)
            try:
                results_direct = await asyncio.gather(
                    self.get_details(direct_id, kind=endpoint_type),
                    self.get_details(direct_id, kind=other_endpoint),
                    return_exceptions=True
                )
                for d in results_direct:
                    if isinstance(d, dict) and d.get("title") and d.get("title") != "Noma'lum":
                        d_id = d.get("tmdb_id") or direct_id
                        d_ctype = d.get("content_type", "movie")
                        seen_key = f"{d_ctype}:{d_id}"
                        if seen_key not in seen_keys:
                            seen_keys.add(seen_key)
                            items.append({
                                "id": d_id,
                                "tmdb_id": d_id,
                                "content_type": d_ctype,
                                "title": d["title"],
                                "title_en": d.get("title_en"),
                                "original_title": d.get("original_title"),
                                "release_year": d.get("release_year"),
                                "poster_url": d.get("poster_url"),
                                "overview": d.get("overview") or "",
                                "vote_average": d.get("tmdb_rating") or 0.0,
                                "vote_count": int(d.get("vote_count") or 0),
                                "popularity": float(d.get("popularity") or 0.0),
                                "adult": bool(d.get("adult", False)),
                                "genre_ids": [g["id"] for g in d.get("genres", []) if isinstance(g, dict) and "id" in g] or d.get("genre_ids") or [],
                            })
            except Exception as e:
                logger.warning(f"To'g'ridan-to'g'ri TMDb ID qidiruvi xatoligi ({clean_query}): {e}")

        # Search preferred endpoint in ru-RU and en-US in parallel so title_en is always populated
        ru_raw, en_raw = await asyncio.gather(
            self._request_with_retry(
                f"search/{endpoint_type}",
                params={"query": clean_query, "language": "ru-RU", "include_adult": "true"},
            ),
            self._request_with_retry(
                f"search/{endpoint_type}",
                params={"query": clean_query, "language": "en-US", "include_adult": "true"},
            ),
            return_exceptions=True,
        )
        data = ru_raw if isinstance(ru_raw, dict) else None
        data_en = en_raw if isinstance(en_raw, dict) else None
        results = list((data or {}).get("results", []))
        curr_endpoint = endpoint_type

        en_titles_by_id: dict[int, str] = {}
        existing_ids = {r.get("id") for r in results}
        for en_item in (data_en or {}).get("results", []):
            en_id = en_item.get("id")
            en_name = en_item.get("title") if endpoint_type == "movie" else en_item.get("name")
            if en_id and en_name:
                en_titles_by_id[en_id] = en_name
            if en_id and en_id not in existing_ids:
                results.append(en_item)
                existing_ids.add(en_id)

        # Fallback to the other endpoint ONLY if content_type was not explicitly series/tv
        if not results and not is_tv_pref:
            o_ru_raw, o_en_raw = await asyncio.gather(
                self._request_with_retry(
                    f"search/{other_endpoint}",
                    params={"query": clean_query, "language": "ru-RU", "include_adult": "true"},
                ),
                self._request_with_retry(
                    f"search/{other_endpoint}",
                    params={"query": clean_query, "language": "en-US", "include_adult": "true"},
                ),
                return_exceptions=True,
            )
            o_ru = o_ru_raw if isinstance(o_ru_raw, dict) else None
            o_en = o_en_raw if isinstance(o_en_raw, dict) else None
            results = list((o_ru or {}).get("results", []))
            o_existing = {r.get("id") for r in results}
            for en_item in (o_en or {}).get("results", []):
                en_id = en_item.get("id")
                en_name = en_item.get("title") if other_endpoint == "movie" else en_item.get("name")
                if en_id and en_name:
                    en_titles_by_id[en_id] = en_name
                if en_id and en_id not in o_existing:
                    results.append(en_item)
                    o_existing.add(en_id)
            if results:
                curr_endpoint = other_endpoint

        for item in results:
            item_id = item["id"]
            seen_key = f"{curr_endpoint}:{item_id}"
            if seen_key in seen_keys:
                continue
            seen_keys.add(seen_key)

            title = item.get("title") if curr_endpoint == "movie" else item.get("name")
            orig_title = item.get("original_title") if curr_endpoint == "movie" else item.get("original_name")
            release_date = item.get("release_date") if curr_endpoint == "movie" else item.get("first_air_date")
            year = None
            if release_date and len(release_date) >= 4 and release_date[:4].isdigit():
                year = int(release_date[:4])

            poster_path = item.get("poster_path")
            poster_url = f"{TMDB_IMAGE_BASE}{poster_path}" if poster_path else None

            items.append({
                "id": item_id,
                "tmdb_id": item_id,
                "content_type": "series" if curr_endpoint == "tv" else "movie",
                "title": title or orig_title or "Noma'lum",
                "title_en": en_titles_by_id.get(item_id),
                "original_title": orig_title,
                "release_year": year,
                "poster_url": poster_url,
                "overview": item.get("overview") or "",
                "vote_average": round(item.get("vote_average", 0.0), 1),
                "vote_count": int(item.get("vote_count") or 0),
                "popularity": float(item.get("popularity") or 0.0),
                "adult": bool(item.get("adult", False)),
                "genre_ids": item.get("genre_ids") or [],
            })

        if items:
            await set_cache(cache_key, items, ttl_seconds=3600)
        return items

    async def get_details(
        self,
        tmdb_id: int,
        kind: str = "movie",
        content_type: str | None = None,
    ) -> dict[str, Any] | None:
        """
        Fetch full details for movie or TV show including credits, videos, translations, and external IDs.
        kind / content_type: 'movie' or 'tv'
        """
        if not self.api_key:
            return None

        effective_kind = content_type or kind or "movie"
        endpoint_type = "tv" if effective_kind in ("tv", "series") else "movie"
        cache_key = f"cache:tmdb:details:v3:{endpoint_type}:{tmdb_id}"
        cached = await get_cache(cache_key)
        if cached:
            return cached

        data = await self._request_with_retry(
            f"{endpoint_type}/{tmdb_id}",
            params={
                "append_to_response": "videos,credits,translations,external_ids",
                "include_video_language": "en,ru,ja,ko,tr,zh,es,fr,de,uz,null",
                "language": "ru-RU",
            },
        )
        if not data:
            return None

        # Fallback overview if Russian is empty
        overview = data.get("overview") or ""
        if not overview:
            en_data = await self._request_with_retry(
                f"{endpoint_type}/{tmdb_id}",
                params={"language": "en-US"},
            )
            if en_data:
                overview = en_data.get("overview") or ""

        title = data.get("title") if endpoint_type == "movie" else data.get("name")
        orig_title = data.get("original_title") if endpoint_type == "movie" else data.get("original_name")
        release_date = data.get("release_date") if endpoint_type == "movie" else data.get("first_air_date")
        year = None
        if release_date and len(release_date) >= 4 and release_date[:4].isdigit():
            year = int(release_date[:4])

        runtime = data.get("runtime")
        if not runtime and endpoint_type == "tv":
            ep_runtimes = data.get("episode_run_time") or []
            if ep_runtimes:
                runtime = ep_runtimes[0]

        # Trailer selection from YouTube
        trailer_url = None
        videos = data.get("videos", {}).get("results", [])
        youtube_trailers = [
            v for v in videos
            if v.get("site") == "YouTube" and v.get("type") in ("Trailer", "Teaser") and v.get("key")
        ]
        if youtube_trailers:
            official = next((v for v in youtube_trailers if v.get("official") and v.get("type") == "Trailer"), None)
            best_video = official or next((v for v in youtube_trailers if v.get("type") == "Trailer"), None) or youtube_trailers[0]
            trailer_url = f"https://www.youtube.com/watch?v={best_video['key']}"
        elif videos:
            yt_any = [v for v in videos if v.get("site") == "YouTube" and v.get("key")]
            if yt_any:
                trailer_url = f"https://www.youtube.com/watch?v={yt_any[0]['key']}"

        # Fetch English data for clean Latin poster, director and cast
        en_data = None
        poster_path = data.get("poster_path")
        try:
            en_data = await self._request_with_retry(
                f"{endpoint_type}/{tmdb_id}",
                params={"language": "en-US", "append_to_response": "credits"},
                timeout=6.0,
            )
            if en_data and en_data.get("poster_path"):
                poster_path = en_data["poster_path"]
        except Exception as e:
            logger.debug(f"TMDb toza posterni olishda xatolik: {e}")

        poster_url = f"{TMDB_IMAGE_BASE}{poster_path}" if poster_path else None

        # Director / Creators (prefer English/Latin names so no Russian Cyrillic leaks)
        en_credits = (en_data or {}).get("credits", {}) if en_data else {}
        en_crew = en_credits.get("crew", [])
        directors = [c.get("name") for c in en_crew if c.get("job") == "Director" and c.get("name")]
        if not directors and endpoint_type == "tv" and en_data:
            directors = [c.get("name") for c in en_data.get("created_by", []) if c.get("name")]

        # Fallback to Russian response if English crew missing, but transliterate to Latin
        if not directors:
            ru_crew = data.get("credits", {}).get("crew", [])
            directors = [cyrillic_to_latin(c.get("name")) for c in ru_crew if c.get("job") == "Director" and c.get("name")]
            if not directors and endpoint_type == "tv":
                directors = [cyrillic_to_latin(c.get("name")) for c in data.get("created_by", []) if c.get("name")]

        director_str = ", ".join(directors[:2]) if directors else None

        # Top 5 Cast (prefer English/Latin names)
        cast_list = [c.get("name") for c in en_credits.get("cast", [])[:5] if c.get("name")]
        if not cast_list:
            ru_cast = data.get("credits", {}).get("cast", [])[:5]
            cast_list = [cyrillic_to_latin(c.get("name")) for c in ru_cast if c.get("name")]
        cast_str = ", ".join(cast_list) if cast_list else None

        # Genres
        genres_raw = data.get("genres", [])
        genres_list = [{"id": g.get("id"), "name": g.get("name")} for g in genres_raw]
        genres_names = ", ".join([g.get("name") for g in genres_raw if g.get("name")])

        vote_avg = data.get("vote_average")
        tmdb_rating = round(vote_avg, 1) if vote_avg is not None else None
        vote_count = data.get("vote_count") or 0
        popularity = data.get("popularity") or 0.0

        # Translations extraction
        trans_list = data.get("translations", {}).get("translations", [])
        title_ru = title
        title_en = (
            (en_data.get("title") if endpoint_type == "movie" else en_data.get("name"))
            if en_data
            else None
        )
        title_uz = None
        for tr in trans_list:
            iso = tr.get("iso_639_1")
            t_data = tr.get("data") or {}
            cand_title = t_data.get("title") or t_data.get("name")
            if not cand_title:
                continue
            if iso == "ru" and not title_ru:
                title_ru = cand_title
            elif iso == "en" and not title_en:
                title_en = cand_title
            elif iso == "uz":
                title_uz = cand_title
        if not title_en and orig_title and all(ord(ch) < 128 for ch in orig_title):
            title_en = orig_title

        if not trailer_url:
            trailer_url = await search_youtube_trailer(
                title=title_en or orig_title or title or "",
                year=year,
                orig_title=orig_title,
                alt_title=title_ru or title,
            )

        # External IDs extraction
        ext_ids = data.get("external_ids") or {}
        imdb_id = ext_ids.get("imdb_id")
        tvdb_id = ext_ids.get("tvdb_id")

        # Structured people & studio metadata for Variant A auto-collections (zero extra HTTP calls)
        def _person_entry(c: dict[str, Any], use_lat: bool = False) -> dict[str, Any]:
            nm = cyrillic_to_latin(c.get("name")) if use_lat else c.get("name")
            return {
                "id": c.get("id"),
                "name": (nm or "").strip(),
                "photo_url": f"{TMDB_IMAGE_BASE}{c['profile_path']}" if c.get("profile_path") else None,
            }

        cast_src = en_credits.get("cast") or data.get("credits", {}).get("cast") or []
        use_lat_cast = not en_credits.get("cast")
        cast_people = [_person_entry(c, use_lat_cast) for c in cast_src[:5] if c.get("id") and c.get("name")]

        crew_src = en_crew or data.get("credits", {}).get("crew") or []
        use_lat_crew = not en_crew
        dir_src = [c for c in crew_src if c.get("job") == "Director" and c.get("id") and c.get("name")]
        if not dir_src and endpoint_type == "tv":
            dir_src = [c for c in ((en_data or data).get("created_by") or []) if c.get("id") and c.get("name")]
        director_people = [_person_entry(c, use_lat_crew) for c in dir_src[:2]]
        composers = [
            _person_entry(c, use_lat_crew)
            for c in crew_src
            if c.get("job") in ("Original Music Composer", "Music") and c.get("id") and c.get("name")
        ][:2]
        writers = [
            _person_entry(c, use_lat_crew)
            for c in crew_src
            if c.get("job") in ("Screenplay", "Writer") and c.get("id") and c.get("name")
        ][:2]
        pc_src = (en_data or {}).get("production_companies") or data.get("production_companies") or []
        production_companies = [
            {
                "id": pc.get("id"),
                "name": (pc.get("name") or "").strip(),
                "logo_url": f"{TMDB_IMAGE_BASE}{pc['logo_path']}" if pc.get("logo_path") else None,
            }
            for pc in pc_src[:5]
            if pc.get("id") and pc.get("name")
        ]

        result = {
            "tmdb_id": tmdb_id,
            "content_type": "series" if endpoint_type == "tv" else "movie",
            "title": title or orig_title or "Noma'lum",
            "original_title": orig_title,
            "title_ru": title_ru or title or orig_title,
            "title_en": title_en or orig_title or title,
            "title_uz": title_uz,
            "overview": overview,
            "release_year": year,
            "runtime": runtime,
            "tmdb_rating": tmdb_rating,
            "vote_average": tmdb_rating,
            "vote_count": vote_count,
            "popularity": popularity,
            "poster_url": poster_url,
            "trailer_url": trailer_url,
            "director": director_str,
            "cast": cast_str,
            "genres_raw": genres_list,
            "genres_str": genres_names,
            "adult": bool(data.get("adult", False)),
            "imdb_id": imdb_id,
            "tvdb_id": tvdb_id,
            "external_ids": ext_ids,
            "original_language": data.get("original_language"),
            "origin_country": [str(c).upper() for c in (data.get("origin_country") or []) if c],
            "production_country_codes": [
                str(c.get("iso_3166_1")).upper()
                for c in (data.get("production_countries") or [])
                if isinstance(c, dict) and c.get("iso_3166_1")
            ],
            "tmdb_status": data.get("status"),
            "release_date": release_date,
            "belongs_to_collection": data.get("belongs_to_collection"),
            "production_companies": production_companies,
            "cast_people": cast_people,
            "director_people": director_people,
            "composers": composers,
            "writers": writers,
        }

        # TV-specific metadata
        if endpoint_type == "tv":
            seasons_info = []
            for s in data.get("seasons", []):
                s_num = s.get("season_number")
                if s_num is not None and s_num > 0:
                    seasons_info.append({
                        "season_number": s_num,
                        "name": s.get("name") or f"{s_num}-mavsum",
                        "episode_count": s.get("episode_count") or 0,
                    })
            result["seasons"] = seasons_info
            result["number_of_seasons"] = data.get("number_of_seasons")
            result["number_of_episodes"] = data.get("number_of_episodes")
            result["in_production"] = bool(data.get("in_production", False))
            result["first_air_date"] = data.get("first_air_date")
            result["last_air_date"] = data.get("last_air_date")

        # Cache details for 24 hours
        await set_cache(cache_key, result, ttl_seconds=86400)
        return result

    async def get_textless_poster(
        self,
        tmdb_id: int,
        content_type: str = "movie",
        reference_bytes: bytes | None = None,
        placement: str = "bottom",
        max_mae: float = 25.0,
    ) -> str | None:
        """TMDb'dan matnsiz (iso_639_1=null/xx) eng sifatli yoki reference_bytes ga mos egizak posterni oladi."""
        if not self.api_key or not tmdb_id:
            return None
        endpoint_type = "tv" if content_type in ("tv", "series") else "movie"
        cache_key = f"tmdb:textless_posters_list:{endpoint_type}:{tmdb_id}"
        textless = await get_cache(cache_key)
        if textless is None:
            data = await self._request_with_retry(
                f"{endpoint_type}/{tmdb_id}/images",
                params={"include_image_language": "null,xx"},
                timeout=6.0,
            )
            posters = (data or {}).get("posters") or []
            textless = [p for p in posters if p.get("iso_639_1") in (None, "", "xx") and p.get("file_path")]
            if data is not None:
                await set_cache(cache_key, textless, ttl_seconds=86400 if textless else 43200)

        if not textless:
            return None

        if reference_bytes:
            import io
            import numpy as np
            from PIL import Image

            try:
                ref_arr = np.asarray(
                    Image.open(io.BytesIO(reference_bytes)).convert("RGB").resize((92, 138)),
                    dtype=np.float32,
                )
                scene_slice = slice(45, 138) if placement == "top" else slice(0, 95)
                ref_roi = ref_arr[scene_slice, :]
                candidates = textless[:15]

                async def _fetch_mae(client: httpx.AsyncClient, p: dict) -> tuple[float, dict]:
                    fp = p["file_path"]
                    try:
                        r = await client.get(f"https://image.tmdb.org/t/p/w92{fp}")
                        if r.status_code != 200:
                            return (999.0, p)
                        c_arr = np.asarray(
                            Image.open(io.BytesIO(r.content)).convert("RGB").resize((92, 138)),
                            dtype=np.float32,
                        )
                        mae = float(np.mean(np.abs(ref_roi - c_arr[scene_slice, :])))
                        return (mae, p)
                    except Exception as exc:
                        logger.debug("Textless twin MAE probe failed (%s): %s", fp, exc)
                        return (999.0, p)

                async with httpx.AsyncClient(timeout=8.0) as client:
                    scored = await asyncio.gather(*(_fetch_mae(client, c) for c in candidates))
                best_mae, best_p = min(scored, key=lambda x: x[0])
                if best_mae <= max_mae:
                    return f"{TMDB_IMAGE_BASE}{best_p['file_path']}"
                logger.info("No matching textless twin for %s #%s (min_mae=%.2f)", endpoint_type, tmdb_id, best_mae)
                return None
            except Exception as exc:
                logger.debug("Reference twin matching fallback (%s #%s): %s", endpoint_type, tmdb_id, exc)

        best = max(
            textless,
            key=lambda p: (
                float(p.get("vote_average") or 0.0),
                int(p.get("vote_count") or 0),
                int(p.get("width") or 0),
            ),
        )
        return f"{TMDB_IMAGE_BASE}{best['file_path']}"


    async def get_credits_and_details(
        self,
        tmdb_id: int,
        kind: str = "movie",
    ) -> dict[str, Any]:
        """
        TMDb orqali Suratga olish guruhi (Aktyorlar, Rejissyor, Muallif, Produserlar)
        hamda film/serialning qo'shimcha parametrlarini (Asl nomi, Davlati, Studiya, Holati)
        bitta birlashtirilgan paketda keshlab qaytaradi.
        """
        if not self.api_key or not tmdb_id:
            return {"items": [], "details": None}

        endpoint_type = "tv" if kind in ("tv", "series") else "movie"
        cache_key = f"tmdb:credits_and_details:{endpoint_type}:{tmdb_id}"
        cached = await get_cache(cache_key)
        if cached is not None:
            return cached

        # Parallel fetch details and credits with ru-RU (fallback en-US)
        details_task = self._request_with_retry(
            f"{endpoint_type}/{tmdb_id}",
            params={"language": "ru-RU"},
        )
        credits_task = self._request_with_retry(
            f"{endpoint_type}/{tmdb_id}/credits",
            params={"language": "ru-RU"},
        )
        details_raw, credits_raw = await asyncio.gather(details_task, credits_task)

        if not details_raw:
            details_raw = await self._request_with_retry(
                f"{endpoint_type}/{tmdb_id}",
                params={"language": "en-US"},
            )
        if not credits_raw:
            credits_raw = await self._request_with_retry(
                f"{endpoint_type}/{tmdb_id}/credits",
                params={"language": "en-US"},
            )

        details_raw = details_raw or {}
        credits_raw = credits_raw or {}

        items: list[dict[str, Any]] = []
        seen_ids: set[int] = set()

        # 1. Creators (for TV)
        for creator in details_raw.get("created_by", []):
            cid = creator.get("id")
            if not cid or cid in seen_ids:
                continue
            seen_ids.add(cid)
            name = creator.get("name") or creator.get("original_name") or "Muallif"
            profile_path = creator.get("profile_path")
            photo_url = f"{TMDB_IMAGE_BASE}{profile_path}" if profile_path else None
            items.append({
                "id": cid,
                "name": name,
                "role": "Rejissyor / Muallif",
                "character": "Creator",
                "photo_url": photo_url,
                "order": 0,
            })

        # 2. Key Crew mapping
        job_map = {
            "Director": "Rejissyor",
            "Screenplay": "Ssenariy muallifi",
            "Writer": "Ssenariy muallifi",
            "Story": "Ssenariy muallifi",
            "Producer": "Produser",
            "Executive Producer": "Bosh produser",
            "Director of Photography": "Operator",
            "Original Music Composer": "Bastakor",
            "Music": "Bastakor",
        }
        crew_raw = credits_raw.get("crew", [])
        key_crew_items: list[dict[str, Any]] = []
        for member in crew_raw:
            job = member.get("job")
            if job not in job_map:
                continue
            pid = member.get("id")
            if not pid or pid in seen_ids:
                continue
            seen_ids.add(pid)
            name = member.get("name") or member.get("original_name") or "Ijodkor"
            profile_path = member.get("profile_path")
            photo_url = f"{TMDB_IMAGE_BASE}{profile_path}" if profile_path else None

            key_crew_items.append({
                "id": pid,
                "name": name,
                "role": job_map[job],
                "character": job,
                "photo_url": photo_url,
                "order": 1,
            })
            if len(key_crew_items) >= 8:
                break

        # 3. Actors (Cast)
        cast_raw = credits_raw.get("cast", [])
        cast_items: list[dict[str, Any]] = []
        for member in cast_raw[:16]:
            pid = member.get("id")
            if not pid or pid in seen_ids:
                continue
            seen_ids.add(pid)
            name = member.get("name") or member.get("original_name") or "Aktyor"
            profile_path = member.get("profile_path")
            photo_url = f"{TMDB_IMAGE_BASE}{profile_path}" if profile_path else None
            character = member.get("character")

            cast_items.append({
                "id": pid,
                "name": name,
                "role": "Aktyor",
                "character": character,
                "photo_url": photo_url,
                "order": 2,
            })

        # Combine: Creators & Key Directors first, then top actors, then remaining key crew
        items = items + key_crew_items[:3] + cast_items + key_crew_items[3:]

        # 4. Details dictionary
        country_map = {
            "United States of America": "AQSH",
            "United States": "AQSH",
            "United Kingdom": "Buyuk Britaniya",
            "Russia": "Rossiya",
            "France": "Fransiya",
            "Germany": "Germaniya",
            "Japan": "Yaponiya",
            "South Korea": "Janubiy Koreya",
            "Turkey": "Turkiya",
            "India": "Hindiston",
            "Uzbekistan": "O'zbekiston",
            "Canada": "Kanada",
            "Spain": "Ispaniya",
            "Italy": "Italiya",
            "China": "Xitoy",
        }
        status_map = {
            "Ended": "Tugallangan",
            "Returning Series": "Davom etmoqda",
            "Released": "Premyera qilingan",
            "In Production": "Suratga olinmoqda",
            "Post Production": "Tayyorlanmoqda",
        }

        raw_countries = [c.get("name") for c in details_raw.get("production_countries", []) if c.get("name")]
        countries = [country_map.get(c, c) for c in raw_countries[:4]]

        companies = [c.get("name") for c in details_raw.get("production_companies", [])[:4] if c.get("name")]

        raw_status = details_raw.get("status")
        status = status_map.get(raw_status, raw_status) if raw_status else None

        orig_title = details_raw.get("original_title") or details_raw.get("original_name")
        release_date = details_raw.get("release_date") or details_raw.get("first_air_date")

        runtime = None
        if endpoint_type == "movie" and details_raw.get("runtime"):
            runtime = f"{details_raw.get('runtime')} daqiqa"
        elif endpoint_type == "tv" and details_raw.get("number_of_episodes"):
            ep_time = details_raw.get("episode_run_time")
            if ep_time and len(ep_time) > 0:
                runtime = f"{details_raw.get('number_of_episodes')} qism (~{ep_time[0]} daqiqa)"
            else:
                runtime = f"{details_raw.get('number_of_episodes')} qism"

        budget = None
        if details_raw.get("budget", 0) > 0:
            budget = f"${details_raw['budget']:,}"

        revenue = None
        if details_raw.get("revenue", 0) > 0:
            revenue = f"${details_raw['revenue']:,}"

        details_dict = {
            "original_title": orig_title,
            "countries": countries,
            "companies": companies,
            "release_date": release_date,
            "status": status,
            "runtime": runtime,
            "budget": budget,
            "revenue": revenue,
            "tagline": details_raw.get("tagline"),
        }

        result = {"items": items, "details": details_dict}
        await set_cache(cache_key, result, ttl_seconds=86400)
        return result

    async def get_credits(
        self,
        tmdb_id: int,
        kind: str = "movie",
    ) -> list[dict[str, Any]]:
        res = await self.get_credits_and_details(tmdb_id, kind=kind)
        return res.get("items", [])

    async def get_person_filmography(
        self,
        person_id: int,
    ) -> list[dict[str, Any]]:
        """
        Aktyor yoki ijodkorning TMDb dagi filmlari ro'yxatini (filmografiyasini) keshlab qaytaradi.
        """
        if not self.api_key or not person_id:
            return []

        cache_key = f"tmdb:person_filmography:{person_id}"
        cached = await get_cache(cache_key)
        if cached is not None:
            return cached

        data = await self._request_with_retry(
            f"person/{person_id}/movie_credits",
            params={"language": "ru-RU"},
        )
        if not data:
            data = await self._request_with_retry(
                f"person/{person_id}/movie_credits",
                params={"language": "en-US"},
            )

        if not data:
            await set_cache(cache_key, [], ttl_seconds=86400)
            return []

        cast_list = data.get("cast", [])
        crew_list = data.get("crew", [])

        key_jobs = {"Director", "Producer", "Screenplay", "Writer", "Director of Photography", "Original Music Composer"}
        priority_crew = [c for c in crew_list if c.get("job") in key_jobs]

        combined = []
        seen = set()
        for m in cast_list:
            mid = m.get("id")
            if mid and mid not in seen:
                seen.add(mid)
                combined.append(m)
        for m in priority_crew:
            mid = m.get("id")
            if mid and mid not in seen:
                seen.add(mid)
                combined.append(m)

        if not combined:
            combined = cast_list or crew_list

        combined.sort(key=lambda x: (x.get("vote_count") or 0) + (x.get("popularity") or 0), reverse=True)

        items: list[dict[str, Any]] = []
        seen_ids: set[int] = set()
        for m in combined[:25]:
            mid = m.get("id")
            if not mid or mid in seen_ids:
                continue
            seen_ids.add(mid)
            title = m.get("title") or m.get("original_title") or "Nomsiz film"
            rel_date = m.get("release_date") or ""
            year = int(rel_date[:4]) if len(rel_date) >= 4 and rel_date[:4].isdigit() else None
            poster_path = m.get("poster_path")
            poster_url = f"{TMDB_IMAGE_BASE}{poster_path}" if poster_path else None
            role_desc = m.get("character") or m.get("job")

            items.append({
                "tmdb_id": mid,
                "title": title,
                "original_title": m.get("original_title"),
                "release_year": year,
                "release_date": rel_date,
                "poster_url": poster_url,
                "character": role_desc,
                "vote_average": round(m.get("vote_average", 0), 1) if m.get("vote_average") else None,
            })

        await set_cache(cache_key, items, ttl_seconds=86400)
        return items

    async def get_person_details(
        self,
        person_id: int,
    ) -> dict[str, Any] | None:
        """Aktyor haqida to'liq ma'lumot (TMDb)."""
        if not self.api_key or not person_id:
            return None

        cache_key = f"tmdb:person_details:{person_id}"
        cached = await get_cache(cache_key)
        if cached is not None:
            return cached

        data = await self._request_with_retry(
            f"person/{person_id}",
            params={"language": "ru-RU"},
        )
        if not data:
            data = await self._request_with_retry(
                f"person/{person_id}",
                params={"language": "en-US"},
            )

        if not data:
            return None

        profile_path = data.get("profile_path")
        res = {
            "id": data.get("id"),
            "name": data.get("name"),
            "biography": data.get("biography"),
            "birthday": data.get("birthday"),
            "place_of_birth": data.get("place_of_birth"),
            "photo_url": f"{TMDB_IMAGE_BASE}{profile_path}" if profile_path else None,
            "known_for_department": data.get("known_for_department"),
        }
        await set_cache(cache_key, res, ttl_seconds=86400)
        return res

    async def search_collection(self, query: str) -> list[dict[str, Any]]:
        """Search TMDb official movie franchises/collections."""
        q = (query or "").strip()
        if not self.api_key or len(q) < 2:
            return []
        cache_key = f"tmdb:search_collection:{q.lower()}"
        cached = await get_cache(cache_key)
        if cached is not None:
            return cached
        data = await self._request_with_retry("search/collection", params={"query": q, "language": "ru-RU"})
        results = (data or {}).get("results") or []
        if len(results) < 2:
            en_data = await self._request_with_retry("search/collection", params={"query": q, "language": "en-US"})
            seen = {r.get("id") for r in results}
            for r in (en_data or {}).get("results") or []:
                if r.get("id") and r.get("id") not in seen:
                    results.append(r)
                    seen.add(r.get("id"))
        out = [
            {
                "id": r["id"],
                "name": r.get("name") or r.get("original_name") or "",
                "overview": r.get("overview") or "",
                "poster_url": f"{TMDB_IMAGE_BASE}{r['poster_path']}" if r.get("poster_path") else None,
            }
            for r in results[:12]
            if r.get("id")
        ]
        await set_cache(cache_key, out, ttl_seconds=86400)
        return out

    async def get_collection_details(self, collection_id: int) -> dict[str, Any] | None:
        """Fetch official TMDb collection metadata and parts sorted by release_date."""
        if not self.api_key or not collection_id:
            return None
        cache_key = f"tmdb:collection:v3:{collection_id}"
        cached = await get_cache(cache_key)
        if cached is not None:
            return cached
        data = await self._request_with_retry(f"collection/{collection_id}", params={"language": "en-US"})
        if not data:
            data = await self._request_with_retry(f"collection/{collection_id}", params={"language": "ru-RU"})
        if not data:
            return None
        raw_name = (data.get("name") or "").strip()
        clean_name = re.sub(r"\s*[-–:]?\s*\bCollection\b\s*$", "", raw_name, flags=re.IGNORECASE).strip()
        clean_name = re.sub(r"^\s*Коллекция\s*[«\"]?|[»\"]?\s*$", "", clean_name, flags=re.IGNORECASE).strip() or raw_name
        parts = []
        for p in data.get("parts") or []:
            pid = p.get("id")
            if not pid:
                continue
            rel = p.get("release_date") or ""
            yr = int(rel[:4]) if len(rel) >= 4 and rel[:4].isdigit() else None
            parts.append({
                "tmdb_id": pid,
                "content_type": "movie",
                "title": p.get("title") or p.get("original_title") or "",
                "original_title": p.get("original_title"),
                "release_year": yr,
                "release_date": rel,
                "poster_url": f"{TMDB_IMAGE_BASE}{p['poster_path']}" if p.get("poster_path") else None,
                "vote_average": round(float(p.get("vote_average") or 0.0), 1),
                "vote_count": int(p.get("vote_count") or 0),
                "popularity": float(p.get("popularity") or 0.0),
                "adult": bool(p.get("adult", False)),
            })
        parts.sort(key=lambda x: (x.get("release_date") or "9999-99-99", x["tmdb_id"]))
        res = {
            "id": data.get("id"),
            "name": clean_name,
            "overview": data.get("overview") or "",
            "poster_url": f"{TMDB_IMAGE_BASE}{data['poster_path']}" if data.get("poster_path") else None,
            "banner_url": f"{TMDB_IMAGE_BASE}{data['backdrop_path']}" if data.get("backdrop_path") else None,
            "parts": parts,
        }
        await set_cache(cache_key, res, ttl_seconds=86400)
        return res

    async def search_person(self, query: str) -> list[dict[str, Any]]:
        """Search TMDb actors/directors."""
        q = (query or "").strip()
        if not self.api_key or len(q) < 2:
            return []
        cache_key = f"tmdb:search_person:{q.lower()}"
        cached = await get_cache(cache_key)
        if cached is not None:
            return cached
        data = await self._request_with_retry("search/person", params={"query": q, "language": "ru-RU"})
        results = (data or {}).get("results") or []
        out = [
            {
                "id": r["id"],
                "name": r.get("name") or "",
                "known_for_department": r.get("known_for_department") or "",
                "photo_url": f"{TMDB_IMAGE_BASE}{r['profile_path']}" if r.get("profile_path") else None,
                "popularity": round(float(r.get("popularity") or 0), 1),
                "known_for": [k.get("title") or k.get("name") for k in (r.get("known_for") or [])[:3] if k.get("title") or k.get("name")],
            }
            for r in results[:12]
            if r.get("id")
        ]
        await set_cache(cache_key, out, ttl_seconds=86400)
        return out

    async def get_person_combined_credits(self, person_id: int) -> list[dict[str, Any]]:
        """Fetch deduplicated movie & TV credits with role_type ('cast' | 'director' | 'composer' | 'writer')."""
        if not self.api_key or not person_id:
            return []
        cache_key = f"tmdb:person_combined:v2:{person_id}"
        cached = await get_cache(cache_key)
        if cached is not None:
            return cached
        data = await self._request_with_retry(f"person/{person_id}/combined_credits", params={"language": "ru-RU"})
        if not data:
            data = await self._request_with_retry(f"person/{person_id}/combined_credits", params={"language": "en-US"})
        if not data:
            return []
        items: list[dict[str, Any]] = []
        seen: set[tuple[str, int, str]] = set()
        for entry, default_role in ((c, "cast") for c in data.get("cast") or []):
            mtype = "series" if entry.get("media_type") == "tv" else "movie"
            tid = entry.get("id")
            if not tid or (mtype, tid, default_role) in seen:
                continue
            seen.add((mtype, tid, default_role))
            rel = entry.get("release_date") or entry.get("first_air_date") or ""
            yr = int(rel[:4]) if len(rel) >= 4 and rel[:4].isdigit() else None
            items.append({
                "tmdb_id": tid,
                "content_type": mtype,
                "title": entry.get("title") or entry.get("name") or "",
                "original_title": entry.get("original_title") or entry.get("original_name"),
                "release_year": yr,
                "release_date": rel,
                "poster_url": f"{TMDB_IMAGE_BASE}{entry['poster_path']}" if entry.get("poster_path") else None,
                "role": entry.get("character") or "Actor",
                "role_type": "cast",
                "vote_count": entry.get("vote_count") or 0,
            })
        crew_role_map = {
            "Director": "director",
            "Series Director": "director",
            "Original Music Composer": "composer",
            "Music": "composer",
            "Screenplay": "writer",
            "Writer": "writer",
            "Story": "writer",
        }
        for entry in data.get("crew") or []:
            job = str(entry.get("job") or "")
            role_type = crew_role_map.get(job)
            if not role_type:
                continue
            mtype = "series" if entry.get("media_type") == "tv" else "movie"
            tid = entry.get("id")
            if not tid or (mtype, tid, role_type) in seen:
                continue
            seen.add((mtype, tid, role_type))
            rel = entry.get("release_date") or entry.get("first_air_date") or ""
            yr = int(rel[:4]) if len(rel) >= 4 and rel[:4].isdigit() else None
            items.append({
                "tmdb_id": tid,
                "content_type": mtype,
                "title": entry.get("title") or entry.get("name") or "",
                "original_title": entry.get("original_title") or entry.get("original_name"),
                "release_year": yr,
                "release_date": rel,
                "poster_url": f"{TMDB_IMAGE_BASE}{entry['poster_path']}" if entry.get("poster_path") else None,
                "role": job,
                "role_type": role_type,
                "vote_count": entry.get("vote_count") or 0,
            })
        items.sort(key=lambda x: (x.get("release_date") or "9999-99-99", x["tmdb_id"]))
        await set_cache(cache_key, items, ttl_seconds=86400)
        return items

    async def search_company(self, query: str) -> list[dict[str, Any]]:
        """Search TMDb production studios/companies (Pixar, Marvel Studios, Ghibli, etc.)."""
        q = (query or "").strip()
        if not self.api_key or len(q) < 2:
            return []
        cache_key = f"tmdb:search_company:{q.lower()}"
        cached = await get_cache(cache_key)
        if cached is not None:
            return cached
        data = await self._request_with_retry("search/company", params={"query": q})
        out = [
            {
                "id": r["id"],
                "name": r.get("name") or "",
                "overview": r.get("origin_country") or "",
                "poster_url": f"{TMDB_IMAGE_BASE}{r['logo_path']}" if r.get("logo_path") else None,
            }
            for r in ((data or {}).get("results") or [])[:12]
            if r.get("id")
        ]
        await set_cache(cache_key, out, ttl_seconds=86400)
        return out

    async def search_keyword(self, query: str) -> list[dict[str, Any]]:
        """Search TMDb thematic keywords (time travel, zombie, space, survival, etc.)."""
        q = (query or "").strip()
        if not self.api_key or len(q) < 2:
            return []
        cache_key = f"tmdb:search_keyword:{q.lower()}"
        cached = await get_cache(cache_key)
        if cached is not None:
            return cached
        data = await self._request_with_retry("search/keyword", params={"query": q})
        out = [
            {"id": r["id"], "name": r.get("name") or "", "overview": f"TMDb keyword #{r['id']}", "poster_url": None}
            for r in ((data or {}).get("results") or [])[:12]
            if r.get("id")
        ]
        await set_cache(cache_key, out, ttl_seconds=86400)
        return out

    async def discover_by_filters(
        self,
        *,
        company_id: int | None = None,
        keyword_id: int | None = None,
        country: str | None = None,
        language: str | None = None,
        year: int | None = None,
        min_rating: float | None = None,
        content_type: str = "movie",
        pages: int = 3,
    ) -> list[dict[str, Any]]:
        """Discover TMDb movies/TV series matching studio, keyword, country, language, year, or rating."""
        if not self.api_key:
            return []
        ep_types = ["movie", "tv"] if content_type == "both" else (["tv"] if content_type in ("tv", "series") else ["movie"])
        out: list[dict[str, Any]] = []
        seen: set[tuple[str, int]] = set()
        for ep in ep_types:
            params: dict[str, Any] = {"language": "ru-RU", "sort_by": "popularity.desc"}
            if company_id:
                params["with_companies"] = str(company_id)
            if keyword_id:
                params["with_keywords"] = str(keyword_id)
            if country:
                params["with_origin_country"] = country.upper()
            if language:
                params["with_original_language"] = language.lower()
            if year:
                params["primary_release_year" if ep == "movie" else "first_air_date_year"] = int(year)
            if min_rating is not None:
                params["vote_average.gte"] = float(min_rating)
                params["vote_count.gte"] = 50
            for page in range(1, max(1, min(pages, 5)) + 1):
                data = await self._request_with_retry(f"discover/{ep}", params={**params, "page": page})
                results = (data or {}).get("results") or []
                if not results:
                    break
                for r in results:
                    tid = r.get("id")
                    mtype = "series" if ep == "tv" else "movie"
                    if not tid or (mtype, tid) in seen:
                        continue
                    seen.add((mtype, tid))
                    rel = r.get("release_date") or r.get("first_air_date") or ""
                    yr = int(rel[:4]) if len(rel) >= 4 and rel[:4].isdigit() else None
                    out.append({
                        "tmdb_id": tid,
                        "content_type": mtype,
                        "title": r.get("title") or r.get("name") or "",
                        "original_title": r.get("original_title") or r.get("original_name"),
                        "release_year": yr,
                        "release_date": rel,
                        "poster_url": f"{TMDB_IMAGE_BASE}{r['poster_path']}" if r.get("poster_path") else None,
                    })
                if page >= int((data or {}).get("total_pages") or 1):
                    break
        out.sort(key=lambda x: (x.get("release_date") or "9999-99-99", x["tmdb_id"]))
        return out

    async def get_similar_items(self, tmdb_id: int, content_type: str = "movie") -> list[dict[str, Any]]:
        """Fetch recommended/similar movies or TV shows for a seed TMDb ID."""
        if not self.api_key or not tmdb_id:
            return []
        ep = "tv" if content_type in ("tv", "series") else "movie"
        out: list[dict[str, Any]] = []
        seen: set[int] = set()
        for sub in ("recommendations", "similar"):
            data = await self._request_with_retry(f"{ep}/{tmdb_id}/{sub}", params={"language": "ru-RU", "page": 1})
            for r in (data or {}).get("results") or []:
                tid = r.get("id")
                if not tid or tid in seen:
                    continue
                seen.add(tid)
                rel = r.get("release_date") or r.get("first_air_date") or ""
                yr = int(rel[:4]) if len(rel) >= 4 and rel[:4].isdigit() else None
                out.append({
                    "tmdb_id": tid,
                    "content_type": "series" if ep == "tv" else "movie",
                    "title": r.get("title") or r.get("name") or "",
                    "release_year": yr,
                    "release_date": rel,
                    "poster_url": f"{TMDB_IMAGE_BASE}{r['poster_path']}" if r.get("poster_path") else None,
                })
        return out

    async def get_images_meta(self, tmdb_id: int, content_type: str = "movie") -> dict[str, str | None]:
        """Return best transparent title logo (PNG) and textless widescreen backdrop (16:9)."""
        if not self.api_key or not tmdb_id:
            return {"logo_url": None, "backdrop_url": None}
        ep = "tv" if content_type in ("tv", "series") else "movie"
        cache_key = f"tmdb:images:{ep}:{tmdb_id}"
        cached = await get_cache(cache_key)
        if cached is not None:
            return cached
        data = await self._request_with_retry(
            f"{ep}/{tmdb_id}/images",
            params={"include_image_language": "en,ru,null"},
        )
        logos = [l for l in ((data or {}).get("logos") or []) if l.get("file_path")]
        # Prefer en -> ru -> null, then highest vote_average & width
        lang_prio = {"en": 0, "ru": 1, None: 2, "": 2}
        logos.sort(key=lambda x: (lang_prio.get(x.get("iso_639_1"), 3), -(x.get("vote_average") or 0), -(x.get("width") or 0)))
        logo_url = f"https://image.tmdb.org/t/p/w500{logos[0]['file_path']}" if logos else None

        backdrops = [b for b in ((data or {}).get("backdrops") or []) if b.get("file_path")]
        # Prefer textless (iso_639_1 is None) backdrops first
        backdrops.sort(key=lambda x: (0 if not x.get("iso_639_1") else 1, -(x.get("vote_average") or 0), -(x.get("width") or 0)))
        backdrop_url = f"https://image.tmdb.org/t/p/w1280{backdrops[0]['file_path']}" if backdrops else None

        res = {"logo_url": logo_url, "backdrop_url": backdrop_url}
        await set_cache(cache_key, res, ttl_seconds=86400)
        return res

    async def get_certification_and_releases(self, tmdb_id: int, content_type: str = "movie") -> dict[str, str | None]:
        """Return official age certification ('0+'..'18+'), theatrical & digital release dates."""
        empty = {"age_rating": None, "theatrical_release_date": None, "digital_release_date": None}
        if not self.api_key or not tmdb_id:
            return empty
        ep = "tv" if content_type in ("tv", "series") else "movie"
        cache_key = f"tmdb:cert:{ep}:{tmdb_id}"
        cached = await get_cache(cache_key)
        if cached is not None:
            return cached

        def _norm_cert(raw: str | None) -> str | None:
            c = (raw or "").strip().upper()
            if not c:
                return None
            if c in ("0+", "G", "TV-Y", "TV-G"):
                return "0+"
            if c in ("6+", "PG", "TV-Y7", "TV-PG"):
                return "6+"
            if c in ("12+", "PG-13", "12", "12A"):
                return "12+"
            if c in ("16+", "15", "16", "TV-14"):
                return "16+"
            if c in ("18+", "R", "NC-17", "18", "TV-MA", "X"):
                return "18+"
            return c[:8]

        age_rating = theatrical = digital = None
        if ep == "movie":
            data = await self._request_with_retry(f"movie/{tmdb_id}/release_dates", params={})
            by_cc = {r.get("iso_3166_1"): r.get("release_dates") or [] for r in ((data or {}).get("results") or [])}
            for cc in ("UZ", "RU", "US", "GB"):
                entries = by_cc.get(cc) or []
                for e in entries:
                    if not age_rating and e.get("certification"):
                        age_rating = _norm_cert(e.get("certification"))
                    rd = str(e.get("release_date") or "")[:10]
                    if len(rd) == 10:
                        if e.get("type") == 3 and (not theatrical or rd < theatrical):
                            theatrical = rd
                        elif e.get("type") == 4 and (not digital or rd < digital):
                            digital = rd
        else:
            data = await self._request_with_retry(f"tv/{tmdb_id}/content_ratings", params={})
            by_cc = {r.get("iso_3166_1"): r.get("rating") for r in ((data or {}).get("results") or [])}
            for cc in ("UZ", "RU", "US", "GB"):
                if by_cc.get(cc):
                    age_rating = _norm_cert(by_cc[cc])
                    break

        res = {
            "age_rating": age_rating,
            "theatrical_release_date": theatrical,
            "digital_release_date": digital,
        }
        await set_cache(cache_key, res, ttl_seconds=86400)
        return res

    async def get_alternative_titles(self, tmdb_id: int, content_type: str = "movie") -> list[str]:
        """Fetch deduplicated multilingual alternative titles for better search indexing."""
        if not self.api_key or not tmdb_id:
            return []
        ep = "tv" if content_type in ("tv", "series") else "movie"
        cache_key = f"tmdb:alt_titles:{ep}:{tmdb_id}"
        cached = await get_cache(cache_key)
        if cached is not None:
            return cached
        data = await self._request_with_retry(f"{ep}/{tmdb_id}/alternative_titles", params={})
        raw_list = (data or {}).get("titles" if ep == "movie" else "results") or []
        seen: set[str] = set()
        out: list[str] = []
        for item in raw_list:
            t = str(item.get("title") or "").strip()
            low = t.lower()
            if len(t) >= 2 and low not in seen:
                seen.add(low)
                out.append(t)
                if len(out) >= 15:
                    break
        await set_cache(cache_key, out, ttl_seconds=86400)
        return out

    async def get_external_ids(self, tmdb_id: int, content_type: str = "movie") -> dict[str, Any]:
        """Fetch IMDb, TVDB, and Wikidata external IDs."""
        if not self.api_key or not tmdb_id:
            return {"imdb_id": None, "tvdb_id": None, "wikidata_id": None}
        ep = "tv" if content_type in ("tv", "series") else "movie"
        cache_key = f"tmdb:ext_ids:{ep}:{tmdb_id}"
        cached = await get_cache(cache_key)
        if cached is not None:
            return cached
        data = await self._request_with_retry(f"{ep}/{tmdb_id}/external_ids", params={})
        res = {
            "imdb_id": (data or {}).get("imdb_id") or None,
            "tvdb_id": (data or {}).get("tvdb_id") or None,
            "wikidata_id": (data or {}).get("wikidata_id") or None,
        }
        await set_cache(cache_key, res, ttl_seconds=86400)
        return res

    async def get_changed_tmdb_ids(self, content_type: str = "movie", page: int = 1) -> list[int]:
        """Fetch TMDb IDs changed in the last 24h (excluding adult items)."""
        if not self.api_key:
            return []
        ep = "tv" if content_type in ("tv", "series") else "movie"
        cache_key = f"tmdb:changes:{ep}:{page}"
        cached = await get_cache(cache_key)
        if cached is not None:
            return cached
        data = await self._request_with_retry(f"{ep}/changes", params={"page": page})
        ids = [
            int(r["id"])
            for r in ((data or {}).get("results") or [])
            if r.get("id") and not r.get("adult")
        ]
        await set_cache(cache_key, ids, ttl_seconds=3600)
        return ids

    async def get_episode_groups(self, tmdb_id: int) -> list[dict[str, Any]]:
        """Fetch TV/Anime story-arc & saga episode groups from TMDb."""
        if not self.api_key or not tmdb_id:
            return []
        cache_key = f"tmdb:ep_groups:{tmdb_id}"
        cached = await get_cache(cache_key)
        if cached is not None:
            return cached
        data = await self._request_with_retry(f"tv/{tmdb_id}/episode_groups", params={})
        out = [
            {
                "id": g.get("id"),
                "name": g.get("name") or "",
                "episode_count": int(g.get("episode_count") or 0),
                "group_count": int(g.get("group_count") or 0),
                "type": int(g.get("type") or 0),
            }
            for g in ((data or {}).get("results") or [])[:12]
            if g.get("id")
        ]
        await set_cache(cache_key, out, ttl_seconds=86400)
        return out


tmdb_client = TMDbClient()
