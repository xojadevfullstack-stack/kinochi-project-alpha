"""RED/GREEN tests for upload-time auto collection assignment and one-shot auto-create."""
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.deps import get_current_admin, get_db_session
from app.api.v1.collections import normalize_collection_category
from app.infrastructure.db.models.collection import CollectionItemModel, CollectionModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.session import Base
from app.main import app


def test_normalize_collection_category_supports_plural_types():
    assert normalize_collection_category("actor", True) == ("actor", False)
    assert normalize_collection_category("director", True) == ("director", False)
    assert normalize_collection_category("composer", True) == ("composer", False)
    assert normalize_collection_category("writer", True) == ("writer", False)
    assert normalize_collection_category("studio", True) == ("studio", False)


@pytest.mark.asyncio
async def test_auto_assign_creates_franchise_on_second_movie_and_skips_singleton():
    from app.core.collection_auto_assign import auto_assign_movie_collections

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            # Singleton movie (only 1 part in DB) -> must NOT create a collection
            m_solo = MovieModel(title="Solo Part 1", code="SOLO1", short_code="5101", tmdb_id=90001, release_year=2020, publish_status="published")
            # 2-part franchise in DB -> MUST auto-create franchise collection on 2nd movie
            m_jw1 = MovieModel(title="Jon Uik", code="JW1", short_code="5102", tmdb_id=245891, release_year=2014, director="Chad Stahelski", cast="Keanu Reeves, Ian McShane", publish_status="published")
            m_jw2 = MovieModel(title="Jon Uik 2", code="JW2", short_code="5103", tmdb_id=324552, release_year=2017, director="Chad Stahelski", cast="Keanu Reeves, Common", publish_status="published")
            # Existing actor collection -> MUST auto-link when cast matches exact full name
            col_actor = CollectionModel(name="Keanu Reeves", slug="keanu-reeves", category_type="actor", is_franchise=False, is_active=True)
            session.add_all([m_solo, m_jw1, m_jw2, col_actor])
            await session.commit()

            async def _fake_details(tmdb_id: int, content_type: str = "movie"):
                if tmdb_id == 90001:
                    return {"belongs_to_collection": {"id": 888, "name": "Solo Collection"}}
                if tmdb_id == 324552:
                    return {"belongs_to_collection": {"id": 404609, "name": "John Wick Collection"}}
                return {}

            async def _fake_col(col_id: int):
                if col_id == 888:
                    return {"id": 888, "name": "Solo Collection", "overview": "", "poster_url": None, "banner_url": None, "parts": [{"tmdb_id": 90001, "release_year": 2020}]}
                if col_id == 404609:
                    return {
                        "id": 404609,
                        "name": "John Wick Collection",
                        "overview": "Action franchise",
                        "poster_url": "https://img/jw.jpg",
                        "banner_url": "https://img/jw_bg.jpg",
                        "parts": [
                            {"tmdb_id": 245891, "release_year": 2014},
                            {"tmdb_id": 324552, "release_year": 2017},
                            {"tmdb_id": 458156, "release_year": 2019},
                        ],
                    }
                return None

            with patch("app.core.collection_auto_assign.tmdb_client.get_details", new=AsyncMock(side_effect=_fake_details)), \
                 patch("app.core.collection_auto_assign.tmdb_client.get_collection_details", new=AsyncMock(side_effect=_fake_col)):
                await auto_assign_movie_collections(session, m_solo)
                await auto_assign_movie_collections(session, m_jw2)
                await session.commit()

            cols = (await session.execute(select(CollectionModel))).scalars().all()
            slugs = {c.slug for c in cols}
            assert "solo-collection" not in slugs
            jw_col = next((c for c in cols if c.slug == "john-wick-collection"), None)
            assert jw_col is not None
            assert jw_col.category_type == "franchise"
            assert jw_col.is_franchise is True
            jw_items = (
                await session.execute(
                    select(CollectionItemModel)
                    .where(CollectionItemModel.collection_id == jw_col.id)
                    .order_by(CollectionItemModel.chronological_order.asc())
                )
            ).scalars().all()
            assert [i.movie_id for i in jw_items] == [m_jw1.id, m_jw2.id]
            assert [i.release_order for i in jw_items] == [1, 2]

            # Existing actor collection got m_jw2 auto-linked
            actor_items = (
                await session.execute(
                    select(CollectionItemModel).where(CollectionItemModel.collection_id == col_actor.id)
                )
            ).scalars().all()
            assert [i.movie_id for i in actor_items] == [m_jw2.id]
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_auto_create_tmdb_endpoint_creates_and_populates_in_one_call():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            m1 = MovieModel(title="Interstellar", code="INT1", short_code="5201", tmdb_id=157336, release_year=2014, publish_status="published")
            session.add(m1)
            await session.commit()

            async def _override_db():
                yield session

            app.dependency_overrides[get_db_session] = _override_db
            app.dependency_overrides[get_current_admin] = lambda: {"id": 1, "role": "admin"}

            with patch(
                "app.api.v1.collections.tmdb_client.get_person_details",
                new=AsyncMock(return_value={"id": 947, "name": "Hans Zimmer", "biography": "Composer", "photo_url": "https://img/hz.jpg"}),
            ), patch(
                "app.api.v1.collections.tmdb_client.get_person_combined_credits",
                new=AsyncMock(return_value=[{"tmdb_id": 157336, "content_type": "movie", "title": "Interstellar", "release_year": 2014, "release_date": "2014-11-05", "role": "Original Music Composer", "role_type": "composer"}]),
            ), patch("app.api.v1.collections.delete_cache_pattern", new=AsyncMock()):
                transport = ASGITransport(app=app)
                async with AsyncClient(transport=transport, base_url="http://test") as client:
                    resp = await client.post(
                        "/api/v1/collections/auto-create-tmdb",
                        json={"mode": "composer", "tmdb_id": 947, "name": "Hans Zimmer"},
                    )
                    assert resp.status_code == 201
                    body = resp.json()
                    assert body["category_type"] == "composer"
                    assert body["added"] == 1
                    assert body["slug"] == "hans-zimmer"
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_movie_update_and_series_create_update_auto_assign_collections():
    from app.domain.movies.entities import Movie
    from app.infrastructure.db.models.series import SeriesModel
    from app.infrastructure.db.repositories.movie_repo import MovieRepositoryImpl
    from app.infrastructure.db.repositories.series_repository import SeriesRepository

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            col_dir = CollectionModel(name="Christopher Nolan", slug="christopher-nolan", category_type="director", is_franchise=False, is_active=True)
            col_act = CollectionModel(name="Pedro Pascal", slug="pedro-pascal", category_type="actor", is_franchise=False, is_active=True)
            m_no_tmdb = MovieModel(title="Oppenheimer", code="OPP1", short_code="5301", tmdb_id=None, release_year=2023, publish_status="published")
            session.add_all([col_dir, col_act, m_no_tmdb])
            await session.commit()

            m_repo = MovieRepositoryImpl(session)
            s_repo = SeriesRepository(session)

            # Edit movie to add tmdb_id + director -> must auto-link to col_dir!
            with patch("app.core.collection_auto_assign.tmdb_client.get_details", new=AsyncMock(return_value={})), \
                 patch("app.core.tmdb_auto_enrich.enrich_model_tmdb_extensions_safe", new=AsyncMock(return_value=False)):
                await m_repo.update(
                    Movie(
                        id=m_no_tmdb.id,
                        title="Oppenheimer",
                        code="OPP1",
                        short_code="5301",
                        tmdb_id=872585,
                        director="Christopher Nolan",
                        release_year=2023,
                        publish_status="published",
                    )
                )
                # Create series with Pedro Pascal -> must auto-link to col_act!
                created_series = await s_repo.create_series(
                    {
                        "title": "The Last of Us",
                        "tmdb_id": 100088,
                        "release_year": 2023,
                        "cast": "Pedro Pascal, Bella Ramsey",
                        "publish_status": "published",
                    }
                )
                await session.commit()

            dir_items = (await session.execute(select(CollectionItemModel).where(CollectionItemModel.collection_id == col_dir.id))).scalars().all()
            assert [i.movie_id for i in dir_items] == [m_no_tmdb.id]

            act_items = (await session.execute(select(CollectionItemModel).where(CollectionItemModel.collection_id == col_act.id))).scalars().all()
            assert [i.series_id for i in act_items] == [created_series.id]
    finally:
        await engine.dispose()
