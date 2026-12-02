"""TDD tests for Free-Tier Quota Budgeter, Render Media Lock, and Vision Gate hardening."""

from unittest.mock import AsyncMock, MagicMock, patch
import pytest


@pytest.mark.asyncio
async def test_quota_budget_enforces_daily_cap_and_reserves_buffer(monkeypatch):
    from app.core.quota_budget import check_and_consume_budget, reset_budget_memory

    reset_budget_memory()
    monkeypatch.setenv("QUOTA_CLOUDFLARE_NEURONS_DAILY", "1000")

    with patch("app.core.quota_budget.get_cache", new=AsyncMock(return_value=None)), \
         patch("app.core.quota_budget.set_cache", new=AsyncMock()):
        ok1, rem1 = await check_and_consume_budget("cloudflare_neurons", units=400)
        ok2, rem2 = await check_and_consume_budget("cloudflare_neurons", units=400)
        ok3, rem3 = await check_and_consume_budget("cloudflare_neurons", units=400)

    assert ok1 is True and rem1 == 600
    assert ok2 is True and rem2 == 200
    assert ok3 is False and rem3 == 200
    reset_budget_memory()


def test_render_media_lock_returns_singleton_asyncio_lock():
    from app.core.quota_budget import get_render_media_lock

    lock_a = get_render_media_lock()
    lock_b = get_render_media_lock()
    assert lock_a is lock_b


@pytest.mark.asyncio
async def test_verify_autopilot_media_vision_rejects_episode_mismatch_even_when_title_matches():
    from scraper.autopilot_vision_gate import verify_autopilot_media_vision

    mock_client = MagicMock()
    mock_verifier = MagicMock()
    mock_verifier.extract_frames_from_message = AsyncMock(return_value=["frame1_b64"])
    mock_verifier.verify_content = AsyncMock(return_value={
        "is_match": True,
        "confidence": "HIGH",
        "detected_title": "Bleach",
        "detected_season": 13,
        "detected_episode": 270,
        "reason": "Ulquiorra Segunda Etapa vs Hollow Ichigo fight (Episode 270-271)",
    })
    mock_msg = MagicMock()
    mock_msg.media = MagicMock()

    ok, err = await verify_autopilot_media_vision(
        client=mock_client,
        verifier=mock_verifier,
        storage_msg=mock_msg,
        title="Bleach",
        kind="series",
        season_number=1,
        episode_number=149,
    )
    assert ok is False
    assert "270" in (err or "")


@pytest.mark.asyncio
async def test_verify_autopilot_media_vision_fails_closed_on_api_exhaustion():
    from scraper.autopilot_vision_gate import verify_autopilot_media_vision

    mock_client = MagicMock()
    mock_verifier = MagicMock()
    mock_verifier.extract_frames_from_message = AsyncMock(return_value=["frame1_b64"])
    mock_verifier.verify_content = AsyncMock(return_value={
        "is_match": False,
        "confidence": "ERROR",
        "detected_title": "",
        "detected_season": None,
        "detected_episode": None,
        "reason": "All Gemini vision models exhausted or unavailable",
    })
    mock_msg = MagicMock()
    mock_msg.media = MagicMock()

    ok, err = await verify_autopilot_media_vision(
        client=mock_client,
        verifier=mock_verifier,
        storage_msg=mock_msg,
        title="Bleach",
        kind="series",
        season_number=1,
        episode_number=149,
    )
    assert ok is False
    assert "vision_unavailable" in (err or "")


@pytest.mark.asyncio
async def test_video_verifier_falls_back_to_gemma4_when_lite_models_429_503(monkeypatch):
    from app.core.gemini_keys import clear_gemini_cooldowns
    from scraper.video_verifier import VideoVerifier

    clear_gemini_cooldowns()
    monkeypatch.setenv("GEMINI_API_KEY", "single-key")
    monkeypatch.delenv("GEMINI_VISION_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_VISION_API_KEYS", raising=False)

    seen_models = []

    class FakeResp:
        def __init__(self, code, payload):
            self.status_code = code
            self._payload = payload
            self.text = str(payload)

        def json(self):
            return self._payload

    async def fake_post(url, json=None, **kwargs):
        seen_models.append(url.split("/models/")[1].split(":")[0])
        if "gemma-4" in url:
            return FakeResp(
                200,
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"thought": True, "text": "thinking..."},
                                    {"text": '{"is_match": false, "confidence": "HIGH", "detected_title": "Bleach", "detected_season": 13, "detected_episode": 270, "reason": "Wrong episode"}'},
                                ]
                            }
                        }
                    ]
                },
            )
        return FakeResp(503, {"error": {"code": 503}})

    mock_client = MagicMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.post = AsyncMock(side_effect=fake_post)

    verifier = VideoVerifier()
    with patch("scraper.video_verifier.httpx.AsyncClient", return_value=mock_client), \
         patch("scraper.video_verifier.asyncio.sleep", new=AsyncMock()):
        res = await verifier.verify_content(["ZmFrZQ=="], expected_title="Bleach", expected_season=1, expected_episode=149)

    assert any("gemma-4" in m for m in seen_models)
    assert res["detected_episode"] == 270
    assert res["confidence"] == "HIGH"
    clear_gemini_cooldowns()


@pytest.mark.asyncio
async def test_anime_save_rejects_mismatched_episode_filename_before_upload():
    from scraper.queue_manager import QueueItem
    from scraper.telethon_moderator_pipeline import TelethonModeratorPipeline

    mock_client = MagicMock()
    mock_client.send_file = AsyncMock()
    mock_dup = MagicMock()
    pipeline = TelethonModeratorPipeline(client=mock_client, duplicate_checker=mock_dup)

    fake_msg = MagicMock()
    fake_msg.id = 99
    fake_msg.file = MagicMock()
    fake_msg.file.name = "Bleach_270-qism.mp4"
    fake_msg.text = "Bleach 270-qism"
    fake_msg.message = "Bleach 270-qism"

    item = QueueItem(id="anitoob_44", source="anitoob", source_id="44", title="Bleach", media_type="series")
    outcome = await pipeline._save_and_publish_anime_episode(
        item=item,
        title="Bleach",
        thread_id=4419,
        series_id=1011,
        season_id=1292,
        target_season_num=1,
        current_ep=149,
        total_ep_count=366,
        v_msg=fake_msg,
        storage_chat=None,
        downloaded_in_session=148,
        log_tag="ANITOOB",
    )
    assert outcome == "rejected"
    assert mock_client.send_file.await_count == 0
