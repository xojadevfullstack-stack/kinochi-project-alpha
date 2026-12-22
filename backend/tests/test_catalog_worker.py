from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.mark.asyncio
async def test_copy_only_aborts_before_fast_download_on_copy_error(tmp_path):
    from scraper.telethon_moderator_pipeline import TelethonModeratorPipeline

    mock_client = AsyncMock()
    mock_client.get_input_entity = AsyncMock(return_value=-100123456)
    mock_client.send_file = AsyncMock(side_effect=RuntimeError("CHAT_FORWARDS_RESTRICTED"))

    pipeline = TelethonModeratorPipeline(
        client=mock_client,
        duplicate_checker=MagicMock(),
        copy_only=True,
    )
    video_msg = MagicMock(id=99, file=MagicMock(size=50 * 1024 * 1024), media=MagicMock(document=MagicMock()))

    with patch("scraper.telethon_moderator_pipeline.fast_download", new=AsyncMock()) as mock_fast_dl:
        res = await pipeline._upload_video_to_chat(video_msg, -100123456, reply_to=None, caption="Test")

    assert res is None
    assert mock_client.send_file.await_count >= 1
    mock_fast_dl.assert_not_awaited()


@pytest.mark.asyncio
async def test_run_catalog_worker_tick_respects_daily_cap_sources_and_session_guard(monkeypatch):
    from scraper import catalog_worker

    assert set(catalog_worker.FORWARD_ONLY_SOURCES) == {"asilmedia", "anitoob"}

    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("AUTO_CONTENT_ENABLED", "true")
    monkeypatch.setenv("SCRAPER_ENABLED", "true")
    monkeypatch.setenv("RENDER_CATALOG_DAILY_LIMIT", "4")
    monkeypatch.setenv("TELEGRAM_API_ID", "12345")
    monkeypatch.setenv("TELEGRAM_API_HASH", "hash123")
    monkeypatch.delenv("CATALOG_TELEGRAM_STRING_SESSION", raising=False)
    monkeypatch.setenv("TELEGRAM_STRING_SESSION", "same_sess")
    monkeypatch.setenv("SMM_TELEGRAM_STRING_SESSION", "same_sess")

    # 1. Collision with SMM session refuses cleanly
    res_coll = await catalog_worker.run_catalog_worker_tick()
    assert res_coll["skipped"] == "session_collision"

    # 2. Separate session + daily cap reached skips cleanly without connecting Telethon
    monkeypatch.setenv("TELEGRAM_STRING_SESSION", "cat_sess")
    monkeypatch.setenv("SMM_TELEGRAM_STRING_SESSION", "smm_sess")
    with patch.object(catalog_worker, "_count_today_forward_published", new=AsyncMock(return_value=4)):
        res_cap = await catalog_worker.run_catalog_worker_tick()
    assert res_cap["skipped"] == "daily_limit"

    # 3. Under cap -> claims asilmedia item, runs copy_only=True, disconnects client
    fake_item = MagicMock(id="asilmedia_555", source="asilmedia", title="Test Kino")
    fake_qm = MagicMock()
    fake_qm.recover_stale_in_progress_async = AsyncMock(return_value=0)
    fake_qm.claim_next_async = AsyncMock(return_value=fake_item)

    fake_tg = AsyncMock()
    fake_tg.connect = AsyncMock()
    fake_tg.is_user_authorized = AsyncMock(return_value=True)
    fake_tg.disconnect = AsyncMock()

    fake_pipeline = MagicMock()
    fake_pipeline.run_item = AsyncMock(return_value=True)

    with (
        patch.object(catalog_worker, "_count_today_forward_published", new=AsyncMock(return_value=1)),
        patch.object(catalog_worker, "QueueManager", return_value=fake_qm),
        patch.object(catalog_worker, "_build_telethon_client", return_value=fake_tg),
        patch.object(catalog_worker, "TelethonModeratorPipeline", return_value=fake_pipeline) as mock_cls,
        patch("scraper.catalog_worker.DuplicateChecker") as mock_dup,
    ):
        mock_dup.return_value.refresh_cache = AsyncMock()
        res_ok = await catalog_worker.run_catalog_worker_tick()

    assert res_ok["processed"] == 1
    assert res_ok["source"] == "asilmedia"
    assert mock_cls.call_args.kwargs["copy_only"] is True
    fake_tg.disconnect.assert_awaited_once()

    monkeypatch.setenv("RENDER_CATALOG_ENABLED", "true")
    state = catalog_worker.get_catalog_worker_state()
    assert state["enabled"] is True
    assert state["has_catalog_session"] is True
    assert state["session_collision"] is False
    assert state["has_api_creds"] is True


