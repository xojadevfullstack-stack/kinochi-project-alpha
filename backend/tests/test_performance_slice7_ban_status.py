from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_db_session
from app.core.cache import clear_memory_cache
from app.core.config import settings
from app.main import app


@pytest.mark.asyncio
async def test_ban_status_endpoint_uses_single_scalar_query_and_caches(monkeypatch):
    """GET /users/by-telegram/{id}/ban-status must check only is_banned and cache for 300s."""
    clear_memory_cache()
    monkeypatch.setattr(settings, "BOT_API_SECRET", "test-bot-secret")

    mock_db = MagicMock()
    mock_db.scalar = AsyncMock(return_value=False)

    async def _override_db():
        yield mock_db

    app.dependency_overrides[get_db_session] = _override_db
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r1 = await client.get(
                "/api/v1/users/by-telegram/555123/ban-status",
                headers={"X-Bot-Secret": "test-bot-secret"},
            )
            r2 = await client.get(
                "/api/v1/users/by-telegram/555123/ban-status",
                headers={"X-Bot-Secret": "test-bot-secret"},
            )
        assert r1.status_code == 200
        assert r1.json() == {"telegram_id": 555123, "is_banned": False}
        assert r2.status_code == 200
        assert mock_db.scalar.await_count == 1
    finally:
        app.dependency_overrides.clear()
