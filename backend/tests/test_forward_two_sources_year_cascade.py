"""RED/GREEN tests for 2-source (asilmedia + anitoob) forward-only autopilot, strict 2026->2025 cascade, and zero-waste 30/30 @asilmediabot preflight."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


def test_forward_only_sources_limited_to_asilmedia_and_anitoob():
    from scraper import catalog_worker

    assert catalog_worker.FORWARD_ONLY_SOURCES == ("asilmedia", "anitoob")
    assert catalog_worker.NON_ANIME_SOURCES == ("asilmedia",)


@pytest.mark.asyncio
async def test_ingest_claim_next_prioritizes_reverse_year_countdown_and_highest_year():
    from app.application.ingest_service import IngestService
    from app.infrastructure.db.models.ingest_item import IngestItemModel
    from app.infrastructure.db.session import Base

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=[IngestItemModel.__table__]))
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with session_factory() as db:
        db.add_all([
            IngestItemModel(source="asilmedia", source_id="1", media_type="dorama", title="Old Dorama", year=2022, priority=25, status="queued"),
            IngestItemModel(source="asilmedia", source_id="2", media_type="movie", title="Film 2025", year=2025, priority=15, status="queued"),
            IngestItemModel(source="asilmedia", source_id="3", media_type="movie", title="Film 2026", year=2026, priority=10, status="queued"),
            IngestItemModel(source="asilmedia", source_id="4", media_type="movie", title="Focus MCU", year=2024, priority=70, status="queued"),
        ])
        await db.commit()

    order = []
    highest_years = []
    async with session_factory() as db:
        svc = IngestService(db)
        highest_years.append(await svc.get_highest_queued_year(source="asilmedia"))
        for i in range(4):
            row = await svc.claim_next(worker_id=f"w{i}", source="asilmedia", prefer_newest_year=True)
            order.append((row.title, row.year, row.priority))
            highest_years.append(await svc.get_highest_queued_year(source="asilmedia"))

    await engine.dispose()
    assert [t for t, _, _ in order] == ["Focus MCU", "Film 2026", "Film 2025", "Old Dorama"]
    assert highest_years == [2026, 2026, 2025, 2022, None]


@pytest.mark.asyncio
async def test_claim_forward_item_drains_2026_movies_before_2026_dorama_or_2022_multfilm():
    from app.infrastructure.db.models.ingest_item import IngestItemModel
    from app.infrastructure.db.session import Base
    from scraper import catalog_worker
    from scraper.queue_manager import QueueManager

    catalog_worker._SOURCE_COOLDOWN_UNTIL.clear()
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=[IngestItemModel.__table__]))
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with session_factory() as db:
        db.add_all([
            IngestItemModel(source="asilmedia", source_id="m22", media_type="multfilm", title="Multik 2022", year=2022, priority=0, status="queued"),
            IngestItemModel(source="asilmedia", source_id="d26", media_type="dorama", title="Dorama 2026", year=2026, priority=25, status="queued"),
            IngestItemModel(source="asilmedia", source_id="f25", media_type="movie", title="Film 2025", year=2025, priority=15, status="queued"),
            IngestItemModel(source="asilmedia", source_id="f26", media_type="movie", title="Film 2026", year=2026, priority=16, status="queued"),
        ])
        await db.commit()

    qm = QueueManager(session_factory=session_factory)
    claimed_titles = []
    media_order = ["multfilm", "dorama", "series", "movie", "anime"]
    for _ in range(4):
        it = await catalog_worker._claim_forward_item(qm, prefer_idx=0, media_order=media_order, allow_generic_fallback=True)
        claimed_titles.append(it.title if it else None)

    await engine.dispose()
    assert claimed_titles == ["Film 2026", "Dorama 2026", "Film 2025", "Multik 2022"]


@pytest.mark.asyncio
async def test_sync_inline_year_step_queries_only_asilmedia_and_skips_trash_titles(monkeypatch):
    from scraper import catalog_worker

    monkeypatch.setenv("TELEGRAM_API_ID", "12345")
    monkeypatch.setenv("TELEGRAM_API_HASH", "hash_ok")
    monkeypatch.setenv("CATALOG_TELEGRAM_STRING_SESSION", "cat_sess")

    fake_tg = AsyncMock()
    fake_tg.connect = AsyncMock()
    fake_tg.disconnect = AsyncMock()
    fake_tg.inline_query = AsyncMock(
        return_value=[
            SimpleNamespace(title="Qasoskorlar (Treyler) 2026", description="Treyler | 2026"),
            SimpleNamespace(title="Yangi Kino CAMRip", description="TS 2026"),
            SimpleNamespace(title="Yaxshi Film 2026", description="Badiiy film | 2026 | kodi: 19901"),
        ]
    )

    from scraper.duplicate_checker import DuplicateChecker

    real_dup = DuplicateChecker()
    real_dup._movies = []
    real_dup._series = []
    real_dup.refresh_cache = AsyncMock()

    added_items = []
    fake_qm = MagicMock()
    fake_qm.add_item_async = AsyncMock(side_effect=lambda it: added_items.append(it) or True)

    with (
        patch.object(catalog_worker, "_build_telethon_client", return_value=fake_tg),
        patch("scraper.duplicate_checker.DuplicateChecker", return_value=real_dup),
        patch("scraper.queue_manager.QueueManager", return_value=fake_qm),
    ):
        cnt = await catalog_worker._sync_inline_year_step(year=2026, limit=10)

    bots_queried = [c.args[0] for c in fake_tg.inline_query.call_args_list]
    assert bots_queried == ["asilmediabot"]
    assert cnt == 1
    assert [it.title for it in added_items] == ["Yaxshi Film 2026"]


@pytest.mark.asyncio
async def test_resolve_active_cascade_year_steps_down_only_when_2026_depleted():
    from app.infrastructure.db.models.ingest_item import IngestItemModel
    from app.infrastructure.db.session import Base
    from scraper import catalog_worker

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=[IngestItemModel.__table__]))
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with session_factory() as db:
        db.add(IngestItemModel(source="asilmedia", source_id="a25", media_type="movie", title="Film 2025", year=2025, status="queued"))
        await db.commit()

    yr_only_2025 = await catalog_worker.resolve_active_cascade_year(session_factory=session_factory)
    async with session_factory() as db:
        db.add(IngestItemModel(source="asilmedia", source_id="a26", media_type="movie", title="Film 2026", year=2026, status="queued"))
        await db.commit()

    yr_with_2026 = await catalog_worker.resolve_active_cascade_year(session_factory=session_factory)
    await engine.dispose()

    assert yr_only_2025 == 2025
    assert yr_with_2026 == 2026


@pytest.mark.asyncio
async def test_asilmedia_preflight_blocks_trash_missing_tmdb_and_duplicates_before_donor_bot():
    from scraper.queue_manager import QueueItem
    from scraper.telethon_moderator_pipeline import TelethonModeratorPipeline

    mock_client = AsyncMock()
    mock_dup = MagicMock()
    mock_dup.check = AsyncMock(return_value=SimpleNamespace(is_duplicate=False, match_type="none"))
    mock_qm = MagicMock()
    mock_qm.update_status = MagicMock()
    mock_qm.update_status_async = AsyncMock()

    pipeline = TelethonModeratorPipeline(client=mock_client, duplicate_checker=mock_dup, copy_only=True)

    # 1. Trash title -> rejected BEFORE contacting @asilmediabot
    trash_item = QueueItem(id="asilmedia_10", source="asilmedia", title="Yangi Film (CAMRip) 2026", year=2026, media_type="movie")
    with patch("scraper.telethon_moderator_pipeline.QueueManager", return_value=mock_qm):
        ok_trash = await pipeline.run_single_movie(trash_item, target_bot="asilmediabot")
    assert ok_trash is False
    mock_client.send_message.assert_not_awaited()
    assert mock_qm.update_status.call_args.args[1] == "rejected"

    # 2. Missing TMDb ID inside _fetch_asilmedia_video -> needs_review BEFORE clicking 720p/480p video button!
    card_msg = SimpleNamespace(
        id=55,
        text="Mavhum Kino (2026)",
        buttons=[[SimpleNamespace(text="📺 720p")]],
        file=None,
        click=AsyncMock(),
    )
    no_tmdb_item = QueueItem(id="asilmedia_11", source="asilmedia", title="Mavhum Kino", year=2026, media_type="movie")
    mock_client.send_message = AsyncMock(return_value=SimpleNamespace(id=50))
    with (
        patch("scraper.telethon_moderator_pipeline.poll_new_messages", new=AsyncMock(return_value=[card_msg])),
        patch("scraper.telethon_moderator_pipeline.QueueManager", return_value=mock_qm),
        patch("scraper.telethon_moderator_pipeline.enrich_movie_smart", new=AsyncMock(return_value={"title": "Mavhum Kino", "tmdb_id": None, "release_year": 2026})),
        patch.object(pipeline, "_fetch_video_with_quality_ladder", new=AsyncMock()) as mock_ladder,
    ):
        pipeline._current_fetch_item = no_tmdb_item
        vid = await pipeline._fetch_asilmedia_video("11", year=2026)
    assert vid is None
    mock_ladder.assert_not_awaited()
    assert mock_qm.update_status.call_args.args[1] == "needs_review"

    # 3. TMDb duplicate resolved in preflight -> already_exists BEFORE clicking 720p/480p video button!
    dup_mock = MagicMock()
    dup_mock.check = AsyncMock(
        return_value=SimpleNamespace(is_duplicate=True, match_type="tmdb", matched_type="movie", matched_title="Real Title", matched_id=501, matched_code="501", reason="tmdb_match")
    )
    pipeline2 = TelethonModeratorPipeline(client=mock_client, duplicate_checker=dup_mock, copy_only=True)
    dup_item = QueueItem(id="asilmedia_12", source="asilmedia", title="Boshqa Nom", year=2026, media_type="movie")
    with (
        patch("scraper.telethon_moderator_pipeline.poll_new_messages", new=AsyncMock(return_value=[card_msg])),
        patch("scraper.telethon_moderator_pipeline.QueueManager", return_value=mock_qm),
        patch(
            "scraper.telethon_moderator_pipeline.enrich_movie_smart",
            new=AsyncMock(return_value={"title": "Real Title", "original_title": "Real Title", "tmdb_id": 999888, "release_year": 2026, "tmdb_content_type": "movie", "poster_url": "https://img/p.jpg"}),
        ),
        patch.object(pipeline2, "_fetch_video_with_quality_ladder", new=AsyncMock()) as mock_ladder2,
    ):
        pipeline2._current_fetch_item = dup_item
        vid2 = await pipeline2._fetch_asilmedia_video("12", year=2026)
    assert vid2 is None
    mock_ladder2.assert_not_awaited()
    assert mock_qm.update_status.call_args.args[1] == "already_exists"


@pytest.mark.asyncio
async def test_get_highest_queued_year_ignores_bogus_future_years():
    from app.application.ingest_service import IngestService
    from app.infrastructure.db.models.ingest_item import IngestItemModel
    from app.infrastructure.db.session import Base

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=[IngestItemModel.__table__]))
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with session_factory() as db:
        db.add_all([
            IngestItemModel(source="asilmedia", source_id="18914", media_type="movie", title="yil Gongkong", year=2046, priority=0, status="queued"),
            IngestItemModel(source="asilmedia", source_id="18859", media_type="movie", title="Real 2026", year=2026, priority=0, status="queued"),
        ])
        await db.commit()

    async with session_factory() as db:
        svc = IngestService(db)
        highest = await svc.get_highest_queued_year(source="asilmedia")

    await engine.dispose()
    assert highest == 2026