def test_telethon_pipeline_type_hints_resolve_without_py314_deferral():
    import typing
    import scraper.telethon_moderator_pipeline as mod

    hints = typing.get_type_hints(mod.verify_season_episode_consistency)
    assert "return" in hints


def test_next_tick_sleep_seconds_retries_quickly_when_unpublished():
    from scraper.catalog_worker import next_tick_sleep_seconds

    assert next_tick_sleep_seconds({"processed": 1, "published": 0}, interval=3600, retry_delay=60) == 60
    assert next_tick_sleep_seconds({"processed": 1, "published": 1}, interval=3600, retry_delay=60) == 3600
    assert next_tick_sleep_seconds({"processed": 0, "skipped": "daily_limit"}, interval=3600, retry_delay=60) == 3600


def test_supabase_pooler_engine_caps_connections_below_session_limit():
    from app.infrastructure.db.session import get_engine_kwargs

    supa_kwargs = get_engine_kwargs("postgresql+asyncpg://u:p@aws-1-eu-west-1.pooler.supabase.com:5432/postgres")
    assert supa_kwargs["pool_size"] <= 5
    assert supa_kwargs["max_overflow"] <= 5


@pytest.mark.asyncio
async def test_refresh_forward_queues_advances_past_already_seen_page_1():
    from scraper.catalog_worker import _refresh_forward_queues_if_empty

    fake_qm = MagicMock()
    fake_qm.add_items_batch_async = AsyncMock(side_effect=[0, 0, 0, 5, 0, 0])
    fake_parser = AsyncMock(return_value=[MagicMock()])
    fake_anitoob = AsyncMock(return_value=[MagicMock()])

    with (
        patch("scraper.site_parser.parse_uzmovi_page_async", new=fake_parser),
        patch("scraper.site_parser.parse_asilmedia_page_async", new=fake_parser),
        patch("scraper.anitoob_parser.parse_anitoob_page_async", new=fake_anitoob),
    ):
        added = await _refresh_forward_queues_if_empty(fake_qm)

    assert added == 5
    assert fake_qm.add_items_batch_async.await_count >= 4
    fake_anitoob.assert_awaited()


def test_next_tick_sleep_seconds_backs_off_on_flood_wait_and_failure_streak():
    from scraper.catalog_worker import next_tick_sleep_seconds

    assert next_tick_sleep_seconds(
        {"processed": 1, "published": 0, "flood_wait": True, "flood_sleep_sec": 1920},
        interval=3600,
        retry_delay=60,
    ) == 1920
    assert next_tick_sleep_seconds(
        {"processed": 1, "published": 0},
        interval=3600,
        retry_delay=60,
        consecutive_failures=4,
    ) == 600


