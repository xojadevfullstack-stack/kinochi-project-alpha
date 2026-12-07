"""Tests for 5-way catalog media breakdown in admin dashboard & deficit balancer."""
from __future__ import annotations

from datetime import datetime, timezone
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.infrastructure.db.models.category import CategoryModel
from app.infrastructure.db.models.ingest_item import IngestItemModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import SeriesModel
from app.infrastructure.db.session import Base


async def _seed_sample_catalog(session):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    cat_drama = CategoryModel(id=1, name="Drama", slug="drama")
    cat_anime = CategoryModel(id=2, name="Anime", slug="anime")
    cat_dorama = CategoryModel(id=3, name="Dorama", slug="dorama")
    session.add_all([cat_drama, cat_anime, cat_dorama])
    await session.flush()

    session.add_all([
        MovieModel(
            title="Inception",
            code="INC-100",
            short_code="100",
            genres="Fantastika, Triller",
            publish_status="published",
            created_at=now,
        ),
        MovieModel(
            title="Shrek",
            code="SHR-101",
            short_code="101",
            genres="Multfilm, Komediya",
            publish_status="published",
            created_at=now,
        ),
        MovieModel(
            title="Pending Hidden Film",
            code="PEN-102",
            short_code="102",
            genres="Drama",
            publish_status="pending",
            created_at=now,
        ),
        SeriesModel(
            title="Breaking Bad",
            status="completed",
            publish_status="published",
            categories=[cat_drama],
            created_at=now,
        ),
        SeriesModel(
            title="Goblin",
            status="completed",
            publish_status="published",
            categories=[cat_dorama],
            created_at=now,
        ),
        SeriesModel(
            title="Naruto",
            status="ongoing",
            publish_status="published",
            categories=[cat_anime],
            created_at=now,
        ),
        IngestItemModel(
            source="asilmedia",
            source_id="999",
            title="Shrek 2",
            media_type="multfilm",
            status="in_progress",
            created_at=now,
            updated_at=now,
        ),
    ])
    await session.commit()


@pytest.mark.asyncio
async def test_count_published_media_breakdown_separates_5_types_and_excludes_drama_series_from_dorama():
    from app.infrastructure.db.query_filters import build_media_breakdown, count_published_media_breakdown

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with session_factory() as session:
        await _seed_sample_catalog(session)
        counts = await count_published_media_breakdown(session)

    await engine.dispose()

    assert counts == {"movie": 1, "series": 1, "dorama": 1, "multfilm": 1, "anime": 1}
    breakdown = build_media_breakdown(counts)
    assert [row["key"] for row in breakdown] == ["movie", "series", "dorama", "multfilm", "anime"]
    assert all(row["count"] == 1 and row["share_pct"] == 20.0 for row in breakdown)


@pytest.mark.asyncio
async def test_dashboard_endpoint_returns_5_media_breakdown_counts_and_percentages():
    from app.api.deps import get_current_admin, get_db_session
    from app.main import app

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with session_factory() as session:
        await _seed_sample_catalog(session)

    async def _override_session():
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_db_session] = _override_session
    app.dependency_overrides[get_current_admin] = lambda: {"id": 1, "username": "admin"}
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/api/v1/statistics/dashboard")
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()

    assert resp.status_code == 200
    data = resp.json()
    assert data["total_catalog"] == 5
    by_key = {row["key"]: row for row in data["media_breakdown"]}
    assert set(by_key.keys()) == {"movie", "series", "dorama", "multfilm", "anime"}
    assert by_key["movie"]["count"] == 1 and by_key["movie"]["share_pct"] == 20.0
    assert by_key["dorama"]["target_pct"] == 15.0
    assert len(data["active_uploads"]) == 1
    assert data["active_uploads"][0]["title"] == "Shrek 2"
    assert data["active_uploads"][0]["media_type"] == "multfilm"
