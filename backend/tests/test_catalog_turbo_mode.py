"""Regression tests for Smart Catalog Turbo Mode."""
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


@pytest.mark.asyncio
async def test_smart_turbo_active_when_non_anime_ready_and_auto_reverts(monkeypatch):
    from app.infrastructure.db.models.ingest_item import IngestItemModel
    from app.infrastructure.db.session import Base
    from scraper import catalog_worker

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=[IngestItemModel.__table__]))
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    monkeypatch.setenv("RENDER_CATALOG_ENABLED", "true")
    monkeypatch.setenv("CATALOG_TURBO_MODE", "auto")
    monkeypatch.setenv("RENDER_CATALOG_DAILY_LIMIT", "5")
    catalog_worker._SOURCE_COOLDOWN_UNTIL.clear()

    async with session_factory() as db:
        db.add(
            IngestItemModel(
                source="asilmedia",
                source_id="as_flood_1",
                media_type="movie",
                title="Flood Item",
                status="queued",
                reason="Bot flood limiti (1200 daqiqa kutilishi talab etiladi)",
                updated_at=datetime.now(timezone.utc),
            )
        )
        uz_item = IngestItemModel(
            source="uzmovi",
            source_id="uz_ready_1",
            media_type="movie",
            title="Ready Uzmovi",
            status="queued",
            priority=50,
            updated_at=datetime.now(timezone.utc),
        )
        db.add(uz_item)
        await db.flush()

        # uzmovi ready, asilmedia cooled -> smart turbo ON
        assert await catalog_worker.is_catalog_turbo_active(db=db) is True

        # Finish the uzmovi item (only cooled asilmedia remains) -> auto-reverts OFF
        uz_item.status = "published"
        uz_item.updated_at = datetime.now(timezone.utc)
        await db.flush()
        assert await catalog_worker.is_catalog_turbo_active(db=db) is False

        # Re-add queued uzmovi item but hit daily limit -> stays OFF
        db.add(
            IngestItemModel(
                source="uzmovi",
                source_id="uz_ready_2",
                media_type="movie",
                title="Blocked By Cap",
                status="queued",
                updated_at=datetime.now(timezone.utc),
            )
        )
        monkeypatch.setenv("RENDER_CATALOG_DAILY_LIMIT", "1")
        await db.flush()
        assert await catalog_worker.is_catalog_turbo_active(db=db) is False

        # Explicit kill-switch always OFF even if queue ready
        monkeypatch.setenv("RENDER_CATALOG_DAILY_LIMIT", "50")
        monkeypatch.setenv("CATALOG_TURBO_MODE", "off")
        assert await catalog_worker.is_catalog_turbo_active(db=db) is False

    await engine.dispose()


def test_next_tick_sleep_seconds_uses_turbo_interval_and_respects_flood():
    from scraper.catalog_worker import next_tick_sleep_seconds

    assert next_tick_sleep_seconds({"processed": 1, "published": 1, "turbo": True}, interval=300, retry_delay=60) == 60
    assert next_tick_sleep_seconds({"processed": 1, "published": 1}, interval=300, retry_delay=60) == 300
    assert (
        next_tick_sleep_seconds(
            {"processed": 1, "published": 0, "flood_wait": True, "global_flood": True, "flood_sleep_sec": 1920, "turbo": True},
            interval=300,
            retry_delay=60,
        )
        == 300
    )


@pytest.mark.asyncio
async def test_localize_media_poster_safe_defers_during_turbo_and_runs_when_off():
    from scraper import telethon_moderator_pipeline as pipe

    with (
        patch("scraper.catalog_worker.is_catalog_turbo_active", new=AsyncMock(return_value=True)),
        patch("app.api.v1.posters.run_poster_localization_task", new=AsyncMock()) as mock_loc,
        patch("app.api.v1.posters.should_localize_poster", return_value=True),
    ):
        res_skip = await pipe.localize_media_poster_safe("movie", 123, tmdb_id=456, poster_url="https://image.tmdb.org/t/p/w500/a.jpg")

    assert res_skip is None
    mock_loc.assert_not_awaited()

    with (
        patch("scraper.catalog_worker.is_catalog_turbo_active", new=AsyncMock(return_value=False)),
        patch("app.api.v1.posters.run_poster_localization_task", new=AsyncMock(return_value="/posters/tg/ok")) as mock_loc_on,
        patch("app.api.v1.posters.should_localize_poster", return_value=True),
    ):
        res_run = await pipe.localize_media_poster_safe("movie", 123, tmdb_id=456, poster_url="https://image.tmdb.org/t/p/w500/a.jpg")

    assert res_run == "/posters/tg/ok"
    mock_loc_on.assert_awaited_once()


@pytest.mark.asyncio
async def test_smm_worker_pauses_ffmpeg_generation_and_backfill_during_turbo_but_publishes_scheduled():
    from app.infrastructure.db.models.smm import SmmClipJobModel, SmmSettingsModel
    from app.infrastructure.db.session import Base
    from scraper import smm_worker

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(
            lambda c: Base.metadata.create_all(c, tables=[SmmSettingsModel.__table__, SmmClipJobModel.__table__])
        )
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with session_factory() as db:
        db.add(
            SmmSettingsModel(
                id=1,
                mode="FULL_AUTO",
                clip_duration_sec=40,
                daily_limit=3,
                schedule_hours=[f"{h:02d}" for h in range(24)],
                enabled_platforms=["telegram"],
                auto_pick_from_catalog=True,
                copyright_shield=True,
            )
        )
        db.add(SmmClipJobModel(movie_code="5001", title="Pending Cut", status="generating", clip_mode="scene"))
        db.add(SmmClipJobModel(movie_code="5002", title="Ready To Post", status="scheduled", clip_mode="scene"))
        await db.flush()

        with (
            patch("scraper.catalog_worker.is_catalog_turbo_active", new=AsyncMock(return_value=True)),
            patch.object(smm_worker, "process_generating_job", new=AsyncMock()) as mock_gen,
            patch.object(smm_worker, "auto_pick_catalog_movie", new=AsyncMock()) as mock_pick,
            patch.object(smm_worker, "process_publish_job", new=AsyncMock()) as mock_pub,
            patch("app.api.v1.posters.backfill_one_unlocalized_poster", new=AsyncMock()) as mock_bf,
            patch("app.core.channel_announcer.flush_due_channel_announcements", new=AsyncMock(return_value=1)) as mock_ann,
        ):
            res = await smm_worker.run_smm_worker_tick(
                db, tg_client=MagicMock(), storage_chat_id=-100999, base_public_url="https://example.com"
            )

    assert res == {"generated": 0, "published": 1}
    mock_gen.assert_not_awaited()
    mock_pick.assert_not_awaited()
    mock_bf.assert_not_awaited()
    mock_pub.assert_awaited_once()
    mock_ann.assert_awaited_once()
    await engine.dispose()