@pytest.mark.asyncio
async def test_run_catalog_worker_tick_requeues_item_on_bot_flood_limit(monkeypatch):
    from scraper import catalog_worker

    monkeypatch.setenv("RENDER_CATALOG_ENABLED", "true")
    monkeypatch.setenv("CATALOG_TELEGRAM_STRING_SESSION", "cat_sess_1")
    monkeypatch.setenv("SMM_TELEGRAM_STRING_SESSION", "smm_sess_2")
    monkeypatch.setenv("TELEGRAM_API_ID", "12345")
    monkeypatch.setenv("TELEGRAM_API_HASH", "hash_xyz")

    fake_item = MagicMock(id="asilmedia_3905", source="asilmedia", title="Sahroda yolg'iz")
    flood_refreshed = MagicMock(id="asilmedia_3905", error_message="Bot flood limiti (30 daqiqa kutilishi talab etiladi)", reason=None)
    fake_qm = MagicMock()
    fake_qm.recover_stale_in_progress_async = AsyncMock(return_value=0)
    fake_qm.claim_next_async = AsyncMock(return_value=fake_item)
    fake_qm.get_item_async = AsyncMock(return_value=flood_refreshed)
    fake_qm.update_status_async = AsyncMock(return_value=fake_item)

    fake_tg = MagicMock()
    fake_tg.connect = AsyncMock()
    fake_tg.disconnect = AsyncMock()
    fake_tg.is_user_authorized = AsyncMock(return_value=True)

    fake_pipeline = MagicMock()
    fake_pipeline.run_item = AsyncMock(return_value=False)

    with (
        patch.object(catalog_worker, "_count_today_forward_published", new=AsyncMock(return_value=0)),
        patch.object(catalog_worker, "QueueManager", return_value=fake_qm),
        patch.object(catalog_worker, "_build_telethon_client", return_value=fake_tg),
        patch.object(catalog_worker, "DuplicateChecker", return_value=MagicMock(refresh_cache=AsyncMock())),
        patch.object(catalog_worker, "TelethonModeratorPipeline", return_value=fake_pipeline),
    ):
        res = await catalog_worker.run_catalog_worker_tick(session_factory=MagicMock())

    assert res["flood_wait"] is True
    assert res["flood_sleep_sec"] >= 1800
    fake_qm.update_status_async.assert_awaited_once()
    assert fake_qm.update_status_async.await_args.args[:2] == ("asilmedia_3905", "queued")


@pytest.mark.asyncio
async def test_run_catalog_worker_tick_supports_anitoob_forward_only(monkeypatch):
    from scraper import catalog_worker

    monkeypatch.setenv("RENDER_CATALOG_ENABLED", "true")
    monkeypatch.setenv("CATALOG_TELEGRAM_STRING_SESSION", "cat_sess_1")
    monkeypatch.setenv("SMM_TELEGRAM_STRING_SESSION", "smm_sess_2")
    monkeypatch.setenv("TELEGRAM_API_ID", "12345")
    monkeypatch.setenv("TELEGRAM_API_HASH", "hash_xyz")

    fake_item = MagicMock(id="anitoob_42", source="anitoob", title="Naruto")
    fake_qm = MagicMock()
    fake_qm.recover_stale_in_progress_async = AsyncMock(return_value=0)
    fake_qm.claim_next_async = AsyncMock(return_value=fake_item)

    fake_tg = MagicMock()
    fake_tg.connect = AsyncMock()
    fake_tg.disconnect = AsyncMock()
    fake_tg.is_user_authorized = AsyncMock(return_value=True)

    fake_pipeline = MagicMock()
    fake_pipeline.run_item = AsyncMock(return_value=True)

    with (
        patch.object(catalog_worker, "_count_today_forward_published", new=AsyncMock(return_value=0)),
        patch.object(catalog_worker, "QueueManager", return_value=fake_qm),
        patch.object(catalog_worker, "_build_telethon_client", return_value=fake_tg),
        patch.object(catalog_worker, "DuplicateChecker", return_value=MagicMock(refresh_cache=AsyncMock())),
        patch.object(catalog_worker, "TelethonModeratorPipeline", return_value=fake_pipeline) as mock_cls,
    ):
        res = await catalog_worker.run_catalog_worker_tick(session_factory=MagicMock(), prefer_idx=2)

    assert res["processed"] == 1
    assert res["published"] == 1
    assert res["source"] == "anitoob"
    assert mock_cls.call_args.kwargs["copy_only"] is True


