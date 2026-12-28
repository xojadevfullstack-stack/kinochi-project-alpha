"""Tests for smart Hero Banner & Top 10 curation (auto / hybrid / manual merge + CRUD API)."""

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin, get_db_session
from app.infrastructure.db.models.featured_slot import FeaturedSlotModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.page import PageModel
from app.infrastructure.db.models.series import SeriesModel
from app.main import app


def _make_movie(idx: int, title: str, *, rating: float = 7.0, year: int = 2024, views: int = 0, genres: str = "Action", is_18_plus: bool = False) -> MovieModel:
    return MovieModel(
        title=title,
        code=f"MV{idx:04d}",
        short_code=str(7000 + idx),
        release_year=year,
        imdb_rating=rating,
        tmdb_rating=rating,
        view_count=views,
        genres=genres,
        poster_url=f"https://example.com/m{idx}.jpg",
        publish_status="published",
        is_18_plus=is_18_plus,
    )


def _make_series(idx: int, title: str, *, rating: float = 8.0, year: int = 2025, views: int = 0, is_18_plus: bool = False) -> SeriesModel:
    return SeriesModel(
        title=title,
        release_year=year,
        imdb_rating=rating,
        tmdb_rating=rating,
        view_count=views,
        poster_url=f"https://example.com/s{idx}.jpg",
        publish_status="published",
        is_18_plus=is_18_plus,
    )


def test_merge_featured_slots_smart_three_modes():
    """0 pinned -> auto; partial pinned -> hybrid without duplicates; 10 pinned -> pure manual."""
    from app.core.curation import merge_featured_slots

    auto_pool = [
        {"id": i, "is_series": False, "title": f"Auto {i}"}
        for i in range(1, 16)
    ]

    # Mode 1: 0 pinned -> pure Auto
    res_auto = merge_featured_slots({}, auto_pool, limit=10)
    assert len(res_auto) == 10
    assert [x["id"] for x in res_auto] == list(range(1, 11))
    assert all(x["slot_source"] == "auto" for x in res_auto)
    assert [x["slot_position"] for x in res_auto] == list(range(1, 11))

    # Mode 2: Partial pinned (1, 2, 3) including an item from auto_pool (#8) -> Hybrid, no duplicates
    pinned = {
        1: {"id": 8, "is_series": False, "title": "Auto 8"},
        2: {"id": 99, "is_series": True, "title": "Manual Series"},
        3: {"id": 2, "is_series": False, "title": "Auto 2"},
    }
    res_hybrid = merge_featured_slots(pinned, auto_pool, limit=10)
    assert len(res_hybrid) == 10
    assert [(x["slot_position"], x["id"], x["is_series"], x["slot_source"]) for x in res_hybrid[:3]] == [
        (1, 8, False, "manual"),
        (2, 99, True, "manual"),
        (3, 2, False, "manual"),
    ]
    # Auto slots must skip id=8 and id=2 (no duplicates)
    auto_ids = [x["id"] for x in res_hybrid[3:]]
    assert 8 not in auto_ids
    assert 2 not in auto_ids
    assert auto_ids == [1, 3, 4, 5, 6, 7, 9]
    assert all(x["slot_source"] == "auto" for x in res_hybrid[3:])

    # Mode 3: 10 pinned -> pure Manual
    full_pinned = {
        pos: {"id": 100 + pos, "is_series": False, "title": f"Man {pos}"}
        for pos in range(1, 11)
    }
    res_manual = merge_featured_slots(full_pinned, auto_pool, limit=10)
    assert len(res_manual) == 10
    assert all(x["slot_source"] == "manual" for x in res_manual)
    assert [x["id"] for x in res_manual] == [100 + p for p in range(1, 11)]


def test_category_matching_isolation():
    """Verify movie/series/anime/dorama/cartoon match website isolation rules."""
    from app.core.curation import item_matches_category

    plain_movie = {"is_series": False, "genres": "Action", "categories": [], "pages": []}
    plain_series = {"is_series": True, "genres": "Drama", "categories": [], "pages": []}
    anime = {"is_series": True, "genres": "Anime", "categories": [{"id": 2, "name": "Anime"}], "pages": [{"id": 1, "slug": "anime"}]}
    dorama = {"is_series": True, "genres": "Drama", "categories": [{"id": 40, "name": "Dorama"}], "pages": [{"id": 5, "slug": "dorama"}]}
    cartoon = {"is_series": False, "genres": "Animatsiya", "categories": [{"id": 22, "name": "Multfilm"}], "pages": [{"id": 8, "slug": "multfilm"}]}

    assert item_matches_category(plain_movie, "all")
    assert item_matches_category(plain_movie, "movie")
    assert not item_matches_category(plain_movie, "series")

    assert item_matches_category(plain_series, "series")
    assert not item_matches_category(plain_series, "movie")

    assert item_matches_category(anime, "anime")
    assert not item_matches_category(anime, "series")
    assert not item_matches_category(anime, "dorama")

    assert item_matches_category(dorama, "dorama")
    assert not item_matches_category(dorama, "series")

    assert item_matches_category(cartoon, "cartoon")
    assert not item_matches_category(cartoon, "movie")


