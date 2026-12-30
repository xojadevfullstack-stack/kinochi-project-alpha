"""Regression tests for Turkish/Indian auto-category mapping in content_lookup and TMDb country collections."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from httpx import ASGITransport, AsyncClient

from app.api.deps import get_current_admin, get_db_session
from app.api.v1.collections import TmdbCollectionPreviewRequest, _build_tmdb_collection_preview
from app.infrastructure.db.models.category import CategoryModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import SeriesModel
from app.infrastructure.db.session import Base
from app.main import app


async def _make_session_with_categories():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        cats = [
            CategoryModel(id=3, name="Drama", slug="Drama", is_active=True),
            CategoryModel(id=37, name="Hind kinolari", slug="hind-kinolari", is_active=True),
            CategoryModel(id=38, name="Turk kinolari", slug="turk-kinolari", is_active=True),
            CategoryModel(id=39, name="Turk seriallari", slug="turk-seriallari", is_active=True),
            CategoryModel(id=40, name="Doramalar", slug="doramalar", is_active=True),
        ]
        db.add_all(cats)
        await db.commit()
    return engine, sf


@pytest.mark.asyncio
async def test_content_lookup_suggests_turkish_and_indian_categories():
    engine, sf = await _make_session_with_categories()

    async def _override_db():
        async with sf() as s:
            yield s

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_current_admin] = lambda: {"username": "admin", "role": "admin"}
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # 1. Turkish movie -> 38 (Turk kinolari), not 39
            with patch(
                "app.api.v1.content_lookup.tmdb_client.get_details",
                new=AsyncMock(return_value={
                    "title": "Bir Zamanlar Anadolu'da",
                    "original_title": "Bir Zamanlar Anadolu'da",
                    "overview": "Dramatic story in Anatolia",
                    "genres_raw": [{"id": 18, "name": "Drama"}],
                    "release_year": 2011,
                    "original_language": "tr",
                    "production_country_codes": ["TR"],
                }),
            ), patch(
                "app.api.v1.content_lookup.translator_service.translate_to_uzbek",
                new=AsyncMock(side_effect=lambda x: (x, True)),
            ):
                r1 = await client.get("/api/v1/content-lookup/details/movie/74879")
                assert r1.status_code == 200, r1.text
                d_tr_m = r1.json()
            assert 38 in d_tr_m["suggested_category_ids"]
            assert 39 not in d_tr_m["suggested_category_ids"]

            # 2. Turkish series -> 39 (Turk seriallari), not 38
            with patch(
                "app.api.v1.content_lookup.tmdb_client.get_details",
                new=AsyncMock(return_value={
                    "title": "Istanbullu Gelin",
                    "original_title": "İstanbullu Gelin",
                    "overview": "Turkish family drama series",
                    "genres_raw": [{"id": 18, "name": "Drama"}],
                    "release_year": 2017,
                    "original_language": "tr",
                    "origin_country": ["TR"],
                }),
            ), patch(
                "app.api.v1.content_lookup.translator_service.translate_to_uzbek",
                new=AsyncMock(side_effect=lambda x: (x, True)),
            ):
                r2 = await client.get("/api/v1/content-lookup/details/tv/70798")
                assert r2.status_code == 200, r2.text
                d_tr_s = r2.json()
            assert 39 in d_tr_s["suggested_category_ids"]
            assert 38 not in d_tr_s["suggested_category_ids"]

            # 3. Indian movie (Hindi / IN country) -> 37 (Hind kinolari)
            with patch(
                "app.api.v1.content_lookup.tmdb_client.get_details",
                new=AsyncMock(return_value={
                    "title": "Pathaan",
                    "original_title": "पठान",
                    "overview": "Indian spy action thriller",
                    "genres_raw": [{"id": 18, "name": "Drama"}],
                    "release_year": 2023,
                    "original_language": "hi",
                    "production_country_codes": ["IN"],
                }),
            ), patch(
                "app.api.v1.content_lookup.translator_service.translate_to_uzbek",
                new=AsyncMock(side_effect=lambda x: (x, True)),
            ):
                r3 = await client.get("/api/v1/content-lookup/details/movie/864692")
                assert r3.status_code == 200, r3.text
                d_in_m = r3.json()
            assert 37 in d_in_m["suggested_category_ids"]

            # 4. Indian regional (Telugu) movie via original_language -> 37
            with patch(
                "app.api.v1.content_lookup.tmdb_client.get_details",
                new=AsyncMock(return_value={
                    "title": "RRR",
                    "original_title": "RRR",
                    "overview": "Indian period epic",
                    "genres_raw": [{"id": 18, "name": "Drama"}],
                    "release_year": 2022,
                    "original_language": "te",
                }),
            ), patch(
                "app.api.v1.content_lookup.translator_service.translate_to_uzbek",
                new=AsyncMock(side_effect=lambda x: (x, True)),
            ):
                r4 = await client.get("/api/v1/content-lookup/details/movie/579974")
                assert r4.status_code == 200, r4.text
                d_in_te = r4.json()
            assert 37 in d_in_te["suggested_category_ids"]
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        app.dependency_overrides.pop(get_current_admin, None)
        await engine.dispose()


@pytest.mark.asyncio
async def test_country_collection_preview_merges_local_turk_and_hind_categories():
    engine, sf = await _make_session_with_categories()
    try:
        async with sf() as db:
            cat_in = await db.get(CategoryModel, 37)
            cat_tr_m = await db.get(CategoryModel, 38)
            cat_tr_s = await db.get(CategoryModel, 39)

            m_in = MovieModel(id=923, title="Askar", code="ASK1", tmdb_id=161444, release_year=2012, publish_status="published", imdb_rating=7.5)
            m_in.categories = [cat_in]
            m_tr = MovieModel(id=821, title="Qashqirlar makoni: Iroq", code="QMI1", tmdb_id=11818, release_year=2006, publish_status="published", imdb_rating=6.5)
            m_tr.categories = [cat_tr_m]
            s_tr = SeriesModel(id=1005, title="Qashqirlar makoni", tmdb_id=34587, release_year=2003, publish_status="published", imdb_rating=8.5)
            s_tr.categories = [cat_tr_s]
            db.add_all([m_in, m_tr, s_tr])
            await db.commit()

            # Simulate TMDb discover returning empty (item not in global top-80)
            with patch("app.api.v1.collections.tmdb_client.discover_by_filters", new=AsyncMock(return_value=[])):
                prev_tr_m = await _build_tmdb_collection_preview(
                    TmdbCollectionPreviewRequest(mode="country", country="TR", content_type="movie"),
                    db,
                )
                prev_tr_s = await _build_tmdb_collection_preview(
                    TmdbCollectionPreviewRequest(mode="country", country="TR", content_type="series"),
                    db,
                )
                prev_in_m = await _build_tmdb_collection_preview(
                    TmdbCollectionPreviewRequest(mode="country", country="IN", content_type="movie"),
                    db,
                )

            assert prev_tr_m["suggested_name"] == "Turk kinolari"
            assert [x["movie_id"] for x in prev_tr_m["matched_items"]] == [821]

            assert prev_tr_s["suggested_name"] == "Turk seriallari"
            assert [x["series_id"] for x in prev_tr_s["matched_items"]] == [1005]

            assert prev_in_m["suggested_name"] == "Hind kinolari"
            assert [x["movie_id"] for x in prev_in_m["matched_items"]] == [923]
    finally:
        await engine.dispose()
