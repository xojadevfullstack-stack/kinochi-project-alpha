"""Regression tests for release_year DESC default and explicit sort across movies and series."""

import datetime
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

import app.main as main_module
from app.api.deps import get_db_session
from app.infrastructure.db.models import MovieModel, SeriesModel
from app.infrastructure.db.session import Base


@pytest.mark.asyncio
async def test_movies_and_series_default_and_year_sort_order_newest_year_first(engine, db_session: AsyncSession):
    fastapi_app = main_module.app
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    m_2025 = MovieModel(
        title="Film 2025",
        code="yr_m25",
        publish_status="published",
        release_year=2025,
        created_at=datetime.datetime(2026, 1, 1, 10, 0, 0),
    )
    m_2017_latest = MovieModel(
        title="Film 2017 Uploaded Later",
        code="yr_m17",
        publish_status="published",
        release_year=2017,
        created_at=datetime.datetime(2026, 1, 3, 10, 0, 0),
    )
    m_null_year = MovieModel(
        title="Film Null Year",
        code="yr_mn0",
        publish_status="published",
        release_year=None,
        created_at=datetime.datetime(2026, 1, 4, 10, 0, 0),
    )

    s_2026 = SeriesModel(
        title="Series 2026",
        publish_status="published",
        release_year=2026,
        updated_at=datetime.datetime(2026, 1, 1, 10, 0, 0),
        created_at=datetime.datetime(2026, 1, 1, 10, 0, 0),
    )
    s_2019_latest = SeriesModel(
        title="Series 2019 Updated Later",
        publish_status="published",
        release_year=2019,
        updated_at=datetime.datetime(2026, 1, 5, 10, 0, 0),
        created_at=datetime.datetime(2026, 1, 1, 10, 0, 0),
    )
    s_zero_year = SeriesModel(
        title="Series Zero Year",
        publish_status="published",
        release_year=0,
        updated_at=datetime.datetime(2026, 1, 6, 10, 0, 0),
        created_at=datetime.datetime(2026, 1, 1, 10, 0, 0),
    )

    db_session.add_all([m_2025, m_2017_latest, m_null_year, s_2026, s_2019_latest, s_zero_year])
    await db_session.commit()
    for obj in (m_2025, m_2017_latest, m_null_year, s_2026, s_2019_latest, s_zero_year):
        await db_session.refresh(obj)

    async def override_db():
        yield db_session

    fastapi_app.dependency_overrides[get_db_session] = override_db
    m_ids = {m_2025.id, m_2017_latest.id, m_null_year.id}
    s_ids = {s_2026.id, s_2019_latest.id, s_zero_year.id}

    from app.core.cache import delete_cache_pattern

    await delete_cache_pattern("cache:movies:*")
    await delete_cache_pattern("cache:series:*")

    try:
        async with AsyncClient(transport=ASGITransport(app=fastapi_app), base_url="http://test") as client:
            for q in ("/api/v1/movies?limit=50", "/api/v1/movies?sort=year&limit=50"):
                resp = await client.get(q)
                assert resp.status_code == 200, resp.text
                got = [x["id"] for x in resp.json()["items"] if x["id"] in m_ids]
                assert got == [m_2025.id, m_2017_latest.id, m_null_year.id]

            resp_m_latest = await client.get("/api/v1/movies?sort=latest&limit=50")
            assert [x["id"] for x in resp_m_latest.json()["items"] if x["id"] in m_ids] == [
                m_null_year.id,
                m_2017_latest.id,
                m_2025.id,
            ]

            for q in ("/api/v1/series?limit=50", "/api/v1/series?sort=year&limit=50"):
                resp = await client.get(q)
                assert resp.status_code == 200, resp.text
                got = [x["id"] for x in resp.json()["items"] if x["id"] in s_ids]
                assert got == [s_2026.id, s_2019_latest.id, s_zero_year.id]

            resp_s_latest = await client.get("/api/v1/series?sort=latest&limit=50")
            assert [x["id"] for x in resp_s_latest.json()["items"] if x["id"] in s_ids] == [
                s_zero_year.id,
                s_2019_latest.id,
                s_2026.id,
            ]
    finally:
        await delete_cache_pattern("cache:movies:*")
        await delete_cache_pattern("cache:series:*")
        fastapi_app.dependency_overrides.pop(get_db_session, None)
