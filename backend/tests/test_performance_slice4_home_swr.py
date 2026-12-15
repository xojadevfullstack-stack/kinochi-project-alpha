import asyncio
import time
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.cache import clear_memory_cache, set_cache
from app.main import app


@pytest.mark.asyncio
async def test_home_bundle_single_flight_coalesces_concurrent_cold_requests():
    """Concurrent cold requests to /pages/home-bundle must execute builder only once."""
    clear_memory_cache()

    async def slow_builder(*args, **kwargs):
        await asyncio.sleep(0.08)
        return {
            "movies": [{"id": 1, "title": "A"}],
            "series": [],
            "global_movies": [],
            "global_series": [],
            "top10_movies": [],
            "top10_series": [],
            "top10_global_movies": [],
            "top10_global_series": [],
            "pages": [],
            "collections": [],
            "dynamic_pages": [],
        }

    with patch("app.api.v1.pages._build_home_bundle_payload", new=AsyncMock(side_effect=slow_builder)) as mock_builder:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            responses = await asyncio.gather(
                *[client.get("/api/v1/pages/home-bundle?include_adult=false") for _ in range(5)]
            )

    assert all(r.status_code == 200 for r in responses)
    assert mock_builder.await_count == 1


@pytest.mark.asyncio
async def test_home_bundle_returns_stale_immediately_and_refreshes_in_background():
    """Stale home-bundle entry must return immediately without blocking on DB rebuild."""
    clear_memory_cache()
    stale_payload = {
        "movies": [{"id": 99, "title": "Stale Movie"}],
        "series": [],
        "global_movies": [],
        "global_series": [],
        "top10_movies": [],
        "top10_series": [],
        "top10_global_movies": [],
        "top10_global_series": [],
        "pages": [],
        "collections": [],
        "dynamic_pages": [],
    }
    await set_cache(
        "cache:pages:home-bundle:False:published",
        {"payload": stale_payload, "fresh_until": time.time() - 60},
        1800,
    )

    with patch("app.api.v1.pages._schedule_home_bundle_refresh") as mock_bg:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            t0 = time.monotonic()
            resp = await client.get("/api/v1/pages/home-bundle?include_adult=false")
            elapsed = time.monotonic() - t0

    assert resp.status_code == 200
    assert resp.json()["movies"][0]["title"] == "Stale Movie"
    assert elapsed < 0.2
    mock_bg.assert_called_once()


def test_serialize_items_slims_heavy_fields_and_truncates_description():
    """Home bundle serialization must strip heavy unused fields and cap description length."""
    from app.api.v1.pages import _serialize_items

    raw = [{
        "id": 10,
        "title": "Slim Test",
        "poster_url": "https://example.com/p.jpg",
        "code": "SLM1",
        "release_year": 2026,
        "imdb_rating": 8.4,
        "description": "A" * 350,
        "cast": "Very long cast list...",
        "director": "Director Name",
        "translations": [{"id": 1, "language": "uz"}],
        "telegram_file_id": "AgAC...",
        "search_aliases": "alias1 alias2",
        "seasons": [{"id": 1}],
    }]
    slimmed = _serialize_items(raw)
    item = slimmed[0]
    assert item["id"] == 10
    assert item["title"] == "Slim Test"
    assert item["poster_url"] == "https://example.com/p.jpg"
    assert len(item["description"]) <= 220
    for dropped in ("cast", "director", "translations", "telegram_file_id", "search_aliases", "seasons"):
        assert dropped not in item


def test_website_layout_defers_telegram_script():
    """website/app/layout.tsx must not block initial hydration with beforeInteractive Telegram CDN script."""
    root = Path(__file__).resolve().parents[2]
    layout_src = (root / "website" / "app" / "layout.tsx").read_text(encoding="utf-8")
    assert 'telegram-web-app.js" strategy="afterInteractive"' in layout_src
