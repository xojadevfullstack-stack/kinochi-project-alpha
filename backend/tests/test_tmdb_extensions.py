"""RED/GREEN tests for all 7 TMDb API extensions."""
from unittest.mock import AsyncMock, patch

import pytest

from app.infrastructure.external.tmdb_client import TMDbClient


@pytest.mark.asyncio
async def test_tmdb_images_meta_prefers_clean_logo_and_backdrop():
    client = TMDbClient(api_key="test_key")
    fake_resp = {
        "logos": [
            {"iso_639_1": "ja", "file_path": "/jp.png", "vote_average": 9.0, "width": 800},
            {"iso_639_1": "en", "file_path": "/en_best.png", "vote_average": 7.5, "width": 1200},
            {"iso_639_1": "en", "file_path": "/en_low.png", "vote_average": 2.0, "width": 600},
        ],
        "backdrops": [
            {"iso_639_1": None, "file_path": "/bg_clean.jpg", "vote_average": 8.0, "width": 1920},
            {"iso_639_1": "en", "file_path": "/bg_text.jpg", "vote_average": 9.5, "width": 1920},
        ],
    }
    with patch.object(client, "_request_with_retry", new=AsyncMock(return_value=fake_resp)), \
         patch("app.infrastructure.external.tmdb_client.get_cache", new=AsyncMock(return_value=None)), \
         patch("app.infrastructure.external.tmdb_client.set_cache", new=AsyncMock()):
        meta = await client.get_images_meta(693134, "movie")
        assert meta["logo_url"].endswith("/en_best.png")
        assert meta["backdrop_url"].endswith("/bg_clean.jpg")


@pytest.mark.asyncio
async def test_tmdb_certification_and_digital_release():
    client = TMDbClient(api_key="test_key")
    fake_movie = {
        "results": [
            {
                "iso_3166_1": "US",
                "release_dates": [
                    {"certification": "PG-13", "release_date": "2024-03-01T00:00:00.000Z", "type": 3},
                    {"certification": "PG-13", "release_date": "2024-04-16T00:00:00.000Z", "type": 4},
                ],
            },
            {
                "iso_3166_1": "RU",
                "release_dates": [
                    {"certification": "16+", "release_date": "2024-03-07T00:00:00.000Z", "type": 3},
                ],
            },
        ]
    }
    with patch.object(client, "_request_with_retry", new=AsyncMock(return_value=fake_movie)), \
         patch("app.infrastructure.external.tmdb_client.get_cache", new=AsyncMock(return_value=None)), \
         patch("app.infrastructure.external.tmdb_client.set_cache", new=AsyncMock()):
        res = await client.get_certification_and_releases(693134, "movie")
        assert res["age_rating"] in ("12+", "16+")
        assert res["theatrical_release_date"] == "2024-03-01"
        assert res["digital_release_date"] == "2024-04-16"


@pytest.mark.asyncio
async def test_tmdb_alt_titles_external_ids_changes_and_episode_groups():
    client = TMDbClient(api_key="test_key")

    async def _fake_req(endpoint: str, params: dict):
        if endpoint.endswith("/alternative_titles"):
            return {"titles": [{"title": "Forsaj 7"}, {"title": "Furious 7"}, {"title": "Forsaj 7"}]}
        if endpoint.endswith("/external_ids"):
            return {"imdb_id": "tt2820852", "tvdb_id": None, "wikidata_id": "Q14623678"}
        if endpoint == "movie/changes":
            return {"results": [{"id": 168259, "adult": False}, {"id": 999, "adult": True}]}
        if endpoint.endswith("/episode_groups"):
            return {"results": [{"id": "g1", "name": "Sagas", "episode_count": 61, "group_count": 3, "type": 6}]}
        return None

    with patch.object(client, "_request_with_retry", new=AsyncMock(side_effect=_fake_req)), \
         patch("app.infrastructure.external.tmdb_client.get_cache", new=AsyncMock(return_value=None)), \
         patch("app.infrastructure.external.tmdb_client.set_cache", new=AsyncMock()):
        alts = await client.get_alternative_titles(168259, "movie")
        assert alts == ["Forsaj 7", "Furious 7"]

        ext = await client.get_external_ids(168259, "movie")
        assert ext["imdb_id"] == "tt2820852"
        assert ext["wikidata_id"] == "Q14623678"

        changed = await client.get_changed_tmdb_ids("movie")
        assert changed == [168259]

        groups = await client.get_episode_groups(37854)
        assert groups == [{"id": "g1", "name": "Sagas", "episode_count": 61, "group_count": 3, "type": 6}]


