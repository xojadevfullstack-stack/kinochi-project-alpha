"""Regression tests: GET /movies/by-source must not self-collide with movie-created series_sources rows."""
from __future__ import annotations

from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.deps import get_db_session
from app.infrastructure.db.session import Base
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import SeriesModel
from app.infrastructure.db.models.source import SourceModel
from app.main import app


@pytest.mark.asyncio
async def test_movies_by_source_ignores_orphan_series_source_and_blocks_real_series():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with session_factory() as db:
        # Case 1: Movie + its own series_sources row created by open-topic (NO real SeriesModel)
        db.add(SourceModel(id=1538, name="Oppenheimer (Topic)", type="superguruh", chat_id=-1003847632555, topic_id=18420))
        db.add(MovieModel(id=1239, title="Oppenheimer", code="8QEN7K", release_year=2023, source_chat_id=-1003847632555, source_topic_id=18420))

        # Case 2: Movie + SourceModel + real SeriesModel linked via source_id
        db.add(SourceModel(id=2001, name="Shared", type="superguruh", chat_id=-1003847632555, topic_id=19001))
        db.add(MovieModel(id=1301, title="Collision Via Source", code="COL001", release_year=2025, source_chat_id=-1003847632555, source_topic_id=19001))
        db.add(SeriesModel(id=2301, title="Real Series 1", source_id=2001))
        await db.commit()

    async def _override_db():
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_db_session] = _override_db
    try:
        with patch("app.api.v1.movies.async_session_factory", session_factory):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                r1 = await client.get("/api/v1/movies/by-source", params={"chat_id": -1003847632555, "topic_id": 18420})
                assert r1.status_code == 200, r1.text
                assert r1.json()["id"] == 1239

                r2 = await client.get("/api/v1/movies/by-source", params={"chat_id": -1003847632555, "topic_id": 19001})
                assert r2.status_code == 409, r2.text
                assert r2.json()["detail"]["defect"] == "ambiguous_topic"
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        await engine.dispose()
