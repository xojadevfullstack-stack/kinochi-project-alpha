"""RED/GREEN tests for TMDb-powered hybrid collection preview and auto-fill."""
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.deps import get_current_admin, get_db_session
from app.infrastructure.db.models.collection import CollectionItemModel, CollectionModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import SeriesModel
from app.infrastructure.db.session import Base
from app.main import app


@pytest.mark.asyncio
async def test_tmdb_collection_search_and_franchise_preview_and_autofill():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            col = CollectionModel(
                name="Forsaj",
                slug="forsaj-tmdb",
                is_franchise=True,
                category_type="franchise",
                is_active=True,
            )
            m1 = MovieModel(
                title="Forsaj 1",
                code="FF0001",
                short_code="7001",
                tmdb_id=9799,
                release_year=2001,
                publish_status="published",
            )
            m2 = MovieModel(
                title="Forsaj 2",
                code="FF0002",
                short_code="7002",
                tmdb_id=584,
                release_year=2003,
                publish_status="published",
            )
            session.add_all([col, m1, m2])
            await session.flush()
            # Pre-add m1 as locked item to ensure auto-fill never modifies or duplicates it
            session.add(
                CollectionItemModel(
                    collection_id=col.id,
                    movie_id=m1.id,
                    chronological_order=1,
                    release_order=1,
                    timeline_event_desc="Locked intro",
                    is_locked=True,
                )
            )
            await session.commit()

            fake_col_data = {
                "id": 9485,
                "name": "Fast & Furious Collection",
                "overview": "Street racing franchise",
                "poster_url": "https://image.tmdb.org/t/p/w500/ff.jpg",
                "banner_url": "https://image.tmdb.org/t/p/w500/ff_bg.jpg",
                "parts": [
                    {"tmdb_id": 9799, "title": "The Fast and the Furious", "release_year": 2001, "release_date": "2001-06-22"},
                    {"tmdb_id": 584, "title": "2 Fast 2 Furious", "release_year": 2003, "release_date": "2003-06-05"},
                    {"tmdb_id": 9615, "title": "Tokyo Drift", "release_year": 2006, "release_date": "2006-06-03"},
                ],
            }

            async def _override_db():
                yield session

            app.dependency_overrides[get_db_session] = _override_db
            app.dependency_overrides[get_current_admin] = lambda: {"id": 1, "role": "admin"}

            with patch(
                "app.api.v1.collections.tmdb_client.search_collection",
                new=AsyncMock(return_value=[{"id": 9485, "name": "Fast & Furious Collection", "poster_url": None}]),
            ), patch(
                "app.api.v1.collections.tmdb_client.get_collection_details",
                new=AsyncMock(return_value=fake_col_data),
            ), patch(
                "app.api.v1.collections.delete_cache_pattern",
                new=AsyncMock(),
            ):
                transport = ASGITransport(app=app)
                async with AsyncClient(transport=transport, base_url="http://test") as client:
                    sr = await client.get("/api/v1/collections/tmdb/search?mode=franchise&q=fast")
                    assert sr.status_code == 200
                    assert sr.json()[0]["id"] == 9485

                    pr = await client.post(
                        "/api/v1/collections/tmdb/preview",
                        json={"mode": "franchise", "tmdb_id": 9485, "collection_id": col.id},
                    )
                    assert pr.status_code == 200
                    pbody = pr.json()
                    assert pbody["stats"]["total_tmdb"] == 3
                    assert pbody["stats"]["matched_count"] == 2
                    assert pbody["stats"]["missing_count"] == 1
                    assert pbody["matched_items"][0]["already_in_collection"] is True
                    assert pbody["matched_items"][1]["already_in_collection"] is False
                    assert pbody["missing_items"][0]["tmdb_id"] == 9615

                    fr = await client.post(
                        f"/api/v1/collections/{col.id}/auto-fill-tmdb",
                        json={"mode": "franchise", "tmdb_id": 9485},
                    )
                    assert fr.status_code == 200
                    fbody = fr.json()
                    assert fbody["added"] == 1
                    assert fbody["skipped"] == 1
                    assert fbody["missing_count"] == 1

            rows = (
                await session.execute(
                    select(CollectionItemModel)
                    .where(CollectionItemModel.collection_id == col.id)
                    .order_by(CollectionItemModel.chronological_order.asc())
                )
            ).scalars().all()
            assert len(rows) == 2
            assert rows[0].movie_id == m1.id
            assert rows[0].is_locked is True
            assert rows[0].timeline_event_desc == "Locked intro"
            assert rows[1].movie_id == m2.id
            assert rows[1].is_locked is False
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_tmdb_person_director_and_actor_preview_includes_series():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            col = CollectionModel(
                name="Christopher Nolan",
                slug="nolan",
                is_franchise=False,
                category_type="theme",
                is_active=True,
            )
            m_inc = MovieModel(
                title="Muqaddima",
                code="INC001",
                short_code="7101",
                tmdb_id=27205,
                release_year=2010,
                publish_status="published",
            )
            s_tv = SeriesModel(
                title="Westworld",
                tmdb_id=63247,
                release_year=2016,
                publish_status="published",
            )
            session.add_all([col, m_inc, s_tv])
            await session.commit()

            fake_person = {
                "id": 525,
                "name": "Christopher Nolan",
                "biography": "Director",
                "photo_url": "https://image.tmdb.org/t/p/w500/nolan.jpg",
            }
            fake_credits = [
                {
                    "tmdb_id": 27205,
                    "content_type": "movie",
                    "title": "Inception",
                    "release_year": 2010,
                    "release_date": "2010-07-16",
                    "role": "Director",
                    "role_type": "director",
                },
                {
                    "tmdb_id": 63247,
                    "content_type": "series",
                    "title": "Westworld",
                    "release_year": 2016,
                    "release_date": "2016-10-02",
                    "role": "Actor",
                    "role_type": "cast",
                },
                {
                    "tmdb_id": 157336,
                    "content_type": "movie",
                    "title": "Interstellar",
                    "release_year": 2014,
                    "release_date": "2014-11-05",
                    "role": "Director",
                    "role_type": "director",
                },
            ]

            async def _override_db():
                yield session

            app.dependency_overrides[get_db_session] = _override_db
            app.dependency_overrides[get_current_admin] = lambda: {"id": 1, "role": "admin"}

            with patch(
                "app.api.v1.collections.tmdb_client.get_person_details",
                new=AsyncMock(return_value=fake_person),
            ), patch(
                "app.api.v1.collections.tmdb_client.get_person_combined_credits",
                new=AsyncMock(return_value=fake_credits),
            ), patch(
                "app.api.v1.collections.delete_cache_pattern",
                new=AsyncMock(),
            ):
                transport = ASGITransport(app=app)
                async with AsyncClient(transport=transport, base_url="http://test") as client:
                    # Director mode matches only role_type == "director"
                    pr_dir = await client.post(
                        "/api/v1/collections/tmdb/preview",
                        json={"mode": "director", "tmdb_id": 525},
                    )
                    assert pr_dir.status_code == 200
                    d_body = pr_dir.json()
                    assert d_body["stats"]["total_tmdb"] == 2
                    assert d_body["stats"]["matched_count"] == 1
                    assert d_body["matched_items"][0]["tmdb_id"] == 27205

                    # Actor mode includes cast credit (series 63247)
                    pr_act = await client.post(
                        "/api/v1/collections/tmdb/preview",
                        json={"mode": "actor", "tmdb_id": 525},
                    )
                    assert pr_act.status_code == 200
                    a_body = pr_act.json()
                    assert a_body["stats"]["matched_count"] == 1
                    assert a_body["matched_items"][0]["kind"] == "series"
                    assert a_body["matched_items"][0]["series_id"] == s_tv.id

                    # Auto-fill director adds Inception
                    fr = await client.post(
                        f"/api/v1/collections/{col.id}/auto-fill-tmdb",
                        json={"mode": "director", "tmdb_id": 525},
                    )
                    assert fr.status_code == 200
                    assert fr.json()["added"] == 1
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()
