"""RED/GREEN tests for automatic TMDb extension enrichment on create and background backfill."""
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import SeriesModel
from app.infrastructure.db.session import Base


@pytest.mark.asyncio
async def test_auto_enrich_backfill_populates_movies_and_series_and_skips_attempted():
    from app.core.tmdb_auto_enrich import clear_attempted_cache, run_auto_enrich_backfill_tick

    clear_attempted_cache()
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            m1 = MovieModel(title="Duna", code="D1", short_code="3101", tmdb_id=438631, release_year=2021, search_aliases="Dune", publish_status="published")
            m_empty = MovieModel(title="Obscure", code="OB1", short_code="3102", tmdb_id=999991, release_year=2022, publish_status="published")
            s1 = SeriesModel(title="Bleach", tmdb_id=30984, release_year=2004, publish_status="published")
            session.add_all([m1, m_empty, s1])
            await session.commit()

        async def _fake_img(tid: int, ctype: str = "movie"):
            if tid == 999991:
                return {"logo_url": None, "backdrop_url": None}
            return {"logo_url": f"https://img/{tid}.png", "backdrop_url": f"https://img/{tid}_bg.jpg"}

        async def _fake_cert(tid: int, ctype: str = "movie"):
            if tid == 999991:
                return {"age_rating": None, "theatrical_release_date": None, "digital_release_date": None}
            return {"age_rating": "12+", "theatrical_release_date": "2021-10-22", "digital_release_date": "2021-12-03"}

        async def _fake_alts(tid: int, ctype: str = "movie"):
            return [] if tid == 999991 else ["Alt Title"]

        async def _fake_ext(tid: int, ctype: str = "movie"):
            return {"imdb_id": None if tid == 999991 else f"tt{tid}"}

        with patch("app.core.tmdb_auto_enrich.tmdb_client.get_images_meta", new=AsyncMock(side_effect=_fake_img)), \
             patch("app.core.tmdb_auto_enrich.tmdb_client.get_certification_and_releases", new=AsyncMock(side_effect=_fake_cert)), \
             patch("app.core.tmdb_auto_enrich.tmdb_client.get_alternative_titles", new=AsyncMock(side_effect=_fake_alts)), \
             patch("app.core.tmdb_auto_enrich.tmdb_client.get_external_ids", new=AsyncMock(side_effect=_fake_ext)), \
             patch("app.core.tmdb_auto_enrich.tmdb_client.get_details", new=AsyncMock(return_value=None)), \
             patch("app.core.tmdb_auto_enrich.search_youtube_trailer", new=AsyncMock(return_value=None)), \
             patch("app.core.tmdb_auto_enrich.delete_cache_pattern", new=AsyncMock()):
            res1 = await run_auto_enrich_backfill_tick(session_maker, batch_per_type=10)
            assert res1["movies_updated"] == 1
            assert res1["series_updated"] == 1
            # Second tick must NOT re-process m_empty (999991) or already enriched items!
            res2 = await run_auto_enrich_backfill_tick(session_maker, batch_per_type=10)
            assert res2["movies_checked"] == 0
            assert res2["series_checked"] == 0

        async with session_maker() as session:
            dm = (await session.execute(select(MovieModel).where(MovieModel.tmdb_id == 438631))).scalar_one()
            assert dm.logo_url == "https://img/438631.png"
            assert dm.age_rating == "12+"
            assert dm.imdb_id == "tt438631"
            assert "Alt Title" in (dm.search_aliases or "")
            ds = (await session.execute(select(SeriesModel).where(SeriesModel.tmdb_id == 30984))).scalar_one()
            assert ds.logo_url == "https://img/30984.png"
            assert ds.imdb_id == "tt30984"
    finally:
        clear_attempted_cache()
        await engine.dispose()


@pytest.mark.asyncio
async def test_auto_enrich_backfill_fills_missing_trailer_genres_and_categories():
    from app.core.tmdb_auto_enrich import clear_attempted_cache, run_auto_enrich_backfill_tick
    from app.infrastructure.db.models.category import CategoryModel
    from sqlalchemy.orm import selectinload

    clear_attempted_cache()
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            c_act = CategoryModel(name="Jangari", slug="jangari")
            c_dra = CategoryModel(name="Drama", slug="drama")
            session.add_all([c_act, c_dra])
            await session.flush()
            m = MovieModel(
                title="O'rgimchak odam",
                code="SP1",
                short_code="3201",
                tmdb_id=557,
                release_year=2002,
                logo_url="https://img/already.png",
                age_rating="12+",
                imdb_id="tt0145487",
                publish_status="published",
            )
            s = SeriesModel(
                title="Test Serial",
                tmdb_id=12345,
                release_year=2023,
                logo_url="https://img/s.png",
                age_rating="16+",
                imdb_id="tt12345",
                publish_status="published",
            )
            session.add_all([m, s])
            await session.commit()

        async def _fake_details(tid: int, kind: str = "movie", content_type: str | None = None):
            return {
                "title_en": "Spider-Man" if tid == 557 else "Test Series",
                "original_title": "Spider-Man" if tid == 557 else "Test Series",
                "genres_raw": ["Action", "Drama"],
                "trailer_url": "https://www.youtube.com/watch?v=abc12345678" if tid == 557 else None,
            }

        with (
            patch("app.core.tmdb_auto_enrich.tmdb_client.get_images_meta", new=AsyncMock(return_value={})),
            patch("app.core.tmdb_auto_enrich.tmdb_client.get_certification_and_releases", new=AsyncMock(return_value={})),
            patch("app.core.tmdb_auto_enrich.tmdb_client.get_alternative_titles", new=AsyncMock(return_value=[])),
            patch("app.core.tmdb_auto_enrich.tmdb_client.get_external_ids", new=AsyncMock(return_value={})),
            patch("app.core.tmdb_auto_enrich.tmdb_client.get_details", new=AsyncMock(side_effect=_fake_details)),
            patch("app.core.tmdb_auto_enrich.search_youtube_trailer", new=AsyncMock(return_value="https://www.youtube.com/watch?v=ser99999999")),
            patch("app.core.tmdb_auto_enrich.delete_cache_pattern", new=AsyncMock()),
        ):
            res = await run_auto_enrich_backfill_tick(session_maker, batch_per_type=10)
            assert res["movies_updated"] == 1
            assert res["series_updated"] == 1

        async with session_maker() as session:
            dm = (await session.execute(select(MovieModel).options(selectinload(MovieModel.categories)).where(MovieModel.tmdb_id == 557))).scalar_one()
            assert dm.trailer_url == "https://www.youtube.com/watch?v=abc12345678"
            assert dm.genres == "Jangari, Drama"
            assert sorted(c.name for c in dm.categories) == ["Drama", "Jangari"]
            ds = (await session.execute(select(SeriesModel).options(selectinload(SeriesModel.categories)).where(SeriesModel.tmdb_id == 12345))).scalar_one()
            assert ds.trailer_url == "https://www.youtube.com/watch?v=ser99999999"
            assert sorted(c.name for c in ds.categories) == ["Drama", "Jangari"]
    finally:
        clear_attempted_cache()
        await engine.dispose()
