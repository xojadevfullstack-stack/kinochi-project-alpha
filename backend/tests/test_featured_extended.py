"""Tests for premieres curation, popular_search pinning, and 1-click quick-pin."""

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin, get_db_session
from app.core.cache import clear_memory_cache
from app.infrastructure.db.models.featured_slot import FeaturedSlotModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import SeriesModel
from app.main import app


@pytest.mark.asyncio
async def test_premieres_popular_search_and_quick_pin(db_session: AsyncSession):
    movies = [
        MovieModel(
            title=f"Ext Film {i}",
            code=f"EX{i:04d}",
            short_code=str(8100 + i),
            release_year=2020 + (i % 6),
            imdb_rating=6.5 + i * 0.2,
            search_count=i * 10,
            view_count=i * 5,
            publish_status="published",
        )
        for i in range(1, 10)
    ]
    series = [
        SeriesModel(
            title=f"Ext Series {i}",
            release_year=2024,
            imdb_rating=8.2,
            search_count=i * 3,
            publish_status="published",
        )
        for i in range(1, 3)
    ]
    db_session.add_all(movies + series)
    await db_session.commit()

    async def _override_db():
        yield db_session

    async def _override_admin():
        return {"id": 1, "sub": "admin", "role": "admin"}

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_current_admin] = _override_admin
    clear_memory_cache()
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # 1. Premieres curation works with smart auto-fill
            target_m = movies[0]
            prem_put = await client.put(
                "/api/v1/featured/premieres/all",
                json={"items": [{"position": 1, "media_type": "movie", "media_id": target_m.id}]},
            )
            assert prem_put.status_code == 200, prem_put.text
            prem_items = prem_put.json()["items"]
            assert len(prem_items) == 10
            assert prem_items[0]["id"] == target_m.id
            assert prem_items[0]["slot_source"] == "manual"
            assert prem_items[1]["slot_source"] == "auto"

            # 2. popular_search pin puts chosen media at #1 of /search/popular
            pop_put = await client.put(
                "/api/v1/featured/popular_search/all",
                json={"items": [{"position": 1, "media_type": "movie", "media_id": target_m.id}]},
            )
            assert pop_put.status_code == 200, pop_put.text
            pop_resp = await client.get("/api/v1/search/popular?limit=8&include_adult=true")
            assert pop_resp.status_code == 200, pop_resp.text
            pop_results = pop_resp.json()["results"]
            assert len(pop_results) == 8
            assert pop_results[0]["id"] == target_m.id
            assert pop_results[0]["type"] == "movie"
            # No duplicate in remaining popular items
            assert len({(r["type"], r["id"]) for r in pop_results}) == len(pop_results)

            # 3. 1-click quick-pin puts movie at hero/all #1 and moves cleanly without duplicate errors
            qp1 = await client.post(
                "/api/v1/featured/quick-pin",
                json={"section": "hero", "category": "all", "media_type": "movie", "media_id": target_m.id, "position": 1},
            )
            assert qp1.status_code == 200, qp1.text
            assert qp1.json()["items"][0]["id"] == target_m.id
            assert qp1.json()["items"][0]["slot_source"] == "manual"

            # Move same movie to position 2 -> old position 1 clears without duplicate error
            qp2 = await client.post(
                "/api/v1/featured/quick-pin",
                json={"section": "hero", "category": "all", "media_type": "movie", "media_id": target_m.id, "position": 2},
            )
            assert qp2.status_code == 200, qp2.text
            assert qp2.json()["items"][1]["id"] == target_m.id
            assert qp2.json()["items"][1]["slot_source"] == "manual"
            hero_keys = [(x["is_series"], x["id"]) for x in qp2.json()["items"]]
            assert len(hero_keys) == len(set(hero_keys))
    finally:
        await db_session.execute(delete(FeaturedSlotModel))
        await db_session.commit()
        clear_memory_cache()
        app.dependency_overrides.clear()
