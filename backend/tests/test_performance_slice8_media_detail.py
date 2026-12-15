from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_movie_service, get_series_service
from app.core.cache import clear_memory_cache
from app.main import app


@pytest.mark.asyncio
async def test_movie_and_series_credits_endpoints_are_cached():
    """GET /movies/{id}/credits and /series/{id}/credits must cache TMDb + DB results."""
    clear_memory_cache()
    mock_movie_svc = MagicMock()
    mock_movie_svc.get_movie_by_id = AsyncMock(return_value=SimpleNamespace(id=1, code="M1", tmdb_id=101))
    mock_movie_svc.get_movie_by_code = AsyncMock(return_value=SimpleNamespace(id=1, code="M1", tmdb_id=101))

    mock_series_svc = MagicMock()
    mock_series_svc.get_series_by_id = AsyncMock(return_value=SimpleNamespace(id=2, tmdb_id=202))
    mock_series_svc.get_series_by_code = AsyncMock(return_value=SimpleNamespace(id=2, tmdb_id=202))

    app.dependency_overrides[get_movie_service] = lambda: mock_movie_svc
    app.dependency_overrides[get_series_service] = lambda: mock_series_svc
    try:
        with patch(
            "app.infrastructure.external.tmdb_client.tmdb_client.get_credits_and_details",
            new=AsyncMock(return_value={"items": [{"name": "Actor"}], "details": {"id": 1}}),
        ) as mock_tmdb:
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                r1 = await client.get("/api/v1/movies/M1/credits")
                r2 = await client.get("/api/v1/movies/M1/credits")
                r3 = await client.get("/api/v1/series/2/credits")
                r4 = await client.get("/api/v1/series/2/credits")

        assert r1.status_code == 200 and r2.status_code == 200
        assert r3.status_code == 200 and r4.status_code == 200
        assert mock_tmdb.await_count == 2
        assert mock_movie_svc.get_movie_by_code.await_count == 1
        assert mock_series_svc.get_series_by_id.await_count == 1
    finally:
        app.dependency_overrides.clear()
