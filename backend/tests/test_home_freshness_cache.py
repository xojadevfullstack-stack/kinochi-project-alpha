import time
from pathlib import Path
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_admin_or_bot
from app.core.cache import clear_memory_cache, get_cache, set_cache
from app.main import app


def test_pages_fresh_ttl_and_mutation_endpoints_invalidate_pages_cache():
    """Home bundle fresh TTL must stay short and publish/update modules must clear cache:pages:*."""
    from app.api.v1 import pages as pages_mod

    assert pages_mod._HOME_BUNDLE_FRESH_TTL <= 30

    root = Path(__file__).resolve().parents[2]
    for rel in (
        "backend/app/api/v1/movies.py",
        "backend/app/api/v1/series.py",
        "backend/app/api/v1/audit.py",
        "backend/app/api/v1/collections.py",
    ):
        src = (root / rel).read_text(encoding="utf-8")
        assert 'cache:pages:*' in src, f"{rel} must invalidate cache:pages:* on mutations"


@pytest.mark.asyncio
async def test_internal_invalidate_cache_clears_home_bundle():
    """POST /api/v1/pages/internal/invalidate-cache clears stale home-bundle keys."""
    clear_memory_cache()
    key = "cache:pages:home-bundle:False:published"
    await set_cache(key, {"payload": {"movies": []}, "fresh_until": time.time() + 300}, 1800)
    assert await get_cache(key) is not None

    app.dependency_overrides[get_admin_or_bot] = lambda: {"role": "bot"}
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post("/api/v1/pages/internal/invalidate-cache")
        assert resp.status_code == 200
        assert await get_cache(key) is None
    finally:
        app.dependency_overrides.pop(get_admin_or_bot, None)
