"""Regression tests: Movie/Series repositories must refresh updated_at after auto-enrich/auto-assign flushes."""
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.domain.movies.entities import Movie
from app.domain.series.entities import SeriesCreate, SeriesUpdate
from app.infrastructure.db.repositories.movie_repo import MovieRepositoryImpl
from app.infrastructure.db.repositories.series_repository import SeriesRepository
from app.infrastructure.db.session import Base


async def _fake_enrich_mutates_and_flushes(session: AsyncSession, model, content_type: str) -> bool:
    async with session.begin_nested():
        model.imdb_id = "tt1234567" if content_type == "movie" else "tt7654321"
        await session.flush()
    return True


@pytest.mark.asyncio
async def test_movie_repo_create_and_update_do_not_raise_missing_greenlet():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            repo = MovieRepositoryImpl(session)
            with patch(
                "app.core.collection_auto_assign.auto_assign_movie_collections",
                new=AsyncMock(return_value=0),
            ), patch(
                "app.core.tmdb_auto_enrich.enrich_model_tmdb_extensions_safe",
                new=AsyncMock(side_effect=_fake_enrich_mutates_and_flushes),
            ):
                created = await repo.create(
                    Movie(
                        title="Kuryer",
                        code="KURY1",
                        short_code="9001",
                        tmdb_id=555001,
                        release_year=2026,
                        publish_status="published",
                    )
                )
                assert created.id is not None
                assert created.imdb_id == "tt1234567"
                assert created.updated_at is not None

                created.title = "Kuryer Updated"
                updated = await repo.update(created)
                assert updated.title == "Kuryer Updated"
                assert updated.updated_at is not None
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_series_repo_create_and_update_keep_updated_at_loaded():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            repo = SeriesRepository(session)
            with patch(
                "app.core.collection_auto_assign.auto_assign_series_collections",
                new=AsyncMock(return_value=0),
            ), patch(
                "app.core.tmdb_auto_enrich.enrich_model_tmdb_extensions_safe",
                new=AsyncMock(side_effect=_fake_enrich_mutates_and_flushes),
            ):
                created = await repo.create_series(
                    SeriesCreate(
                        title="Test Serial",
                        tmdb_id=555002,
                        release_year=2026,
                    )
                )
                assert created.id is not None
                assert created.imdb_id == "tt7654321"
                # Direct sync attribute read must NOT trigger lazy IO / MissingGreenlet
                assert created.updated_at is not None

                updated = await repo.update_series(
                    created.id,
                    SeriesUpdate(title="Test Serial Updated"),
                )
                assert updated is not None
                assert updated.title == "Test Serial Updated"
                assert updated.updated_at is not None
    finally:
        await engine.dispose()
