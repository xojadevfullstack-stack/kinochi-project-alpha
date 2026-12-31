"""Tests for TMDb Popular preset matching and Anticipated Premieres endpoint."""

from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin, get_db_session
from app.core.cache import clear_memory_cache
from app.infrastructure.db.models.movie import MovieModel
from app.main import app


@pytest.mark.asyncio
async def test_popular_preset_and_anticipated_endpoints(db_session: AsyncSession):
    m_classic = MovieModel(
        title="Old Classic 2001",
        code="POP004",
        tmdb_id=404,
        release_year=2001,
        imdb_rating=8.5,
        view_count=500,
        search_count=200,
        publish_status="published",
    )
    m_low = MovieModel(
        title="Regular Recent Film",
        code="POP001",
        tmdb_id=101,
        release_year=2025,
        imdb_rating=6.0,
        view_count=5,
        search_count=1,
        publish_status="published",
    )
    m_trend = MovieModel(
        title="Trending Hit Film",
        code="POP002",
        tmdb_id=202,
        release_year=2026,
        imdb_rating=7.8,
        view_count=10,
        search_count=2,
        publish_status="published",
    )
    m_draft = MovieModel(
        title="Unreleased Draft",
        code="POP003",
        tmdb_id=303,
        release_year=2026,
        publish_status="draft",
    )
    db_session.add_all([m_classic, m_low, m_trend, m_draft])
    await db_session.commit()

    fake_trending = {
        "results": [
            {"id": 404, "media_type": "movie", "popularity": 5000.0, "title": "Old Classic 2001"},
            {"id": 202, "media_type": "movie", "popularity": 950.5, "title": "Trending Hit Film"},
            {"id": 303, "media_type": "movie", "popularity": 999.0, "title": "Unreleased Draft"},
            {"id": 777, "media_type": "movie", "popularity": 800.0, "title": "Not In Library"},
        ]
    }
    fake_anticipated = [
        {
            "id": 1003596,
            "title": "Мстители: Судный день",
            "original_title": "Avengers: Doomsday",
            "release_date": "2026-12-18",
            "poster_path": "/avengers.jpg",
            "overview": "Epic crossover event",
            "popularity": 1200.4,
            "vote_average": 0.0,
        },
        {
            "id": 202,
            "title": "Trending Hit Film",
            "original_title": "Trending Hit Film",
            "release_date": "2027-01-10",
            "poster_path": "/hit.jpg",
            "overview": "Already in DB",
            "popularity": 900.0,
            "vote_average": 7.8,
        },
    ]

    async def _override_db():
        yield db_session

    async def _override_admin():
        return {"id": 1, "sub": "admin", "role": "admin"}

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_current_admin] = _override_admin
    clear_memory_cache()
    try:
        with (
            patch("app.infrastructure.external.tmdb_client.TMDbClient.get_feed", new=AsyncMock(return_value=fake_trending)),
            patch("app.infrastructure.external.tmdb_client.TMDbClient.list_popular", new=AsyncMock(return_value={"results": []})),
            patch("app.infrastructure.external.tmdb_client.TMDbClient.get_anticipated_movies", new=AsyncMock(return_value=fake_anticipated)),
            patch("app.infrastructure.external.tmdb_client.TMDbClient.get_anticipated_tv", new=AsyncMock(return_value=[])),
        ):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                # 1. Popular preset matches TMDb tmdb_id=202 first, skips draft 303, fills rest locally
                p_resp = await client.get("/api/v1/featured/presets/popular?category=all")
                assert p_resp.status_code == 200, p_resp.text
                p_data = p_resp.json()
                assert p_data["tmdb_matched_count"] == 1
                assert p_data["items"][0]["id"] == m_trend.id
                assert p_data["items"][1]["id"] == m_low.id
                assert p_data["items"][2]["id"] == m_classic.id
                assert not any(x["id"] == m_draft.id for x in p_data["items"])

                # 2. Anticipated endpoint returns upcoming blockbusters + marks DB matches
                a_resp = await client.get("/api/v1/featured/anticipated?limit=12")
                assert a_resp.status_code == 200, a_resp.text
                a_items = a_resp.json()["items"]
                assert len(a_items) == 2
                assert a_items[0]["original_title"] == "Avengers: Doomsday"
                assert a_items[0]["in_library"] is False
                assert a_items[0]["release_date"] == "2026-12-18"
                assert a_items[1]["tmdb_id"] == 202
                assert a_items[1]["in_library"] is True
                assert a_items[1]["library_code"] == "POP002"

                # 3. media-search supports newest-year-first pagination (skip, total, has_more)
                ms1 = await client.get("/api/v1/featured/media-search?skip=0&limit=2")
                assert ms1.status_code == 200, ms1.text
                d1 = ms1.json()
                assert d1["total"] >= 3
                assert d1["has_more"] is True
                assert len(d1["items"]) == 2
                assert d1["items"][0]["release_year"] >= d1["items"][1]["release_year"]
                ms2 = await client.get("/api/v1/featured/media-search?skip=2&limit=2")
                assert ms2.status_code == 200
                assert len(ms2.json()["items"]) >= 1
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_anticipated_premieres_translates_titles_to_uzbek_and_uses_db_title(db_session: AsyncSession):
    m_lib = MovieModel(
        title="Qasoskorlar: Qiyomat kuni",
        original_title="Avengers: Doomsday",
        code="ANT001",
        tmdb_id=1003596,
        release_year=2026,
        publish_status="published",
    )
    db_session.add(m_lib)
    await db_session.commit()

    fake_movies = [
        {
            "id": 1003596,
            "title": "Мстители: Судный день",
            "original_title": "Avengers: Doomsday",
            "release_date": "2026-12-18",
            "poster_path": "/doomsday.jpg",
            "popularity": 1200.0,
        },
        {
            "id": 1003597,
            "title": "Мстители: Секретные войны",
            "original_title": "Avengers: Secret Wars",
            "release_date": "2027-12-15",
            "poster_path": "/secret.jpg",
            "popularity": 1100.0,
        },
    ]
    fake_tv = [
        {
            "id": 999111,
            "title": "현혹",
            "original_title": "현혹",
            "release_date": "2027-01-04",
            "poster_path": "/ko.jpg",
            "popularity": 950.0,
        }
    ]

    captured_batch: list[dict] = []

    async def _fake_batch(items):
        captured_batch.extend(items)
        return {
            "movie:1003597": "Qasoskorlar: Maxfiy urushlar",
            "series:999111": "Vasvasa",
        }

    async def _override_db():
        yield db_session

    app.dependency_overrides[get_db_session] = _override_db
    clear_memory_cache()
    try:
        with (
            patch("app.infrastructure.external.tmdb_client.TMDbClient.get_anticipated_movies", new=AsyncMock(return_value=fake_movies)),
            patch("app.infrastructure.external.tmdb_client.TMDbClient.get_anticipated_tv", new=AsyncMock(return_value=fake_tv)),
            patch(
                "app.infrastructure.external.translator.translator_service.translate_titles_batch_to_uzbek",
                new=_fake_batch,
            ),
        ):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                resp = await client.get("/api/v1/featured/anticipated?limit=12")
                assert resp.status_code == 200, resp.text
                items = resp.json()["items"]
    finally:
        app.dependency_overrides.clear()

    by_id = {it["tmdb_id"]: it for it in items}
    assert by_id[1003596]["title"] == "Qasoskorlar: Qiyomat kuni"
    assert by_id[1003597]["title"] == "Qasoskorlar: Maxfiy urushlar"
    assert by_id[1003597]["original_title"] == "Avengers: Secret Wars"
    assert by_id[999111]["title"] == "Vasvasa"
    assert {x["key"] for x in captured_batch} == {"movie:1003597", "series:999111"}
