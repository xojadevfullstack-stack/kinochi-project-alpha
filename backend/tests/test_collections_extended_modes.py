"""RED/GREEN tests for extended TMDb collection modes, local filter auto-fill, and Forsaj alias auto-link."""
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.deps import get_current_admin, get_db_session
from app.infrastructure.db.models.collection import CollectionItemModel, CollectionModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import SeriesModel
from app.infrastructure.db.repositories.movie_repo import MovieRepositoryImpl
from app.infrastructure.db.session import Base
from app.main import app


@pytest.mark.asyncio
async def test_movie_repo_autolinks_fast_and_furious_into_forsaj_slug():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            col = CollectionModel(
                name="Forsaj",
                slug="forsaj",
                is_franchise=True,
                category_type="franchise",
                is_active=True,
            )
            session.add(col)
            await session.commit()

            repo = MovieRepositoryImpl(session)
            from app.domain.movies.entities import Movie

            created = await repo.create(
                Movie(
                    id=None,
                    title="Forsaj 8",
                    original_title="The Fate of the Furious",
                    code="FF8TST",
                    short_code="8808",
                    tmdb_id=337339,
                    release_year=2017,
                    publish_status="published",
                )
            )
            await session.commit()

            rows = (
                await session.execute(
                    select(CollectionItemModel).where(CollectionItemModel.collection_id == col.id)
                )
            ).scalars().all()
            assert len(rows) == 1
            assert rows[0].movie_id == created.id
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_extended_tmdb_modes_and_local_filter_autofill():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            col_studio = CollectionModel(name="Pixar", slug="pixar", is_franchise=False, category_type="theme", is_active=True)
            col_2026 = CollectionModel(name="2026 Premyeralar", slug="y2026", is_franchise=False, category_type="theme", is_active=True)
            col_space = CollectionModel(name="Hans Zimmer", slug="hans-zimmer", is_franchise=False, category_type="theme", is_active=True)
            m1 = MovieModel(title="Toy Story", code="TS1", short_code="6001", tmdb_id=862, release_year=1995, genres="Animatsiya, Komediya", imdb_rating=8.3, publish_status="published")
            m2 = MovieModel(title="Duna 3", code="DN3", short_code="6002", tmdb_id=1001, release_year=2026, genres="Ilmiy fantastika, Sarguzasht", imdb_rating=8.1, publish_status="published")
            m3 = MovieModel(title="Interstellar", code="INT", short_code="6003", tmdb_id=157336, release_year=2014, genres="Ilmiy fantastika, Drama", imdb_rating=8.7, publish_status="published")
            m4 = MovieModel(title="Qo'rqinchli 2026", code="HR26", short_code="6004", tmdb_id=1002, release_year=2026, genres="Dahshatli", imdb_rating=6.5, publish_status="published")
            s1 = SeriesModel(title="Koinot Serial", tmdb_id=2001, release_year=2026, publish_status="published")
            session.add_all([col_studio, col_2026, col_space, m1, m2, m3, m4, s1])
            await session.commit()

            async def _override_db():
                yield session

            app.dependency_overrides[get_db_session] = _override_db
            app.dependency_overrides[get_current_admin] = lambda: {"id": 1, "role": "admin"}

            with patch(
                "app.api.v1.collections.tmdb_client.search_company",
                new=AsyncMock(return_value=[{"id": 3, "name": "Pixar"}]),
            ), patch(
                "app.api.v1.collections.tmdb_client.discover_by_filters",
                new=AsyncMock(return_value=[{"tmdb_id": 862, "content_type": "movie", "title": "Toy Story", "release_year": 1995, "release_date": "1995-11-22"}]),
            ), patch(
                "app.api.v1.collections.tmdb_client.get_person_details",
                new=AsyncMock(return_value={"id": 947, "name": "Hans Zimmer", "biography": "Composer", "photo_url": None}),
            ), patch(
                "app.api.v1.collections.tmdb_client.get_person_combined_credits",
                new=AsyncMock(return_value=[{"tmdb_id": 157336, "content_type": "movie", "title": "Interstellar", "release_year": 2014, "release_date": "2014-11-05", "role": "Original Music Composer", "role_type": "composer"}]),
            ), patch(
                "app.api.v1.collections.delete_cache_pattern",
                new=AsyncMock(),
            ):
                transport = ASGITransport(app=app)
                async with AsyncClient(transport=transport, base_url="http://test") as client:
                    # 1. Studio search & preview
                    sr = await client.get("/api/v1/collections/tmdb/search?mode=studio&q=pixar")
                    assert sr.status_code == 200
                    assert sr.json()[0]["id"] == 3

                    pr = await client.post("/api/v1/collections/tmdb/preview", json={"mode": "studio", "tmdb_id": 3})
                    assert pr.status_code == 200
                    assert pr.json()["stats"]["matched_count"] == 1
                    assert pr.json()["matched_items"][0]["tmdb_id"] == 862

                    # 2. Composer preview
                    cp = await client.post("/api/v1/collections/tmdb/preview", json={"mode": "composer", "tmdb_id": 947})
                    assert cp.status_code == 200
                    assert cp.json()["stats"]["matched_count"] == 1
                    assert cp.json()["matched_items"][0]["tmdb_id"] == 157336

                    # 3. Local DB filter auto-fill (year=2026, movies only)
                    fr = await client.post(
                        f"/api/v1/collections/{col_2026.id}/auto-fill-filter",
                        json={"release_year": 2026, "content_type": "movie"},
                    )
                    assert fr.status_code == 200
                    assert fr.json()["added"] == 2
                    assert fr.json()["matched"] == 2

                    # 4. Idempotent rerun with genre filter adds 0 duplicates
                    fr_dup = await client.post(
                        f"/api/v1/collections/{col_2026.id}/auto-fill-filter",
                        json={"release_year": 2026, "genre": "Dahshatli", "content_type": "movie"},
                    )
                    assert fr_dup.status_code == 200
                    assert fr_dup.json()["added"] == 0
                    assert fr_dup.json()["skipped"] == 1
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()