@pytest.mark.asyncio
async def test_tmdb_extension_endpoints_recommendations_enrich_and_changes():
    from httpx import ASGITransport, AsyncClient
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from app.api.deps import get_current_admin, get_db_session
    from app.infrastructure.db.models.movie import MovieModel
    from app.infrastructure.db.models.series import SeriesModel
    from app.infrastructure.db.session import Base
    from app.main import app

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            m1 = MovieModel(title="Dyuna", code="DN1", short_code="4001", tmdb_id=438631, release_year=2021, search_aliases="Dune", publish_status="published")
            m2 = MovieModel(title="Dyuna 2", code="DN2", short_code="4002", tmdb_id=693134, release_year=2024, publish_status="published")
            m_draft = MovieModel(title="Draft Film", code="DRF", short_code="4003", tmdb_id=777, release_year=2025, publish_status="pending")
            s1 = SeriesModel(title="One Piece", tmdb_id=37854, release_year=1999, publish_status="published")
            session.add_all([m1, m2, m_draft, s1])
            await session.commit()

            async def _override_db():
                yield session

            app.dependency_overrides[get_db_session] = _override_db
            app.dependency_overrides[get_current_admin] = lambda: {"id": 1, "role": "admin"}

            with patch("app.api.v1.content_lookup.tmdb_client.get_similar_items", new=AsyncMock(return_value=[{"tmdb_id": 693134, "content_type": "movie"}, {"tmdb_id": 777, "content_type": "movie"}, {"tmdb_id": 999999, "content_type": "movie"}])), \
                 patch("app.api.v1.content_lookup.tmdb_client.get_images_meta", new=AsyncMock(return_value={"logo_url": "https://img/logo.png", "backdrop_url": "https://img/bg.jpg"})), \
                 patch("app.api.v1.content_lookup.tmdb_client.get_certification_and_releases", new=AsyncMock(return_value={"age_rating": "12+", "theatrical_release_date": "2021-10-22", "digital_release_date": "2021-12-03"})), \
                 patch("app.api.v1.content_lookup.tmdb_client.get_alternative_titles", new=AsyncMock(return_value=["Dune", "Duna 1", "Дюна"])), \
                 patch("app.api.v1.content_lookup.tmdb_client.get_external_ids", new=AsyncMock(return_value={"imdb_id": "tt1160419", "tvdb_id": None, "wikidata_id": "Q1"})), \
                 patch("app.api.v1.content_lookup.tmdb_client.get_changed_tmdb_ids", new=AsyncMock(return_value=[438631, 888888])), \
                 patch("app.api.v1.content_lookup.tmdb_client.get_episode_groups", new=AsyncMock(return_value=[{"id": "g1", "name": "Sagas", "episode_count": 61, "group_count": 3, "type": 6}])), \
                 patch("app.core.cache.delete_cache_pattern", new=AsyncMock()):
                transport = ASGITransport(app=app)
                async with AsyncClient(transport=transport, base_url="http://test") as client:
                    # 1. Recommendations return ONLY published local movie m2 (never pending m_draft or missing 999999)
                    rr = await client.get(f"/api/v1/content-lookup/recommendations/movie/{m1.id}")
                    assert rr.status_code == 200
                    assert [x["code"] for x in rr.json()] == ["DN2"]

                    # 2. Enrich item updates logo_url, backdrop_url, age_rating, digital_release_date, imdb_id, search_aliases
                    er = await client.post(f"/api/v1/content-lookup/enrich-item/movie/{m1.id}")
                    assert er.status_code == 200
                    eb = er.json()
                    assert eb["logo_url"] == "https://img/logo.png"
                    assert eb["age_rating"] == "12+"
                    assert eb["imdb_id"] == "tt1160419"
                    assert "Duna 1" in eb["search_aliases"]

                    # 3. Daily changes intersects against local DB
                    cr = await client.get("/api/v1/content-lookup/changes?content_type=movie")
                    assert cr.status_code == 200
                    assert [x["id"] for x in cr.json()] == [m1.id]

                    # 4. Episode groups for anime/series
                    gr = await client.get(f"/api/v1/content-lookup/episode-groups/{s1.id}")
                    assert gr.status_code == 200
                    assert gr.json()[0]["name"] == "Sagas"
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


def test_movie_response_exposes_tmdb_extension_fields():
    from app.api.v1.movies import MovieResponse

    for field in ("logo_url", "backdrop_url", "age_rating", "digital_release_date", "imdb_id"):
        assert field in MovieResponse.model_fields, f"MovieResponse missing {field}"

