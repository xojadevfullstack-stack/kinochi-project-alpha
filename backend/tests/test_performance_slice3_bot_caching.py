from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_db_session, get_movie_service, get_series_service
from app.core.cache import clear_memory_cache
from app.main import app


@pytest.mark.asyncio
async def test_get_movie_by_code_and_id_are_cached():
    """GET /api/v1/movies/code/{code} and /movies/{id} must cache hits to avoid repeated DB roundtrips."""
    clear_memory_cache()
    fake_movie = {
        "id": 42,
        "title": "Cached Movie",
        "code": "CCH001",
        "short_code": "4201",
        "publish_status": "published",
        "categories": [],
        "pages": [],
        "translations": [],
    }
    mock_service = MagicMock()
    mock_service.get_movie_by_code = AsyncMock(return_value=fake_movie)
    mock_service.get_movie = AsyncMock(return_value=fake_movie)

    app.dependency_overrides[get_movie_service] = lambda: mock_service
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r1 = await client.get("/api/v1/movies/code/4201")
            r2 = await client.get("/api/v1/movies/code/4201")
            r3 = await client.get("/api/v1/movies/42")
            r4 = await client.get("/api/v1/movies/42")
        assert r1.status_code == 200 and r2.status_code == 200
        assert r3.status_code == 200 and r4.status_code == 200
        assert mock_service.get_movie_by_code.await_count == 1
        assert mock_service.get_movie.await_count == 1
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_get_series_by_code_is_cached():
    """GET /api/v1/series/code/{code} must cache series lookups."""
    clear_memory_cache()
    fake_series = {
        "id": 77,
        "title": "Cached Series",
        "publish_status": "published",
        "created_at": "2026-12-16T00:00:00Z",
        "updated_at": "2026-12-16T00:00:00Z",
        "seasons": [],
        "categories": [],
        "pages": [],
    }
    mock_service = MagicMock()
    mock_service.get_series_by_code = AsyncMock(return_value=fake_series)

    app.dependency_overrides[get_series_service] = lambda: mock_service
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r1 = await client.get("/api/v1/series/code/s_77")
            r2 = await client.get("/api/v1/series/code/s_77")
        assert r1.status_code == 200 and r2.status_code == 200
        assert mock_service.get_series_by_code.await_count == 1
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_movie_franchise_context_caches_negative_404():
    """GET /api/v1/collections/movie-context/{code} must negative-cache 404 misses."""
    clear_memory_cache()
    mock_db = MagicMock()
    empty_res = SimpleNamespace(scalar_one_or_none=lambda: None)
    mock_db.execute = AsyncMock(return_value=empty_res)

    async def _override_db():
        yield mock_db

    app.dependency_overrides[get_db_session] = _override_db
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r1 = await client.get("/api/v1/collections/movie-context/NO_FRANCHISE")
            r2 = await client.get("/api/v1/collections/movie-context/NO_FRANCHISE")
        assert r1.status_code == 404
        assert r2.status_code == 404
        assert mock_db.execute.await_count == 1
    finally:
        app.dependency_overrides.clear()
