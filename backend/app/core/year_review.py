"""Year-End Review ('2026-yil sarhisobi') aggregation & Tashkent timezone gate."""
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.achievements import ACHIEVEMENTS
from app.core.cache import get_cache, set_cache
from app.infrastructure.db.models.achievement import UserAchievementModel
from app.infrastructure.db.models.content_request import ContentRequestModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.review import ReviewModel
from app.infrastructure.db.models.series import EpisodeModel, SeasonModel, SeriesModel
from app.infrastructure.db.models.user import UserModel
from app.infrastructure.db.models.watch_history import WatchHistoryModel
from app.infrastructure.db.query_filters import DORAMA_KEYWORDS, MULTFILM_KEYWORDS

TASHKENT_TZ = timezone(timedelta(hours=5))

BUCKET_META: list[tuple[str, str, str]] = [
    ("anime", "Animelar", "⚡"),
    ("kino", "Kinolar", "🎬"),
    ("serial", "Seriallar", "📺"),
    ("dorama", "Doramalar", "🎭"),
    ("multfilm", "Multfilmlar", "🎨"),
]
BUCKET_ORDER = {key: idx for idx, (key, _, _) in enumerate(BUCKET_META)}
BUCKET_LABELS = {key: label for key, label, _ in BUCKET_META}
BUCKET_ICONS = {key: icon for key, _, icon in BUCKET_META}

MONTH_INITIALS = ("Y", "F", "M", "A", "M", "I", "I", "A", "S", "O", "N", "D")
MONTH_NAMES_UZ = (
    "Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun",
    "Iyul", "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr",
)
MONTH_GENITIVE_UZ = (
    "yanvar", "fevral", "mart", "aprel", "may", "iyun",
    "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr",
)

EXCLUDED_GENRE_TOKENS = {
    "kino", "kinolar", "serial", "seriallar", "anime", "animelar",
    "dorama", "doramalar", "multfilm", "multfilmlar", "multik",
    "animatsiya", "animatsion", "18+", "kattalar", "barchasi",
}


def get_year_review_window(year: int) -> tuple[datetime, datetime]:
    """Return (unlock_at, window_end) in Asia/Tashkent (UTC+5): Jan 1 00:00 -> Jan 15 00:00."""
    unlock_at = datetime(year + 1, 1, 1, 0, 0, 0, tzinfo=TASHKENT_TZ)
    window_end = datetime(year + 1, 1, 15, 0, 0, 0, tzinfo=TASHKENT_TZ)
    return unlock_at, window_end


def is_year_review_open(year: int, now_utc: datetime) -> bool:
    """True strictly during the 14-day New Year celebration window (Tashkent time)."""
    unlock_at, window_end = get_year_review_window(year)
    now_tashkent = (now_utc if now_utc.tzinfo else now_utc.replace(tzinfo=timezone.utc)).astimezone(TASHKENT_TZ)
    return unlock_at <= now_tashkent < window_end


