import inspect
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

import scraper.autopilot_vision_gate as avg_mod
from scraper.autopilot_vision_gate import verify_autopilot_media_vision
from scraper.video_verifier import VideoVerifier


class _LockCtx:
    async def __aenter__(self):
        return None

    async def __aexit__(self, exc_type, exc, tb):
        return False


@pytest.mark.asyncio
async def test_vision_gate_ignores_streaming_app_promo_interface_but_blocks_real_mismatch():
    storage_msg = SimpleNamespace(id=1, media=object())
    client = AsyncMock()

    verifier_promo = MagicMock()
    verifier_promo.extract_frames_from_message = AsyncMock(return_value=["frame1", "frame2", "frame3"])
    verifier_promo.verify_content = AsyncMock(
        return_value={
            "is_match": False,
            "confidence": "HIGH",
            "detected_title": "Naruto",
            "detected_season": 1,
            "detected_episode": 7,
            "reason": "The video frames clearly show a promotional interface for an anime streaming application.",
        }
    )

    with patch("app.core.quota_budget.check_and_consume_budget", new=AsyncMock(return_value=(True, 10))), \
         patch("app.core.quota_budget.get_render_media_lock", return_value=_LockCtx()):
        ok_promo, err_promo = await verify_autopilot_media_vision(
            client=client,
            verifier=verifier_promo,
            storage_msg=storage_msg,
            title="Do'zax jannati",
            kind="series",
            season_number=1,
            episode_number=7,
        )

    assert ok_promo is True, f"Promo interface must not false-reject: {err_promo}"
    assert err_promo is None

    # Genuine wrong anime without promo interface MUST still fail closed
    verifier_real = MagicMock()
    verifier_real.extract_frames_from_message = AsyncMock(return_value=["frame1", "frame2", "frame3"])
    verifier_real.verify_content = AsyncMock(
        return_value={
            "is_match": False,
            "confidence": "HIGH",
            "detected_title": "Attack on Titan",
            "detected_season": 1,
            "detected_episode": 19,
            "reason": "Scenes show Eren fighting Titans inside Shiganshina district.",
        }
    )

    with patch("app.core.quota_budget.check_and_consume_budget", new=AsyncMock(return_value=(True, 10))), \
         patch("app.core.quota_budget.get_render_media_lock", return_value=_LockCtx()):
        ok_real, err_real = await verify_autopilot_media_vision(
            client=client,
            verifier=verifier_real,
            storage_msg=storage_msg,
            title="Gachiakuta",
            kind="series",
            season_number=1,
            episode_number=19,
        )

    assert ok_real is False
    assert "Vision Mismatch" in (err_real or "")


@pytest.mark.asyncio
async def test_video_verifier_prompt_ignores_anitoob_promo_and_seeks_past_intro(monkeypatch):
    vv = VideoVerifier(api_key="dummy-key")
    captured_prompts = []

    class _FakeResp:
        status_code = 200

        def json(self):
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": '{"is_match": true, "confidence": "HIGH", "detected_title": "", "detected_season": null, "detected_episode": null, "reason": "Promo intro"}'
                                }
                            ]
                        }
                    }
                ]
            }

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, json=None, headers=None):
            captured_prompts.append(json["contents"][0]["parts"][0]["text"])
            return _FakeResp()

    with patch("app.core.gemini_keys.resolve_gemini_keys", return_value=["dummy-key"]), \
         patch("app.core.gemini_keys.is_key_model_cooled_down", return_value=False), \
         patch("scraper.video_verifier.httpx.AsyncClient", _FakeClient):
        res = await vv.verify_content(["ZmFrZQ=="], expected_title="Gachiakuta", expected_season=1, expected_episode=18)

    assert res["is_match"] is True
    assert captured_prompts
    prompt_l = captured_prompts[0].lower()
    assert "anitoob" in prompt_l
    assert "promotional" in prompt_l or "promo" in prompt_l
    assert inspect.signature(avg_mod.verify_autopilot_media_vision).parameters["chunk_size_mb"].default >= 20
