import os
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiogram.types import Message, User
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_category_service
from app.core.cache import clear_memory_cache
from app.main import app


@pytest.mark.asyncio
async def test_categories_list_endpoint_is_cached():
    """GET /api/v1/categories must cache results to avoid repeated DB roundtrips on catalog pages."""
    clear_memory_cache()
    fake_cats = [{"id": 1, "name": "Action", "slug": "action", "is_active": True}]
    mock_svc = MagicMock()
    mock_svc.list_categories = AsyncMock(return_value=fake_cats)

    app.dependency_overrides[get_category_service] = lambda: mock_svc
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r1 = await client.get("/api/v1/categories")
            r2 = await client.get("/api/v1/categories")
        assert r1.status_code == 200 and r2.status_code == 200
        assert r1.json() == fake_cats
        assert mock_svc.list_categories.await_count == 1
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_throttling_middleware_defaults_to_zero_latency_in_memory():
    """ThrottlingMiddleware must skip remote Redis RTT by default unless BOT_THROTTLE_USE_REDIS=1."""
    bot_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "bot"))
    if bot_dir not in sys.path:
        sys.path.append(bot_dir)
    import middlewares.throttling as th_mod

    th_mod._memory_rate_limits.clear()
    default_client = th_mod.redis_client
    if default_client is None:
        # Ensure we still assert behavior even if redis_client couldn't initialize at import
        fake_default = MagicMock()
        fake_default.pipeline = MagicMock(side_effect=AssertionError("Should not call default Redis"))
        th_mod.redis_client = fake_default
        th_mod._DEFAULT_REDIS_CLIENT = fake_default

    mw = th_mod.ThrottlingMiddleware(limit_per_minute=5)
    handler = AsyncMock(return_value="OK")
    msg = MagicMock(spec=Message)
    msg.from_user = User(id=998877, is_bot=False, first_name="Fast")
    msg.answer = AsyncMock()

    with patch.dict(os.environ, {"BOT_THROTTLE_USE_REDIS": ""}, clear=False):
        if th_mod.redis_client is th_mod._DEFAULT_REDIS_CLIENT:
            with patch.object(th_mod.redis_client, "pipeline", side_effect=AssertionError("Remote Redis must not be called")):
                res = await mw(handler, msg, {})
        else:
            res = await mw(handler, msg, {})

    assert res == "OK"
    handler.assert_awaited_once()
    th_mod._memory_rate_limits.clear()
    if default_client is not None:
        th_mod.redis_client = default_client