@pytest.mark.asyncio
async def test_per_source_flood_skips_cooled_source_and_switches_quickly():
    from scraper import catalog_worker

    catalog_worker._SOURCE_COOLDOWN_UNTIL.clear()
    # Suppose asilmedia hits 30-min donor bot flood while uzmovi & anitoob remain ready
    res = {"processed": 1, "published": 0, "flood_wait": True, "flood_sleep_sec": 1800, "source": "asilmedia"}
    sleep_sec = catalog_worker.next_tick_sleep_seconds(res, interval=300, retry_delay=60)
    assert sleep_sec == 60

    claimed_sources = []
    async def _fake_claim(worker_id="render_forward", source=None):
        claimed_sources.append(source)
        return MagicMock(id=f"{source}_1", source=source) if source == "anitoob" else None

    fake_qm = MagicMock(claim_next_async=AsyncMock(side_effect=_fake_claim))
    item = await catalog_worker._claim_forward_item(fake_qm, prefer_idx=1)  # prefer_idx=1 is asilmedia
    assert "asilmedia" not in claimed_sources
    assert item is not None and item.source == "anitoob"
    catalog_worker._SOURCE_COOLDOWN_UNTIL.clear()


def test_all_sources_in_cooldown_sleeps_until_earliest_recovery():
    import time
    from scraper import catalog_worker

    catalog_worker._SOURCE_COOLDOWN_UNTIL.clear()
    now = time.monotonic()
    for src in catalog_worker.FORWARD_ONLY_SOURCES:
        catalog_worker._SOURCE_COOLDOWN_UNTIL[src] = now + 1200
    sleep_sec = catalog_worker.next_tick_sleep_seconds(
        {"processed": 1, "published": 0, "flood_wait": True, "flood_sleep_sec": 1200, "source": "asilmedia"},
        interval=1800,
        retry_delay=60,
    )
    assert sleep_sec >= 1100
    assert catalog_worker.DEFAULT_CATALOG_INTERVAL_SEC == 300
    catalog_worker._SOURCE_COOLDOWN_UNTIL.clear()


def test_compute_media_type_priority_orders_highest_deficit_first():
    from scraper.catalog_worker import compute_media_type_priority

    # Simulate live imbalance: anime ~44% (target 10%), dorama/multfilm ~2.5% (target 15%)
    counts = {"movie": 80, "series": 25, "dorama": 5, "multfilm": 5, "anime": 90}
    order = compute_media_type_priority(counts)

    # Underrepresented categories come before movie/anime; overrepresented anime is last
    assert order[-1] == "anime"
    assert set(order[:2]) == {"dorama", "multfilm"}
    assert order.index("series") < order.index("anime")


@pytest.mark.asyncio
async def test_claim_forward_item_prioritizes_deficit_media_types_before_anime():
    from scraper import catalog_worker

    catalog_worker._SOURCE_COOLDOWN_UNTIL.clear()
    calls = []

    async def _fake_claim(worker_id="render_forward", source=None, media_type=None):
        calls.append((source, media_type))
        if source == "asilmedia" and media_type == "series":
            return MagicMock(id="asilmedia_77", source="asilmedia", media_type="series")
        return None

    fake_qm = MagicMock(claim_next_async=AsyncMock(side_effect=_fake_claim))
    order = ["multfilm", "dorama", "series", "movie", "anime"]
    item = await catalog_worker._claim_forward_item(fake_qm, prefer_idx=0, media_order=order)

    assert item is not None and item.source == "asilmedia"
    # Before matching asilmedia/series, only multfilm, dorama, and series on non-anime sources were tried — zero anitoob/anime calls!
    assert all(src != "anitoob" and mt != "anime" for src, mt in calls)
    assert [mt for _, mt in calls[:2]] == ["multfilm", "dorama"]


