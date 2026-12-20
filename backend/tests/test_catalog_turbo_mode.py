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
    monkeypatch.setenv("CATALOG_FOCUS_MIN_PRIORITY", "0")
    monkeypatch.setenv("RENDER_CATALOG_DAILY_LIMIT", "5")
    catalog_worker._SOURCE_COOLDOWN_UNTIL.clear()

    async with session_factory() as db:
        as_ready = IngestItemModel(
            source="asilmedia",
            source_id="as_ready_1",
            media_type="movie",
            title="Ready Asilmedia",
            status="queued",
            priority=50,
            updated_at=datetime.now(timezone.utc),
        )
        db.add(as_ready)
        await db.flush()

        # asilmedia ready -> smart turbo ON
        assert await catalog_worker.is_catalog_turbo_active(db=db) is True

        # Finish ready item while flood-cooled asilmedia remains -> auto-reverts OFF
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
        as_ready.status = "published"
        as_ready.updated_at = datetime.now(timezone.utc)
        await db.flush()
        assert await catalog_worker.is_catalog_turbo_active(db=db) is False

        # Reset cooldown and add ready item, then hit daily limit -> stays OFF
        catalog_worker._SOURCE_COOLDOWN_UNTIL.clear()
        db.add(
            IngestItemModel(
                source="asilmedia",
                source_id="as_ready_2",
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


@pytest.mark.asyncio
async def test_focus_min_priority_filters_claim_and_pauses_heavy_ai_until_complete(monkeypatch):
    from app.application.ingest_service import IngestService
    from app.infrastructure.db.models.ingest_item import IngestItemModel
    from app.infrastructure.db.session import Base
    from scraper import catalog_worker

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=[IngestItemModel.__table__]))
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    monkeypatch.setenv("RENDER_CATALOG_ENABLED", "true")
    monkeypatch.setenv("CATALOG_FOCUS_MIN_PRIORITY", "60")
    monkeypatch.delenv("CATALOG_PAUSE_HEAVY_WORK", raising=False)

    async with session_factory() as db:
        low_item = IngestItemModel(source="uzmovi", source_id="uz_low", media_type="movie", title="Noise", status="queued", priority=20)
        focus_cooled = IngestItemModel(
            source="asilmedia",
            source_id="as_dyuna",
            media_type="movie",
            title="Dyuna 1",
            status="queued",
            priority=97,
            reason="Bot flood limiti (1200 daqiqa kutilishi talab etiladi)",
            updated_at=datetime.now(timezone.utc),
        )
        db.add_all([low_item, focus_cooled])
        await db.flush()

        # Low-priority uzmovi ignored when min_priority=60
        claimed_none = await IngestService(db).claim_next(worker_id="w1", source="uzmovi", min_priority=60)
        assert claimed_none is None

        # Even though asilmedia is cooled, heavy SMM/Poster stays paused while priority>=60 remains
        assert await catalog_worker.is_heavy_ai_paused(db=db) is True

        # Add high-priority item -> claimed
        focus_ready = IngestItemModel(source="uzmovi", source_id="uz_mcu", media_type="movie", title="MCU", status="queued", priority=70)
        db.add(focus_ready)
        await db.flush()
        claimed_ok = await IngestService(db).claim_next(worker_id="w1", source="uzmovi", min_priority=60)
        assert claimed_ok is not None and claimed_ok.source_id == "uz_mcu"

        # Mark all >=60 items done -> heavy AI auto-resumes!
        focus_cooled.status = "published"
        focus_ready.status = "published"
        await db.flush()
        assert await catalog_worker.is_heavy_ai_paused(db=db) is False

    await engine.dispose()


@pytest.mark.asyncio
async def test_run_catalog_worker_tick_skips_site_refresh_when_focus_only(monkeypatch):
    from scraper import catalog_worker

    monkeypatch.setenv("RENDER_CATALOG_ENABLED", "true")
    monkeypatch.setenv("CATALOG_FOCUS_MIN_PRIORITY", "60")
    monkeypatch.setenv("CATALOG_TELEGRAM_STRING_SESSION", "cat_sess")
    monkeypatch.setenv("SMM_TELEGRAM_STRING_SESSION", "smm_sess")
    monkeypatch.setenv("TELEGRAM_API_ID", "12345")
    monkeypatch.setenv("TELEGRAM_API_HASH", "hash_xyz")

    fake_qm = MagicMock()
    fake_qm.recover_stale_in_progress_async = AsyncMock(return_value=0)
    fake_qm.claim_next_async = AsyncMock(return_value=None)

    with (
        patch.object(catalog_worker, "_count_today_forward_published", new=AsyncMock(return_value=0)),
        patch.object(catalog_worker, "_hydrate_source_cooldowns_from_db", new=AsyncMock()),
        patch.object(catalog_worker, "_count_published_by_media_type", new=AsyncMock(return_value={})),
        patch.object(catalog_worker, "_refresh_forward_queues_if_empty", new=AsyncMock()) as mock_refresh,
        patch.object(catalog_worker, "QueueManager", return_value=fake_qm),
    ):
        res = await catalog_worker.run_catalog_worker_tick(session_factory=MagicMock())

    assert res["skipped"] == "empty_queue"
    mock_refresh.assert_not_awaited()
    assert fake_qm.claim_next_async.await_args.kwargs.get("min_priority") == 60


