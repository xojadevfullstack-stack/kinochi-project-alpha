"""TDD tests for Year-End Review ('2026-yil sarhisobi') service and API gate."""
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.year_review import (
    TASHKENT_TZ,
    classify_media_bucket,
    compute_personal_stats_from_records,
    get_year_review_window,
    is_year_review_open,
)


def test_year_review_window_uses_tashkent_timezone():
    unlock_at, window_end = get_year_review_window(2026)
    assert unlock_at == datetime(2027, 1, 1, 0, 0, 0, tzinfo=TASHKENT_TZ)
    assert window_end == datetime(2027, 1, 15, 0, 0, 0, tzinfo=TASHKENT_TZ)

    # 2026-12-31 18:59:59 UTC == 2026-12-31 23:59:59 Tashkent -> LOCKED
    before_utc = datetime(2026, 12, 31, 18, 59, 59, tzinfo=timezone.utc)
    assert is_year_review_open(2026, before_utc) is False

    # 2026-12-31 19:00:00 UTC == 2027-01-01 00:00:00 Tashkent -> OPEN
    exact_utc = datetime(2026, 12, 31, 19, 0, 0, tzinfo=timezone.utc)
    assert is_year_review_open(2026, exact_utc) is True

    # 2027-01-14 19:00:00 UTC == 2027-01-15 00:00:00 Tashkent -> WINDOW CLOSED (auto_open=False)
    after_utc = datetime(2027, 1, 14, 19, 0, 0, tzinfo=timezone.utc)
    assert is_year_review_open(2026, after_utc) is False


def test_classify_media_bucket_matches_platform_five_buckets():
    assert classify_media_bucket("movie", "Naruto Film", "Jangari", ["Anime"], ["anime"]) == "anime"
    assert classify_media_bucket("series", "Po'lat alximik", None, ["Anime"], []) == "anime"
    assert classify_media_bucket("series", "Aloqa", None, ["Koreys dorama"], []) == "dorama"
    assert classify_media_bucket("movie", "Kung Fu Panda 4", "Multfilm, Komediya", [], []) == "multfilm"
    assert classify_media_bucket("series", "Boshqotirma", None, ["Animatsiya"], []) == "multfilm"
    assert classify_media_bucket("movie", "Interstellar", "Fantastika, Drama", [], []) == "kino"
    assert classify_media_bucket("series", "Yuk 54", None, ["Triller"], []) == "serial"