def _to_tashkent(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(TASHKENT_TZ)


def classify_media_bucket(
    media_type: str,
    title: str | None,
    genres: str | None,
    category_names: list[str],
    page_slugs: list[str],
) -> str:
    """Classify an item into the 5 mutually exclusive MediaPlus buckets."""
    combined_meta = " ".join(
        [str(genres or "")] + [str(c or "") for c in category_names] + [str(p or "") for p in page_slugs]
    ).lower()
    title_l = str(title or "").lower()

    if "anime" in combined_meta or "anime" in title_l:
        return "anime"
    if media_type == "series" and any(kw in combined_meta for kw in DORAMA_KEYWORDS):
        return "dorama"
    if any(kw in combined_meta for kw in MULTFILM_KEYWORDS):
        return "multfilm"
    return "serial" if media_type == "series" else "kino"


def _extract_genres(genres_str: str | None, category_names: list[str]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    raw_items: list[str] = []
    if genres_str:
        raw_items.extend(part.strip() for part in str(genres_str).split(",") if part.strip())
    raw_items.extend(str(c).strip() for c in category_names if c and str(c).strip())
    for item in raw_items:
        norm = item.lower()
        if len(item) < 3 or norm in EXCLUDED_GENRE_TOKENS or norm in seen:
            continue
        seen.add(norm)
        found.append(item[:1].upper() + item[1:])
    return found


def compute_personal_stats_from_records(
    *,
    user: Any,
    records: list[Any],
    reviews_count: int,
    achievement_codes: list[str],
    requests_done: int,
) -> dict[str, Any]:
    """Pure computation of personal year-review metrics from real ORM rows."""
    bucket_counts: Counter[str] = Counter()
    genre_counts: Counter[str] = Counter()
    month_counts = [0] * 12
    day_counts: Counter[tuple[int, int, int]] = Counter()
    hour_buckets: Counter[str] = Counter()

    movies_count = 0
    episodes_count = 0
    total_minutes = 0
    top_item: dict[str, Any] | None = None
    top_rating = -1.0

    for rec in records:
        watched_tk = _to_tashkent(getattr(rec, "last_watched_at", None))
        if watched_tk:
            month_counts[watched_tk.month - 1] += 1
            day_counts[(watched_tk.year, watched_tk.month, watched_tk.day)] += 1
            h = watched_tk.hour
            if 0 <= h < 5:
                hour_buckets["night"] += 1
            elif 5 <= h < 12:
                hour_buckets["morning"] += 1
            elif 12 <= h < 18:
                hour_buckets["day"] += 1
            else:
                hour_buckets["evening"] += 1

        movie = getattr(rec, "movie", None)
        episode = getattr(rec, "episode", None)

        if movie is not None:
            movies_count += 1
            if getattr(movie, "runtime", None):
                total_minutes += int(movie.runtime)
            cat_names = [c.name for c in (getattr(movie, "categories", None) or []) if getattr(c, "name", None)]
            page_slugs = [p.slug for p in (getattr(movie, "pages", None) or []) if getattr(p, "slug", None)]
            bucket_counts[classify_media_bucket("movie", movie.title, movie.genres, cat_names, page_slugs)] += 1
            for g in _extract_genres(movie.genres, cat_names):
                genre_counts[g] += 1
            rating = float(movie.imdb_rating or 0.0)
            if rating > top_rating and movie.title:
                top_rating = rating
                top_item = {
                    "title": movie.title,
                    "year": movie.release_year,
                    "imdb": f"{rating:.1f}",
                }
        elif episode is not None:
            episodes_count += 1
            if getattr(episode, "duration", None):
                total_minutes += int(episode.duration)
            season = getattr(episode, "season", None)
            series = getattr(season, "series", None) if season else None
            if series is not None:
                cat_names = [c.name for c in (getattr(series, "categories", None) or []) if getattr(c, "name", None)]
                page_slugs = [p.slug for p in (getattr(series, "pages", None) or []) if getattr(p, "slug", None)]
                bucket_counts[classify_media_bucket("series", series.title, None, cat_names, page_slugs)] += 1
                for g in _extract_genres(None, cat_names):
                    genre_counts[g] += 1
                rating = float(series.imdb_rating or 0.0)
                if rating > top_rating and series.title:
                    top_rating = rating
                    top_item = {
                        "title": series.title,
                        "year": series.release_year,
                        "imdb": f"{rating:.1f}",
                    }
            else:
                bucket_counts["serial"] += 1

    categories = [
        {
            "key": key,
            "label": BUCKET_LABELS[key],
            "icon": BUCKET_ICONS[key],
            "count": int(bucket_counts.get(key, 0)),
        }
        for key, _, _ in BUCKET_META
    ]
    categories.sort(key=lambda row: (-row["count"], BUCKET_ORDER[row["key"]]))

    top_genres_raw = genre_counts.most_common(5)
    genre_total = sum(cnt for _, cnt in top_genres_raw) or 1
    genres = [
        {"name": name, "pct": int(round((cnt / genre_total) * 100))}
        for name, cnt in top_genres_raw
    ]

    if len(genres) >= 2:
        persona = f"{genres[0]['name']} va {genres[1]['name']} ishqibozi"
    elif len(genres) == 1:
        persona = f"{genres[0]['name']} ishqibozi"
    else:
        persona = f"{categories[0]['label']} ishqibozi"

    peak_idx = max(range(12), key=lambda i: month_counts[i])
    peak_month_label = f"{MONTH_NAMES_UZ[peak_idx]} — {month_counts[peak_idx]} ta"

    window_labels = {
        "night": ("Tungi tomoshabin", "Eng ko‘p tomosha 00:00–05:00 oralig‘ida"),
        "morning": ("Tonggi tomoshabin", "Eng ko‘p tomosha 05:00–12:00 oralig‘ida"),
        "day": ("Kunduzgi tomoshabin", "Eng ko‘p tomosha 12:00–18:00 oralig‘ida"),
        "evening": ("Kechki tomoshabin", "Eng ko‘p tomosha 18:00–00:00 oralig‘ida"),
    }
    top_window = hour_buckets.most_common(1)[0][0] if hour_buckets else "evening"
    active_window, active_window_sub = window_labels[top_window]

    if day_counts:
        (_, m_num, d_num), marathon_cnt = day_counts.most_common(1)[0]
        marathon_day = f"{d_num}-{MONTH_GENITIVE_UZ[m_num - 1]}"
        marathon_sub = f"Bir kunda {marathon_cnt} ta qism va kino"
    else:
        marathon_day = "—"
        marathon_sub = "Hali marafon qayd etilmagan"

    joined_dt = _to_tashkent(getattr(user, "joined_at", None))
    joined_date = joined_dt.strftime("%d.%m.%Y") if joined_dt else "—"
    display_name = getattr(user, "first_name", None) or getattr(user, "username", None)

    ach_titles = [
        ACHIEVEMENTS.get(code, code).split(" (")[0]
        for code in achievement_codes[:6]
    ]

    return {
        "user_name": display_name,
        "total_items": movies_count + episodes_count,
        "movies_count": movies_count,
        "episodes_count": episodes_count,
        "min_hours": int(round(total_minutes / 60)) if total_minutes > 0 else 0,
        "categories": categories,
        "persona": persona,
        "genres": genres,
        "months": [{"m": MONTH_INITIALS[i], "v": month_counts[i]} for i in range(12)],
        "peak_month_label": peak_month_label,
        "active_window": active_window,
        "active_window_sub": active_window_sub,
        "marathon_day": marathon_day,
        "marathon_sub": marathon_sub,
        "top_movie": top_item,
        "reviews_count": int(reviews_count),
        "achievements_count": len(achievement_codes),
        "requests_done": int(requests_done),
        "joined_date": joined_date,
        "achievements": ach_titles,
    }


async def get_platform_year_review(session: AsyncSession, year: int) -> dict[str, Any]:
    """Fetch cached platform-wide year review metrics (3600s TTL)."""
    cache_key = f"cache:year_review:platform:v1:{year}"
    cached = await get_cache(cache_key)
    if cached is not None:
        return cached

    start_utc = datetime(year, 1, 1, 0, 0, 0, tzinfo=TASHKENT_TZ).astimezone(timezone.utc)
    end_utc = datetime(year + 1, 1, 1, 0, 0, 0, tzinfo=TASHKENT_TZ).astimezone(timezone.utc)
    start_naive = start_utc.replace(tzinfo=None)
    end_naive = end_utc.replace(tzinfo=None)

    m_stmt = (
        select(MovieModel)
        .where(
            MovieModel.publish_status == "published",
            MovieModel.created_at >= start_naive,
            MovieModel.created_at < end_naive,
        )
        .options(selectinload(MovieModel.categories), selectinload(MovieModel.pages))
    )
    s_stmt = (
        select(SeriesModel)
        .where(
            SeriesModel.publish_status == "published",
            SeriesModel.created_at >= start_naive,
            SeriesModel.created_at < end_naive,
        )
        .options(selectinload(SeriesModel.categories), selectinload(SeriesModel.pages))
    )
    movies = (await session.execute(m_stmt)).scalars().all()
    series_list = (await session.execute(s_stmt)).scalars().all()

    counts: Counter[str] = Counter()
    for m in movies:
        cats = [c.name for c in (m.categories or []) if c.name]
        pages = [p.slug for p in (m.pages or []) if p.slug]
        counts[classify_media_bucket("movie", m.title, m.genres, cats, pages)] += 1
    for s in series_list:
        cats = [c.name for c in (s.categories or []) if c.name]
        pages = [p.slug for p in (s.pages or []) if p.slug]
        counts[classify_media_bucket("series", s.title, None, cats, pages)] += 1

    added_total = sum(counts.values())
    parts = [f"{counts[k]} {lbl.lower()}" for k, lbl, _ in BUCKET_META if counts[k] > 0]
    added_breakdown = " · ".join(parts) if parts else "Katalog yangilanmoqda"

    top_m = (
        await session.execute(
            select(MovieModel)
            .where(MovieModel.publish_status == "published")
            .order_by(desc(MovieModel.view_count), desc(MovieModel.imdb_rating))
            .limit(3)
        )
    ).scalars().all()
    top_s = (
        await session.execute(
            select(SeriesModel)
            .where(SeriesModel.publish_status == "published")
            .order_by(desc(SeriesModel.view_count), desc(SeriesModel.imdb_rating))
            .limit(3)
        )
    ).scalars().all()

    candidates: list[dict[str, Any]] = []
    for m in top_m:
        rating = m.imdb_rating or m.tmdb_rating
        candidates.append({
            "views": int(m.view_count or 0),
            "title": m.title,
            "meta": f"Kino · {m.release_year or year}",
            "rating": f"{float(rating):.1f}" if rating else None,
        })
    for s in top_s:
        rating = s.imdb_rating or s.tmdb_rating
        candidates.append({
            "views": int(s.view_count or 0),
            "title": s.title,
            "meta": f"Serial · {s.release_year or year}",
            "rating": f"{float(rating):.1f}" if rating else None,
        })
    candidates.sort(key=lambda x: x["views"], reverse=True)
    top3 = [
        {"pos": idx + 1, "title": c["title"], "meta": c["meta"], "rating": c["rating"]}
        for idx, c in enumerate(candidates[:3])
    ]

    payload = {
        "added_total": int(added_total),
        "added_breakdown": added_breakdown,
        "top3": top3,
    }
    await set_cache(cache_key, payload, ttl_seconds=3600)
    return payload


async def get_personal_year_review(session: AsyncSession, user_id: int, year: int) -> dict[str, Any] | None:
    """Fetch cached personal year review metrics for an authenticated user (600s TTL)."""
    cache_key = f"cache:year_review:user:v1:{year}:{user_id}"
    cached = await get_cache(cache_key)
    if cached is not None:
        return cached

    user = (await session.execute(select(UserModel).where(UserModel.id == user_id))).scalar_one_or_none()
    if not user:
        return None

    start_utc = datetime(year, 1, 1, 0, 0, 0, tzinfo=TASHKENT_TZ).astimezone(timezone.utc)
    end_utc = datetime(year + 1, 1, 1, 0, 0, 0, tzinfo=TASHKENT_TZ).astimezone(timezone.utc)
    start_naive = start_utc.replace(tzinfo=None)

    wh_stmt = (
        select(WatchHistoryModel)
        .where(
            WatchHistoryModel.user_id == user_id,
            WatchHistoryModel.last_watched_at >= start_utc,
            WatchHistoryModel.last_watched_at < end_utc,
        )
        .options(
            selectinload(WatchHistoryModel.movie).selectinload(MovieModel.categories),
            selectinload(WatchHistoryModel.movie).selectinload(MovieModel.pages),
            selectinload(WatchHistoryModel.episode)
            .selectinload(EpisodeModel.season)
            .selectinload(SeasonModel.series)
            .selectinload(SeriesModel.categories),
            selectinload(WatchHistoryModel.episode)
            .selectinload(EpisodeModel.season)
            .selectinload(SeasonModel.series)
            .selectinload(SeriesModel.pages),
        )
    )
    records = (await session.execute(wh_stmt)).scalars().all()
    if not records:
        return None

    reviews_count = int(
        (
            await session.execute(
                select(func.count(ReviewModel.id)).where(
                    ReviewModel.user_id == user_id,
                    ReviewModel.created_at >= start_utc,
                    ReviewModel.created_at < end_utc,
                )
            )
        ).scalar()
        or 0
    )
    ach_codes = list(
        (
            await session.execute(
                select(UserAchievementModel.achievement_code).where(
                    UserAchievementModel.user_id == user_id,
                    UserAchievementModel.earned_at >= start_naive,
                )
            )
        ).scalars().all()
    )
    requests_done = int(
        (
            await session.execute(
                select(func.count(ContentRequestModel.id)).where(
                    ContentRequestModel.telegram_user_id == user.telegram_id,
                    ContentRequestModel.status == "completed",
                    ContentRequestModel.created_at >= start_utc,
                    ContentRequestModel.created_at < end_utc,
                )
            )
        ).scalar()
        or 0
    )

    stats = compute_personal_stats_from_records(
        user=user,
        records=records,
        reviews_count=reviews_count,
        achievement_codes=ach_codes,
        requests_done=requests_done,
    )
    await set_cache(cache_key, stats, ttl_seconds=600)
    return stats