@pytest.mark.asyncio
async def test_refresh_forward_queues_if_empty_scans_series_dorama_and_multfilm_categories(monkeypatch):
    from scraper.catalog_worker import _refresh_forward_queues_if_empty

    monkeypatch.setenv("UZMOVI_SITE_SCAN_ENABLED", "true")

    seen_uzmovi_urls = []
    seen_asil_urls = []

    async def _fake_uzmovi(_session, url, **_kw):
        seen_uzmovi_urls.append(url)
        return []

    async def _fake_asil(_session, url, **_kw):
        seen_asil_urls.append(url)
        return []

    fake_qm = MagicMock()
    fake_qm.add_items_batch_async = AsyncMock(return_value=2)

    with (
        patch("scraper.site_parser.parse_uzmovi_page_async", new=_fake_uzmovi),
        patch("scraper.site_parser.parse_asilmedia_page_async", new=_fake_asil),
        patch("scraper.anitoob_parser.parse_anitoob_page_async", new=AsyncMock(return_value=[MagicMock()])),
    ):
        await _refresh_forward_queues_if_empty(fake_qm)

    uz_joined = " ".join(seen_uzmovi_urls)
    as_joined = " ".join(seen_asil_urls)
    for token in ("tarjima-kinolarri", "serialar", "drama", "multfilmlari"):
        assert token in uz_joined
    for token in ("tarjima_kinolar", "serial", "multfilmlar_multiklar"):
        assert token in as_joined


@pytest.mark.asyncio
async def test_donor_channels_and_requests_run_independently_of_asilmedia_flood_wait(monkeypatch):
    from scraper import catalog_worker

    monkeypatch.setenv("RENDER_CATALOG_ENABLED", "true")
    monkeypatch.setenv("RENDER_DONOR_AUTO_ENABLED", "true")
    monkeypatch.setenv("DONOR_AUTO_INTERVAL_SEC", "120")
    monkeypatch.setenv("DONOR_REQUEST_POLL_SEC", "20")

    tick_calls = []
    req_calls = []
    donor_calls = []

    async def _fake_catalog_tick(**kwargs):
        tick_calls.append(kwargs)
        return {
            "processed": 1,
            "published": 0,
            "flood_wait": True,
            "flood_sleep_sec": 79260,
            "source": "asilmedia",
        }

    async def _fake_reqs():
        req_calls.append(1)
        return 1

    async def _fake_donor_auto(**kwargs):
        donor_calls.append(kwargs)
        return {"channels": 1, "forwarded": 1}

    import time

    catalog_worker._SOURCE_COOLDOWN_UNTIL.clear()
    catalog_worker._SOURCE_COOLDOWN_UNTIL["anitoob"] = time.monotonic() + 79260
    state = {"tick_idx": 0, "consecutive_failures": 0, "next_catalog_at": 0.0, "next_donor_auto_at": 0.0}
    with (
        patch.object(catalog_worker, "_sync_inline_year_step", new=AsyncMock(return_value=0)),
        patch.object(catalog_worker, "run_catalog_worker_tick", new=_fake_catalog_tick),
        patch("scraper.telegram_channel_parser.process_donor_channel_requests", new=_fake_reqs),
        patch("scraper.telegram_channel_parser.run_donor_channels_tick", new=_fake_donor_auto),
    ):
        # Cycle 1 at t=1000: catalog hits 1321-min flood wait, donor request & donor auto both run, sleep stays <= 20s!
        sleep1 = await catalog_worker.run_worker_cycle_step(state, now_mono=1000.0)
        assert len(tick_calls) == 1
        assert len(req_calls) == 1
        assert len(donor_calls) == 1
        assert sleep1 <= 20.0
        assert state["next_catalog_at"] >= 1000.0 + 300.0

        # Cycle 2 at t=1125 (125s later, well inside catalog flood wait): catalog skipped, donor request & auto STILL run!
        sleep2 = await catalog_worker.run_worker_cycle_step(state, now_mono=1125.0)
        assert len(tick_calls) == 1  # Still respecting asilmedia flood cooldown
        assert len(req_calls) == 2
        assert len(donor_calls) == 2
        assert sleep2 <= 20.0