def test_compute_personal_stats_builds_real_buckets_habits_and_hours():
    movie_inter = SimpleNamespace(
        id=1, title="Interstellar", release_year=2014, imdb_rating=8.7, tmdb_rating=8.4,
        runtime=169, genres="Fantastika, Drama", categories=[], pages=[],
    )
    movie_panda = SimpleNamespace(
        id=2, title="Kung Fu Panda 4", release_year=2024, imdb_rating=6.5, tmdb_rating=7.1,
        runtime=None, genres="Multfilm, Komediya", categories=[], pages=[],
    )
    anime_series = SimpleNamespace(
        id=10, title="Naruto", release_year=2002, imdb_rating=8.4, tmdb_rating=8.4,
        categories=[SimpleNamespace(name="Anime", slug="anime"), SimpleNamespace(name="Jangari", slug="jangari")],
        pages=[SimpleNamespace(slug="anime")],
    )
    dorama_series = SimpleNamespace(
        id=11, title="Aloqa", release_year=2024, imdb_rating=8.1, tmdb_rating=8.0,
        categories=[SimpleNamespace(name="Dorama", slug="dorama"), SimpleNamespace(name="Drama", slug="drama")],
        pages=[],
    )
    s_anime = SimpleNamespace(series=anime_series, season_number=1)
    s_dorama = SimpleNamespace(series=dorama_series, season_number=1)

    records = [
        SimpleNamespace(
            movie=movie_inter, episode=None,
            last_watched_at=datetime(2026, 9, 13, 21, 0, tzinfo=timezone.utc),  # 2026-09-14 02:00 Tashkent
        ),
        SimpleNamespace(
            movie=movie_panda, episode=None,
            last_watched_at=datetime(2026, 9, 13, 21, 30, tzinfo=timezone.utc),  # 2026-09-14 02:30 Tashkent
        ),
        SimpleNamespace(
            movie=None, episode=SimpleNamespace(duration=24, season=s_anime),
            last_watched_at=datetime(2026, 9, 13, 22, 0, tzinfo=timezone.utc),  # 2026-09-14 03:00 Tashkent
        ),
        SimpleNamespace(
            movie=None, episode=SimpleNamespace(duration=24, season=s_anime),
            last_watched_at=datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc),  # 2026-12-10 20:00 Tashkent
        ),
        SimpleNamespace(
            movie=None, episode=SimpleNamespace(duration=60, season=s_dorama),
            last_watched_at=datetime(2026, 12, 11, 16, 0, tzinfo=timezone.utc),
        ),
    ]

    user = SimpleNamespace(first_name="Xoja", username="xojadevops", joined_at=datetime(2025, 11, 4, tzinfo=timezone.utc))
    stats = compute_personal_stats_from_records(
        user=user,
        records=records,
        reviews_count=5,
        achievement_codes=["night_owl", "marathoner"],
        requests_done=2,
    )

    assert stats["user_name"] == "Xoja"
    assert stats["total_items"] == 5
    assert stats["movies_count"] == 2
    assert stats["episodes_count"] == 3
    # (169 + 24 + 24 + 60) = 277 min -> round(4.62) = 5 hours (movie_panda runtime=None skipped!)
    assert stats["min_hours"] == 5
    by_key = {c["key"]: c["count"] for c in stats["categories"]}
    assert by_key == {"anime": 2, "kino": 1, "multfilm": 1, "dorama": 1, "serial": 0}
    assert stats["categories"][0]["key"] == "anime"
    assert stats["active_window"] == "Tungi tomoshabin"
    assert stats["marathon_day"] == "14-sentabr"
    assert stats["top_movie"]["title"] == "Interstellar"
    assert stats["top_movie"]["imdb"] == "8.7"
    assert stats["reviews_count"] == 5
    assert stats["achievements_count"] == 2
    assert stats["requests_done"] == 2
    assert stats["joined_date"] == "04.11.2025"


@pytest.mark.asyncio
async def test_year_review_endpoint_locked_before_new_year():
    from app.api.v1.statistics import get_year_review

    session = AsyncMock()
    locked_now = datetime(2026, 12, 30, 16, 0, tzinfo=timezone.utc)
    with patch("app.api.v1.statistics._utcnow", return_value=locked_now):
        resp = await get_year_review(year=2026, preview=False, session=session, current_user=None)

    assert resp["unlocked"] is False
    assert resp["auto_open"] is False
    assert resp["mode"] == "locked"
    assert resp["unlock_at"] == "2027-01-01T00:00:00+05:00"
    assert resp["window_end"] == "2027-01-15T00:00:00+05:00"


@pytest.mark.asyncio
async def test_year_review_endpoint_non_admin_cannot_bypass_lock_with_preview():
    from app.api.v1.statistics import get_year_review

    session = AsyncMock()
    user_res = MagicMock()
    user_res.scalar_one_or_none.return_value = False
    session.execute = AsyncMock(return_value=user_res)

    locked_now = datetime(2026, 12, 30, 16, 0, tzinfo=timezone.utc)
    with patch("app.api.v1.statistics._utcnow", return_value=locked_now):
        resp = await get_year_review(
            year=2026, preview=True, session=session, current_user={"user_id": 7}
        )

    assert resp["unlocked"] is False
    assert resp["mode"] == "locked"


@pytest.mark.asyncio
async def test_year_review_endpoint_returns_guest_mode_after_unlock():
    from app.api.v1.statistics import get_year_review

    session = AsyncMock()
    open_now = datetime(2027, 1, 1, 0, 10, tzinfo=timezone.utc)
    platform_stub = {"added_total": 477, "added_breakdown": "180 kino", "top3": []}

    with patch("app.api.v1.statistics._utcnow", return_value=open_now), \
         patch("app.api.v1.statistics.get_platform_year_review", AsyncMock(return_value=platform_stub)):
        resp = await get_year_review(year=2026, preview=False, session=session, current_user=None)

    assert resp["unlocked"] is True
    assert resp["auto_open"] is True
    assert resp["mode"] == "guest"
    assert resp["platform"]["added_total"] == 477
    assert resp["personal"] is None
