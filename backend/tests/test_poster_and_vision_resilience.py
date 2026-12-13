"""Regression tests for Slice 1: malformed poster URLs, Vision hang/OOM bounds, and run_item timeout recovery."""

import asyncio
import os
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scraper"))


def test_build_telegram_poster_url_strips_duplicate_scheme(monkeypatch):
    from app.api.v1.posters import build_telegram_poster_url

    monkeypatch.setenv("PUBLIC_API_BASE_URL", "https:https://kinochi-project-alpha.onrender.com/")
    url = build_telegram_poster_url("AgAC_TEST_1234567890123456")
    assert url == "https://kinochi-project-alpha.onrender.com/api/v1/posters/tg/AgAC_TEST_1234567890123456"


def test_posters_tg_route_rate_limit_allows_catalog_bursts():
    with open("backend/app/api/v1/posters.py", encoding="utf-8") as f:
        src = f.read()
    assert '@limiter.limit("300/minute")' not in src
    assert '@limiter.limit("1500/minute")' in src


@pytest.mark.asyncio
async def test_verify_autopilot_media_vision_reuses_pre_extracted_frames_and_rejects_mismatch():
    from scraper.autopilot_vision_gate import verify_autopilot_media_vision

    mock_client = MagicMock()
    mock_verifier = MagicMock()
    mock_verifier.extract_frames_from_message = AsyncMock(side_effect=AssertionError("Should not re-extract!"))
    mock_verifier.verify_content = AsyncMock(side_effect=AssertionError("Should not re-call Vision!"))
    mock_msg = MagicMock()
    mock_msg.media = MagicMock()

    ok, err = await verify_autopilot_media_vision(
        client=mock_client,
        verifier=mock_verifier,
        storage_msg=mock_msg,
        title="Leo",
        kind="movie",
        pre_extracted_frames=["b64_frame_1"],
        pre_verified_result={
            "is_match": False,
            "confidence": "HIGH",
            "detected_title": "Totally Different Film",
            "detected_season": None,
            "detected_episode": None,
            "reason": "Mismatch",
        },
    )
    assert ok is False
    assert "Totally Different Film" in (err or "")


@pytest.mark.asyncio
async def test_extract_frames_from_message_times_out_cleanly_when_download_stalls():
    from scraper.video_verifier import VideoVerifier

    verifier = VideoVerifier(api_key="dummy")

    class _HungClient:
        async def iter_download(self, *args, **kwargs):
            await asyncio.sleep(5)
            yield b"never"

    msg = MagicMock()
    msg.media = MagicMock()
    msg.media.document = MagicMock(mime_type="video/mp4", size=100_000_000)

    with patch("scraper.video_verifier._DOWNLOAD_TIMEOUT_SEC", 0.05):
        frames = await verifier.extract_frames_from_message(_HungClient(), msg, num_frames=3, chunk_size_mb=12)
    assert frames == []


@pytest.mark.asyncio
async def test_run_item_timeout_releases_item_back_to_queued():
    from scraper.queue_manager import QueueItem
    from scraper.telethon_moderator_pipeline import TelethonModeratorPipeline

    pipe = TelethonModeratorPipeline.__new__(TelethonModeratorPipeline)
    item = QueueItem(id="asilmedia_18147", source="asilmedia", title="Leo", media_type="movie")

    async def _slow_inner(*args, **kwargs):
        await asyncio.sleep(5)
        return True

    pipe._run_item_inner = _slow_inner
    mock_qm = MagicMock()
    mock_qm.update_status_async = AsyncMock()

    with (
        patch("scraper.telethon_moderator_pipeline.QueueManager", return_value=mock_qm),
        patch("scraper.telethon_moderator_pipeline.asyncio.wait_for", side_effect=asyncio.TimeoutError()),
    ):
        ok = await pipe.run_item(item)

    assert ok is False
    mock_qm.update_status_async.assert_awaited_once()
    call_args = mock_qm.update_status_async.call_args
    assert call_args.args[0] == "asilmedia_18147"
    assert call_args.args[1] == "queued"


@pytest.mark.asyncio
async def test_verify_autopilot_media_vision_does_not_deadlock_inside_render_media_lock():
    from app.core.quota_budget import get_render_media_lock
    from scraper.autopilot_vision_gate import verify_autopilot_media_vision

    mock_client = MagicMock()
    mock_verifier = MagicMock()
    mock_verifier.extract_frames_from_message = AsyncMock(return_value=["frame_1"])
    mock_verifier.verify_content = AsyncMock(
        return_value={
            "is_match": True,
            "confidence": "HIGH",
            "detected_title": "Leo",
            "detected_season": None,
            "detected_episode": None,
            "reason": "Matched",
        }
    )
    mock_msg = MagicMock()
    mock_msg.media = MagicMock()

    with patch("app.core.quota_budget.check_and_consume_budget", new=AsyncMock(return_value=(True, 100))):
        async with get_render_media_lock():
            ok, err = await asyncio.wait_for(
                verify_autopilot_media_vision(
                    client=mock_client,
                    verifier=mock_verifier,
                    storage_msg=mock_msg,
                    title="Leo",
                    kind="movie",
                ),
                timeout=1.0,
            )
    assert ok is True
    assert err is None

