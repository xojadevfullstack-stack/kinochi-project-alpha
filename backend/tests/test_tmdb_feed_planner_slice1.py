"""TDD tests for Unified Autopilot Slice 1: seed feed columns, TMDb feed planner, and worker timer."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.seed_candidate import SeedCandidateModel
from app.infrastructure.db.models.series import SeriesModel
from app.infrastructure.external.tmdb_client import tmdb_client


def test_seed_candidate_model_has_slice1_feed_columns():
    cols = set(SeedCandidateModel.__table__.columns.keys())
    assert "source_feed" in cols
    assert "next_retry_at" in cols
    assert "discovery_meta" in cols


@pytest.mark.asyncio
async def test_harvest_tmdb_feeds_collects_upcoming_future_and_preserves_status(setup_test_db, engine):
    from scraper.tmdb_feed_planner import TMDB_DISCOVERY_FEEDS, harvest_tmdb_feeds

    assert {"trending_day", "trending_week", "now_playing", "tv_on_the_air", "upcoming", "top_rated", "popular"}.issubset(
        set(TMDB_DISCOVERY_FEEDS)
    )

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as db:
        await db.execute(text("DELETE FROM seed_candidates"))
        await db.execute(text("DELETE FROM movies WHERE tmdb_id = 9001"))
        await db.execute(text("DELETE FROM series WHERE tmdb_id = 9002"))
        db.add(MovieModel(title="Already Exists", tmdb_id=9001, code="9001", publish_status="published"))
        db.add(SeriesModel(title="Existing Show", tmdb_id=9002, publish_status="published"))
        db.add(
            SeedCandidateModel(
                kind="movie",
                tmdb_id=9003,
                title_en="Queued Movie",
                status="queued",
                source_feed="popular",
                discovery_meta={"feeds": ["popular"]},
            )
        )
        await db.commit()

    future_date = (datetime.now(timezone.utc) + timedelta(days=45)).strftime("%Y-%m-%d")

    async def _fake_get_feed(category: str = "trending_week", page: int = 1):
        if category == "upcoming":
            return {
                "results": [
                    # Future release MUST be kept (leak discovery policy)
                    {"id": 9101, "title": "Future Blockbuster", "original_title": "Future Blockbuster", "release_date": future_date, "vote_average": 0.0, "vote_count": 0, "popularity": 99.0},
                    # Adult MUST be skipped
                    {"id": 9102, "title": "Adult Title", "adult": True, "release_date": future_date},
                    # Already in movies DB MUST be skipped
                    {"id": 9001, "title": "Already Exists", "release_date": "2024-01-01"},
                ]
            }
        if category == "trending_day":
            return {
                "results": [
                    # Already queued seed MUST preserve status='queued' and append feed
                    {"id": 9003, "media_type": "movie", "title": "Queued Movie", "original_title": "Queued Movie", "release_date": "2025-05-01", "popularity": 80.0},
                    # Existing series MUST be skipped
                    {"id": 9002, "media_type": "tv", "name": "Existing Show", "first_air_date": "2023-01-01"},
                ]
            }
        if category == "tv_on_the_air":
            return {
                "results": [
                    {"id": 9201, "name": "On Air Series", "original_name": "On Air Series", "first_air_date": "2026-12-01", "original_language": "ja", "genre_ids": [16], "popularity": 120.0},
                ]
            }
        return {"results": []}

    with (
        patch.object(tmdb_client, "get_feed", side_effect=_fake_get_feed),
        patch.object(tmdb_client, "list_top_rated", AsyncMock(return_value={"results": []})),
        patch.object(tmdb_client, "list_popular", AsyncMock(return_value={"results": []})),
    ):
        stats = await harvest_tmdb_feeds(session_factory=session_factory, pages_per_feed=1)

    assert stats["added"] == 2
    assert stats["skipped_adult"] == 1
    assert stats["skipped_existing"] == 2

    async with session_factory() as db:
        future_row = (await db.execute(select(SeedCandidateModel).where(SeedCandidateModel.tmdb_id == 9101))).scalar_one()
        assert future_row.source_feed == "upcoming"
        assert future_row.discovery_meta["release_date"] == future_date
        assert "upcoming" in future_row.discovery_meta["feeds"]

        air_row = (await db.execute(select(SeedCandidateModel).where(SeedCandidateModel.tmdb_id == 9201))).scalar_one()
        assert air_row.kind == "tv"
        assert air_row.is_anime is True
        assert air_row.source_feed == "tv_on_the_air"

        queued_row = (await db.execute(select(SeedCandidateModel).where(SeedCandidateModel.tmdb_id == 9003))).scalar_one()
        assert queued_row.status == "queued"
        assert set(queued_row.discovery_meta["feeds"]) == {"popular", "trending_day"}


@pytest.mark.asyncio
async def test_mark_candidate_retry_cooldown_sets_next_retry_at(setup_test_db, engine):
    from scraper.tmdb_feed_planner import mark_candidate_retry_cooldown

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as db:
        await db.execute(text("DELETE FROM seed_candidates"))
        cand = SeedCandidateModel(kind="movie", tmdb_id=9301, title_en="Missing Film", status="new", attempts=0)
        db.add(cand)
        await db.commit()
        await db.refresh(cand)
        cand_id = cand.id

    before = datetime.now(timezone.utc)
    async with session_factory() as db:
        await mark_candidate_retry_cooldown(db, cand_id, days=7, reason="uz_ru_en_not_found")
        await db.commit()

    async with session_factory() as db:
        row = (await db.execute(select(SeedCandidateModel).where(SeedCandidateModel.id == cand_id))).scalar_one()
        assert row.status == "not_found"
        assert row.attempts == 1
        assert row.next_retry_at is not None
        nxt = row.next_retry_at if row.next_retry_at.tzinfo else row.next_retry_at.replace(tzinfo=timezone.utc)
        assert nxt >= before + timedelta(days=6, hours=23)
        assert row.discovery_meta.get("last_reason") == "uz_ru_en_not_found"


@pytest.mark.asyncio
async def test_run_worker_cycle_step_triggers_discovery_timer_independently(monkeypatch):
    from scraper import catalog_worker

    monkeypatch.setenv("RENDER_CATALOG_ENABLED", "true")
    monkeypatch.setenv("UNIFIED_DISCOVERY_ENABLED", "true")
    monkeypatch.setenv("DISCOVERY_INTERVAL_SEC", "1800")

    state = {
        "tick_idx": 0,
        "consecutive_failures": 0,
        "next_catalog_at": 9999.0,  # catalog is in long flood cooldown
        "next_donor_auto_at": 9999.0,
        "next_discovery_at": 0.0,
    }
    mock_discovery = AsyncMock(return_value={"added": 3, "updated": 1})
    mock_cat = AsyncMock(return_value={"processed": 0})
    with (
        patch.object(catalog_worker, "run_catalog_worker_tick", mock_cat),
        patch("scraper.tmdb_feed_planner.run_discovery_planner_tick", mock_discovery),
        patch("scraper.telegram_channel_parser.process_donor_channel_requests", new=AsyncMock(return_value=0)),
        patch("scraper.telegram_channel_parser.is_render_donor_auto_enabled", return_value=False),
    ):
        sleep_for = await catalog_worker.run_worker_cycle_step(state, now_mono=100.0)

    mock_cat.assert_not_awaited()
    mock_discovery.assert_awaited_once()
    assert state["next_discovery_at"] == 1900.0
    assert sleep_for <= 20.0


@pytest.mark.asyncio
async def test_harvest_tmdb_feeds_skips_news_soap_talk_tv_genres(setup_test_db, engine):
    from scraper.tmdb_feed_planner import harvest_tmdb_feeds

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as db:
        await db.execute(text("DELETE FROM seed_candidates"))
        await db.commit()

    async def _fake_popular(kind: str = "movie", page: int = 1):
        if kind != "tv":
            return {"results": []}
        return {
            "results": [
                {"id": 9401, "name": "Daily News", "original_name": "Daily News", "genre_ids": [10763], "first_air_date": "2020-01-01"},
                {"id": 9402, "name": "Long Soap", "original_name": "Long Soap", "genre_ids": [18, 10766], "first_air_date": "1990-01-01"},
                {"id": 9403, "name": "Late Talk", "original_name": "Late Talk", "genre_ids": [35, 10767], "first_air_date": "2014-01-01"},
                {"id": 9404, "name": "Real Drama", "original_name": "Real Drama", "genre_ids": [18, 9648], "first_air_date": "2025-01-01"},
            ]
        }

    with (
        patch.object(tmdb_client, "get_feed", AsyncMock(return_value={"results": []})),
        patch.object(tmdb_client, "list_top_rated", AsyncMock(return_value={"results": []})),
        patch.object(tmdb_client, "list_popular", side_effect=_fake_popular),
    ):
        stats = await harvest_tmdb_feeds(session_factory=session_factory, feeds=("popular",), pages_per_feed=1)

    assert stats["added"] == 1
    assert stats["skipped_noise"] == 3
    async with session_factory() as db:
        ids = [r.tmdb_id for r in (await db.execute(select(SeedCandidateModel))).scalars().all()]
    assert ids == [9404]