@pytest.mark.asyncio
async def test_featured_crud_and_smart_merge_api(db_session: AsyncSession):
    """End-to-end API test: save partial pins, verify hybrid resolve, reject duplicates, clear to auto."""
    # Seed movies & series
    movies = [_make_movie(i, f"Featured Film {i}", rating=6.0 + i * 0.2, year=2020 + (i % 6), views=i * 10) for i in range(1, 13)]
    series = [_make_series(i, f"Featured Show {i}", rating=7.0 + i * 0.1, year=2023 + (i % 3), views=i * 5) for i in range(1, 5)]
    draft_movie = _make_movie(99, "Hidden Draft Film", rating=9.9, year=2026)
    draft_movie.publish_status = "draft"

    anime_page = PageModel(title="Anime", slug="anime", is_active=True)
    db_session.add(anime_page)
    await db_session.flush()
    anime_series = _make_series(50, "Naruto Test Anime", rating=9.1, year=2024, views=100)
    anime_series.pages.append(anime_page)

    db_session.add_all(movies + series + [draft_movie, anime_series])
    await db_session.commit()

    async def _override_db():
        yield db_session

    async def _override_admin():
        return {"sub": "admin", "role": "admin"}

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_current_admin] = _override_admin
    try:
        from app.core.cache import clear_memory_cache
        clear_memory_cache()
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # 1. Empty state -> pure smart auto for hero & top10 across categories
            r0 = await client.get("/api/v1/featured/resolved")
            assert r0.status_code == 200, r0.text
            data0 = r0.json()
            assert len(data0["hero"]["all"]) == 10
            assert all(x["slot_source"] == "auto" for x in data0["hero"]["all"])
            assert len(data0["top10"]["all"]) == 10
            assert all(x["slot_source"] == "auto" for x in data0["top10"]["all"])
            assert len(data0["top10"]["anime"]) >= 1
            assert data0["top10"]["anime"][0]["id"] == anime_series.id

            # 2. Save 2 manual hero slides (positions 1 and 3) -> remaining slots auto-filled without duplicates
            m1, s1 = movies[0], series[0]
            put_hero = await client.put(
                "/api/v1/featured/hero/all",
                json={
                    "items": [
                        {"position": 1, "media_type": "movie", "media_id": m1.id},
                        {"position": 3, "media_type": "series", "media_id": s1.id},
                    ]
                },
            )
            assert put_hero.status_code == 200, put_hero.text
            hero_items = put_hero.json()["items"]
            assert len(hero_items) == 10
            assert hero_items[0]["slot_position"] == 1
            assert hero_items[0]["id"] == m1.id
            assert hero_items[0]["is_series"] is False
            assert hero_items[0]["slot_source"] == "manual"
            assert hero_items[1]["slot_source"] == "auto"
            assert hero_items[2]["slot_position"] == 3
            assert hero_items[2]["id"] == s1.id
            assert hero_items[2]["is_series"] is True
            assert hero_items[2]["slot_source"] == "manual"
            # No duplicates anywhere
            keys = [(x["is_series"], x["id"]) for x in hero_items]
            assert len(keys) == len(set(keys))
            # Draft film must never leak into auto fill
            assert not any(x["title"] == "Hidden Draft Film" for x in hero_items)

            # 3. Duplicate media rejected (400)
            dup_resp = await client.put(
                "/api/v1/featured/top10/all",
                json={
                    "items": [
                        {"position": 1, "media_type": "movie", "media_id": m1.id},
                        {"position": 2, "media_type": "movie", "media_id": m1.id},
                    ]
                },
            )
            assert dup_resp.status_code == 400

            # 4. Duplicate position rejected (400)
            dup_pos = await client.put(
                "/api/v1/featured/top10/all",
                json={
                    "items": [
                        {"position": 1, "media_type": "movie", "media_id": movies[0].id},
                        {"position": 1, "media_type": "movie", "media_id": movies[1].id},
                    ]
                },
            )
            assert dup_pos.status_code == 400

            # 5. Unpublished/draft media rejected (400)
            draft_resp = await client.put(
                "/api/v1/featured/hero/all",
                json={"items": [{"position": 1, "media_type": "movie", "media_id": draft_movie.id}]},
            )
            assert draft_resp.status_code == 400

            # 6. Top 10 movie category isolated independently from hero/all
            put_top_movie = await client.put(
                "/api/v1/featured/top10/movie",
                json={"items": [{"position": 1, "media_type": "movie", "media_id": movies[2].id}]},
            )
            assert put_top_movie.status_code == 200
            tm_items = put_top_movie.json()["items"]
            assert tm_items[0]["id"] == movies[2].id
            assert tm_items[0]["slot_source"] == "manual"
            assert all(not x["is_series"] for x in tm_items)

            # 7. DB media search returns published movies & series and filters drafts
            srch = await client.get("/api/v1/featured/media-search?q=Featured")
            assert srch.status_code == 200, srch.text
            srch_items = srch.json()["items"]
            assert len(srch_items) > 0
            assert not any(x["title"] == "Hidden Draft Film" for x in srch_items)

            # 8. Delete clears pins and reverts smoothly to 100% auto
            del_resp = await client.delete("/api/v1/featured/hero/all")
            assert del_resp.status_code == 200
            remaining = (await db_session.execute(
                select(FeaturedSlotModel).where(
                    FeaturedSlotModel.section == "hero",
                    FeaturedSlotModel.category == "all",
                )
            )).scalars().all()
            assert remaining == []
            assert all(x["slot_source"] == "auto" for x in del_resp.json()["items"])
    finally:
        app.dependency_overrides.clear()
