from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient, ASGITransport

from app.core.cache import clear_memory_cache, invalidate_media_cache, set_cache, get_cache
from app.main import app


@pytest.mark.asyncio
async def test_home_bundle_endpoint_returns_aggregated_payload_and_caches():
    """GET /api/v1/pages/home-bundle must return all home sections in one cached response."""
    clear_memory_cache()

    sample_movie = {
        "id": 1,
        "title": "Test Kino",
        "code": "TEST01",
        "release_year": 2026,
        "publish_status": "published",
    }
    sample_series = {
        "id": 2,
        "title": "Test Serial",
        "release_year": 2026,
        "publish_status": "published",
    }

    with (
        patch("app.api.v1.pages._build_home_bundle_payload", new=AsyncMock(return_value={
            "movies": [sample_movie],
            "series": [sample_series],
            "global_movies": [sample_movie],
            "global_series": [sample_series],
            "top10_movies": [sample_movie],
            "top10_series": [sample_series],
            "top10_global_movies": [sample_movie],
            "top10_global_series": [sample_series],
            "pages": [{"id": 5, "title": "Anime", "slug": "anime", "is_active": True, "movies_count": 1, "series_count": 1}],
            "collections": [],
            "dynamic_pages": [
                {
                    "page": {"id": 5, "title": "Anime", "slug": "anime", "is_active": True, "movies_count": 1, "series_count": 1},
                    "movies": [sample_movie],
                    "series": [sample_series],
                    "top_movies": [sample_movie],
                    "top_series": [sample_series],
                }
            ],
        })) as mock_builder,
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r1 = await client.get("/api/v1/pages/home-bundle?include_adult=false")
            r2 = await client.get("/api/v1/pages/home-bundle?include_adult=false")

    assert r1.status_code == 200
    assert r2.status_code == 200
    data = r1.json()
    assert len(data["movies"]) == 1
    assert len(data["series"]) == 1
    assert len(data["dynamic_pages"]) == 1
    assert mock_builder.await_count == 1, "Second home-bundle request must be served from cache"


@pytest.mark.asyncio
async def test_invalidate_media_cache_also_clears_pages_cache():
    """Invalidating media cache must also purge cached home-bundle and pages list."""
    clear_memory_cache()
    await set_cache("cache:pages:home-bundle:False:published", {"movies": []}, 300)
    await invalidate_media_cache("movie")
    assert await get_cache("cache:pages:home-bundle:False:published") is None


def test_website_home_uses_single_home_bundle_and_no_trailing_slash_pages():
    """Website Home and RootLayout must use /pages/home-bundle and /pages without trailing slash."""
    root = Path(__file__).resolve().parents[2]
    home_src = (root / "website" / "app" / "page.tsx").read_text(encoding="utf-8")
    layout_src = (root / "website" / "app" / "layout.tsx").read_text(encoding="utf-8")
    api_src = (root / "website" / "lib" / "api.ts").read_text(encoding="utf-8")

    assert 'fetchApi("/pages/home-bundle")' in home_src
    assert 'fetchApi("/pages/")' not in layout_src
    assert "pages\\/home-bundle" in api_src
