import asyncio
import time
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.mark.asyncio
async def test_build_home_bundle_runs_queries_in_bounded_parallel():
    """Home bundle builder must parallelize DB queries using bounded sessions."""
    from app.api.v1 import pages as pages_mod

    @asynccontextmanager
    async def _fake_session_ctx():
        yield MagicMock()

    async def slow_movies(*args, **kwargs):
        await asyncio.sleep(0.06)
        return ([], 0)

    async def slow_series(*args, **kwargs):
        await asyncio.sleep(0.06)
        return ([], 0)

    async def slow_pages(*args, **kwargs):
        await asyncio.sleep(0.04)
        return {
            "items": [
                {"id": 1, "title": "Anime", "slug": "anime", "is_active": True},
                {"id": 5, "title": "Doramalar", "slug": "doramalar", "is_active": True},
            ],
            "total": 2,
        }

    async def slow_collections(*args, **kwargs):
        await asyncio.sleep(0.04)
        return []

    fake_movie_svc = MagicMock()
    fake_movie_svc.list_movies = AsyncMock(side_effect=slow_movies)
    fake_series_svc = MagicMock()
    fake_series_svc.get_all_series = AsyncMock(side_effect=slow_series)

    with (
        patch("app.infrastructure.db.session.async_session_factory", side_effect=_fake_session_ctx),
        patch("app.api.v1.pages.MovieService", return_value=fake_movie_svc),
        patch("app.api.v1.pages.SeriesService", return_value=fake_series_svc),
        patch("app.api.v1.pages.MovieRepositoryImpl", return_value=MagicMock()),
        patch("app.api.v1.pages.SeriesRepository", return_value=MagicMock()),
        patch("app.api.v1.pages.list_pages", side_effect=slow_pages),
        patch("app.api.v1.collections.fetch_active_collections", side_effect=slow_collections),
        patch("app.core.curation.resolve_featured_bundle", new=AsyncMock(return_value={"hero": {}, "top10": {}})),
    ):
        t0 = time.monotonic()
        bundle = await pages_mod._build_home_bundle_payload_parallel("published", False, concurrency=4)
        elapsed = time.monotonic() - t0

    assert len(bundle["dynamic_pages"]) == 2
    # 16 queries @ 0.06s sequential = 0.96s+; concurrency=4 finishes in ~0.25-0.45s
    assert elapsed < 0.55, f"Home bundle queries ran sequentially ({elapsed:.3f}s)"


@pytest.mark.asyncio
async def test_prewarm_home_bundles_populates_false_and_true():
    """prewarm_home_bundles must warm both include_adult=False and include_adult=True keys."""
    from app.api.v1 import pages as pages_mod

    with patch("app.api.v1.pages._refresh_home_bundle_bg", new=AsyncMock()) as mock_refresh:
        await pages_mod.prewarm_home_bundles()

    called_keys = [c.args[0] for c in mock_refresh.await_args_list]
    assert "cache:pages:home-bundle:False:published" in called_keys
    assert "cache:pages:home-bundle:True:published" in called_keys


def test_main_lifespan_schedules_home_bundle_prewarm():
    """backend/app/main.py lifespan must schedule prewarm_home_bundles in the background."""
    root = Path(__file__).resolve().parents[2]
    main_src = (root / "backend" / "app" / "main.py").read_text(encoding="utf-8")
    assert "prewarm_home_bundles" in main_src


@pytest.mark.asyncio
async def test_parallel_home_bundle_instantiates_real_series_service_without_type_error():
    """Regression test: _build_home_bundle_payload_parallel and _refresh_home_bundle_bg
    must pass telegram_api when instantiating real SeriesService(SeriesRepository(...))."""
    from app.api.v1 import pages as pages_mod

    @asynccontextmanager
    async def _fake_session_ctx():
        yield MagicMock()

    with (
        patch("app.infrastructure.db.session.async_session_factory", side_effect=_fake_session_ctx),
        patch("app.infrastructure.db.repositories.movie_repo.MovieRepositoryImpl.list_movies", new=AsyncMock(return_value=([], 0))),
        patch("app.infrastructure.db.repositories.series_repository.SeriesRepository.get_all_series", new=AsyncMock(return_value=([], 0))),
        patch("app.api.v1.pages.list_pages", new=AsyncMock(return_value={"items": [], "total": 0})),
        patch("app.api.v1.collections.fetch_active_collections", new=AsyncMock(return_value=[])),
        patch("app.core.curation.resolve_featured_bundle", new=AsyncMock(return_value={"hero": {}, "top10": {}})),
    ):
        bundle = await pages_mod._build_home_bundle_payload_parallel("published", False, concurrency=4)
        assert bundle["movies"] == []
        assert bundle["series"] == []

        await pages_mod._refresh_home_bundle_bg("cache:pages:home-bundle:regression", "published", False)
        cached = await pages_mod.get_cache("cache:pages:home-bundle:regression")
        assert cached is not None
        assert cached["payload"]["series"] == []