@pytest.mark.asyncio
async def test_claim_forward_item_ignores_media_type_buckets_when_focus_lock_active():
    from scraper import catalog_worker

    catalog_worker._SOURCE_COOLDOWN_UNTIL.clear()
    calls = []

    async def _fake_claim(worker_id="render_forward", source=None, media_type=None, min_priority=0):
        calls.append((source, media_type, min_priority))
        # Return Dyuna 1 (movie, prio=97) only when media_type is None (strict priority DESC across all types)
        if source == "asilmedia" and media_type is None:
            return MagicMock(id="as_dyuna", source="asilmedia", media_type="movie", priority=97)
        if source == "asilmedia" and media_type == "multfilm":
            return MagicMock(id="as_ice_age_6", source="asilmedia", media_type="multfilm", priority=70)
        return None

    fake_qm = MagicMock(claim_next_async=AsyncMock(side_effect=_fake_claim))
    item = await catalog_worker._claim_forward_item(
        fake_qm,
        prefer_idx=1,
        media_order=["multfilm", "dorama", "series", "movie", "anime"],
        allow_generic_fallback=False,
        min_priority=60,
    )
    assert item is not None and item.id == "as_dyuna"
    assert all(mt is None for _, mt, _ in calls)


@pytest.mark.asyncio
async def test_movie_repo_links_winter_vibe_without_timeline_event_desc():
    from app.domain.movies.entities import Movie
    from app.infrastructure.db.models.collection import CollectionItemModel, CollectionModel
    from app.infrastructure.db.repositories.movie_repo import MovieRepositoryImpl
    from app.infrastructure.db.session import Base
    from sqlalchemy import select

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with session_factory() as db:
        db.add(CollectionModel(id=17, name="Qish", slug="winter-vibe", is_franchise=False, is_active=True, sort_order=8))
        await db.flush()
        repo = MovieRepositoryImpl(db)
        saved = await repo.create(
            Movie(
                title="Grinch",
                original_title="The Grinch",
                tmdb_id=360920,
                release_year=2018,
                code="M975",
                short_code="5043",
                publish_status="published",
            )
        )
        ci = (await db.execute(select(CollectionItemModel).where(CollectionItemModel.movie_id == saved.id))).scalar_one_or_none()
        assert ci is not None and ci.collection_id == 17

    await engine.dispose()


def test_canon_explicit_tmdb_id_score_helper_matches_winter_vibe_titles():
    from scraper.smart_enricher import is_canon_explicit_tmdb_match

    assert is_canon_explicit_tmdb_match(516729, "Paddington Peruda") is True
    assert is_canon_explicit_tmdb_match(346648, "Paddington 2") is True
    assert is_canon_explicit_tmdb_match(516729, "Dyuna 2") is False


def test_catalog_focus_min_priority_defaults_to_zero_when_unset(monkeypatch):
    from scraper.catalog_worker import get_catalog_focus_min_priority

    monkeypatch.delenv("CATALOG_FOCUS_MIN_PRIORITY", raising=False)
    assert get_catalog_focus_min_priority() == 0


@pytest.mark.asyncio
async def test_queue_manager_update_status_async_queued_to_published():
    from app.infrastructure.db.models.ingest_item import IngestItemModel
    from app.infrastructure.db.session import Base
    from scraper.queue_manager import QueueManager

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=[IngestItemModel.__table__]))
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with session_factory() as db:
        db.add(IngestItemModel(source="asilmedia", source_id="999111", media_type="movie", title="Svc Test", status="queued"))
        await db.commit()

    qm = QueueManager(session_factory=session_factory)
    updated = await qm.update_status_async("asilmedia_999111", "published")
    await engine.dispose()

    assert updated is not None
    assert updated.status == "completed"
