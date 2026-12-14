"""TDD tests for Slice 1: @asilmediabot 720p->lower ladder, DB flood cooldown, @UzmovieTV_Bot tg_inline, and anime guard."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def test_extract_quality_ladder_prefers_720p_and_lower_or_falls_back_when_absent():
    from scraper.telethon_moderator_pipeline import extract_quality_ladder

    btn_1080 = SimpleNamespace(text="🔥 1080p", data=b"q_1080")
    btn_720 = SimpleNamespace(text="✨ 720p", data=b"q_720")
    btn_480 = SimpleNamespace(text="📺 480p", data=b"q_480")
    btn_360 = SimpleNamespace(text="📱 360p", data=b"q_360")

    # 1. With 720p present, prefer <=720 descending and omit >720 so 1080p never burns extra quota
    ladder = extract_quality_ladder([[btn_1080, btn_720, btn_480, btn_360]], prefer_max_rank=720)
    assert [x["label"] for x in ladder] == ["720p", "480p", "360p"]

    # 2. Without 720p, pick lower qualities (480p -> 360p), still omitting 1080p
    ladder_no_720 = extract_quality_ladder([[btn_1080, btn_480, btn_360]], prefer_max_rank=720)
    assert [x["label"] for x in ladder_no_720] == ["480p", "360p"]

    # 3. Only >720p exists -> lowest of >720p first (1080p before 4K)
    btn_4k = SimpleNamespace(text="🎬 4K", data=b"q_2160")
    ladder_only_high = extract_quality_ladder([[btn_4k, btn_1080]], prefer_max_rank=720)
    assert [x["label"] for x in ladder_only_high] == ["1080p", "4K"]


@pytest.mark.asyncio
async def test_asilmediabot_quality_ladder_clicks_720p_once_and_skips_oversized_buttons(monkeypatch):
    from scraper.telethon_moderator_pipeline import TelethonModeratorPipeline

    pipeline = object.__new__(TelethonModeratorPipeline)
    pipeline.client = AsyncMock()
    pipeline.client.iter_messages = MagicMock(return_value=AsyncMock(__aiter__=lambda s: s, __anext__=AsyncMock(side_effect=StopAsyncIteration)))
    pipeline.safe_click = AsyncMock(return_value=(True, 0))
    pipeline.handle_sponsor_lock = AsyncMock(return_value=None)

    card_msg = MagicMock(
        id=100,
        buttons=[[
            SimpleNamespace(text="🔥 1080p", data=b"1080"),
            SimpleNamespace(text="✨ 720p", data=b"720"),
            SimpleNamespace(text="📺 480p", data=b"480"),
        ]],
    )
    video_720 = MagicMock(
        id=101,
        file=MagicMock(name="Dovud 720p.mp4", size=950 * 1024 * 1024),
        video=MagicMock(),
        text="",
        buttons=None,
    )

    with (
        patch("scraper.telethon_moderator_pipeline.poll_new_messages", new=AsyncMock(return_value=[video_720])),
        patch("scraper.telethon_moderator_pipeline.asyncio.sleep", new=AsyncMock()),
    ):
        vm, q_label = await pipeline._fetch_video_with_quality_ladder(card_msg, "asilmediabot")

    assert vm is video_720
    assert q_label == "720p"
    pipeline.safe_click.assert_awaited_once_with(card_msg, 0, 1)

    # Size pre-filter: 720P · 2.4 GB skipped without clicking; 480P · 800 MB clicked directly
    pipeline.safe_click.reset_mock()
    sized_card = MagicMock(
        id=200,
        buttons=[[
            SimpleNamespace(text="✨ 720P · 2.4 GB", data=b"720"),
            SimpleNamespace(text="📺 480P · 800 MB", data=b"480"),
        ]],
    )
    video_480 = MagicMock(
        id=201,
        file=MagicMock(name="Film 480p.mp4", size=800 * 1024 * 1024),
        video=MagicMock(),
        text="",
        buttons=None,
    )
    with (
        patch("scraper.telethon_moderator_pipeline.poll_new_messages", new=AsyncMock(return_value=[video_480])),
        patch("scraper.telethon_moderator_pipeline.asyncio.sleep", new=AsyncMock()),
    ):
        vm2, q_label2 = await pipeline._fetch_video_with_quality_ladder(sized_card, "asilmediabot")

    assert vm2 is video_480
    assert q_label2 == "480p"
    pipeline.safe_click.assert_awaited_once_with(sized_card, 0, 1)


@pytest.mark.asyncio
async def test_fetch_video_allows_uzmovi_tg_inline_and_preserves_m3_guard(monkeypatch):
    from scraper.queue_manager import QueueItem
    from scraper.telethon_moderator_pipeline import TelethonModeratorPipeline

    monkeypatch.setenv("UZMOVI_BOT_CODE_VERIFIED", "true")
    pipeline = object.__new__(TelethonModeratorPipeline)
    pipeline.client = AsyncMock()
    pipeline.handle_sponsor_lock = AsyncMock(return_value=None)

    fake_vid = MagicMock(id=501, file=MagicMock(name="Dunyodan.mp4", size=700 * 1024 * 1024), video=MagicMock())
    inline_res = MagicMock(title="Dunyodan uzilgan", description="2023 • 6.8 • Drama")
    inline_res.click = AsyncMock(return_value=fake_vid)
    pipeline.client.inline_query = AsyncMock(return_value=[inline_res])

    tg_item = QueueItem(
        id="uzmovi_inline_2023_7aa781476a",
        source_id="uzmovi_inline_2023_7aa781476a",
        source="uzmovi",
        title="Dunyodan uzilgan",
        year=2023,
        media_type="movie",
        url="tg_inline://UzmovieTV_Bot/uzmovi_inline_2023_7aa781476a",
    )
    got = await pipeline._fetch_video(tg_item, target_bot="UzmovieTV_Bot")
    assert got is fake_vid
    pipeline.client.inline_query.assert_awaited()


@pytest.mark.asyncio
async def test_db_cooldown_hydration_and_anime_over_cap_guard(monkeypatch):
    from scraper import catalog_worker

    catalog_worker._SOURCE_COOLDOWN_UNTIL.clear()
    recent_flood_row = SimpleNamespace(
        source="asilmedia",
        reason="Bot flood limiti (1201 daqiqa kutilishi talab etiladi)",
        updated_at=datetime.now(timezone.utc) - timedelta(minutes=60),
    )
    fake_res = MagicMock()
    fake_res.scalars.return_value.all.return_value = [recent_flood_row]
    fake_db = MagicMock()
    fake_db.execute = AsyncMock(return_value=fake_res)
    fake_cm = MagicMock()
    fake_cm.__aenter__ = AsyncMock(return_value=fake_db)
    fake_cm.__aexit__ = AsyncMock(return_value=None)
    fake_factory = MagicMock(return_value=fake_cm)

    await catalog_worker._hydrate_source_cooldowns_from_db(fake_factory)
    assert catalog_worker._SOURCE_COOLDOWN_UNTIL.get("asilmedia", 0.0) > 0

    # Anime over cap (113/243 = 46.5% > 15%): tick must block anitoob fallback
    monkeypatch.setenv("RENDER_CATALOG_ENABLED", "true")
    monkeypatch.setenv("TELEGRAM_API_ID", "12345")
    monkeypatch.setenv("TELEGRAM_API_HASH", "hash_ok")
    monkeypatch.setenv("CATALOG_TELEGRAM_STRING_SESSION", "cat_sess")
    monkeypatch.delenv("SMM_TELEGRAM_STRING_SESSION", raising=False)

    claimed_kwargs = []

    async def _fake_claim_forward(qm, **kwargs):
        claimed_kwargs.append(kwargs)
        return None

    fake_qm = MagicMock()
    fake_qm.recover_stale_in_progress_async = AsyncMock(return_value=0)
    with (
        patch.object(catalog_worker, "_count_today_forward_published", new=AsyncMock(return_value=0)),
        patch.object(catalog_worker, "_hydrate_source_cooldowns_from_db", new=AsyncMock()),
        patch.object(catalog_worker, "_count_published_by_media_type", new=AsyncMock(return_value={"movie": 80, "series": 33, "dorama": 5, "multfilm": 12, "anime": 113})),
        patch.object(catalog_worker, "_refresh_forward_queues_if_empty", new=AsyncMock(return_value=0)),
        patch.object(catalog_worker, "_claim_forward_item", side_effect=_fake_claim_forward),
        patch.object(catalog_worker, "QueueManager", return_value=fake_qm),
    ):
        res = await catalog_worker.run_catalog_worker_tick(session_factory=fake_factory)

    assert res["skipped"] == "empty_queue"
    assert len(claimed_kwargs) == 2
    assert claimed_kwargs[1].get("allow_anime_source") is False
    catalog_worker._SOURCE_COOLDOWN_UNTIL.clear()
