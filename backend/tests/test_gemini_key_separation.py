"""TDD tests for role-based Gemini/TTS API key separation, rotation, and cooldowns."""

from unittest.mock import AsyncMock, MagicMock, patch
import pytest


def test_resolve_gemini_keys_prioritizes_role_keys_before_shared_pool(monkeypatch):
    from app.core.gemini_keys import resolve_gemini_keys

    monkeypatch.setenv("GEMINI_VISION_API_KEYS", "vis-1, vis-2")
    monkeypatch.setenv("GEMINI_VISION_API_KEY", "vis-3")
    monkeypatch.setenv("GEMINI_TTS_API_KEY", "tts-1")
    monkeypatch.setenv("GEMINI_API_KEYS", "shared-1, shared-2")
    monkeypatch.setenv("GEMINI_API_KEY", "shared-3")

    vision_keys = resolve_gemini_keys("vision")
    assert vision_keys[:3] == ["vis-1", "vis-2", "vis-3"]
    assert "shared-1" in vision_keys
    assert "tts-1" not in vision_keys

    tts_keys = resolve_gemini_keys("tts")
    assert tts_keys[0] == "tts-1"
    assert "vis-1" not in tts_keys
    assert "shared-1" in tts_keys


def test_resolve_gemini_keys_skips_dummy_when_real_keys_exist(monkeypatch):
    from app.core.gemini_keys import resolve_gemini_keys

    monkeypatch.setenv("GEMINI_API_KEY", "dummy_gemini_key")
    monkeypatch.delenv("GEMINI_API_KEYS", raising=False)
    monkeypatch.delenv("GEMINI_POSTER_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_POSTER_API_KEYS", raising=False)

    assert resolve_gemini_keys("poster") == []
    assert resolve_gemini_keys("poster", fallback_key="fake-real-key") == ["fake-real-key"]


def test_key_model_cooldown_filters_exhausted_pairs():
    from app.core.gemini_keys import (
        clear_gemini_cooldowns,
        is_key_model_cooled_down,
        mark_key_model_cooldown,
    )

    clear_gemini_cooldowns()
    assert is_key_model_cooled_down("k1", "gemini-3.5-flash-lite") is False
    mark_key_model_cooldown("k1", "gemini-3.5-flash-lite", status_code=429)
    assert is_key_model_cooled_down("k1", "gemini-3.5-flash-lite") is True
    assert is_key_model_cooled_down("k2", "gemini-3.5-flash-lite") is False
    clear_gemini_cooldowns()


@pytest.mark.asyncio
async def test_video_verifier_uses_vision_keys_and_rotates_on_429(monkeypatch):
    from app.core.gemini_keys import clear_gemini_cooldowns
    from scraper.video_verifier import VideoVerifier

    clear_gemini_cooldowns()
    monkeypatch.setenv("GEMINI_VISION_API_KEYS", "vis-k1,vis-k2")
    monkeypatch.setenv("GEMINI_API_KEY", "shared-k")

    seen_urls = []

    class FakeResp:
        def __init__(self, code, payload):
            self.status_code = code
            self._payload = payload
            self.text = str(payload)

        def json(self):
            return self._payload

    async def fake_post(url, json=None, **kwargs):
        seen_urls.append(url)
        if "key=vis-k1" in url:
            return FakeResp(429, {"error": {"code": 429}})
        return FakeResp(
            200,
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": '{"is_match": true, "confidence": "HIGH", "detected_title": "Bleach", "detected_season": 1, "detected_episode": 149, "reason": "ok"}'
                                }
                            ]
                        }
                    }
                ]
            },
        )

    mock_client = MagicMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.post = AsyncMock(side_effect=fake_post)

    verifier = VideoVerifier()
    with patch("scraper.video_verifier.httpx.AsyncClient", return_value=mock_client):
        res = await verifier.verify_content(["ZmFrZQ=="], expected_title="Bleach", expected_season=1, expected_episode=149)

    assert res["is_match"] is True
    assert res["detected_title"] == "Bleach"
    assert any("key=vis-k1" in u for u in seen_urls)
    assert any("key=vis-k2" in u for u in seen_urls)
    clear_gemini_cooldowns()


@pytest.mark.asyncio
async def test_tts_rotates_dedicated_tts_keys_on_429(monkeypatch):
    import base64
    from app.core.gemini_keys import clear_gemini_cooldowns
    from scraper.smm_rubric_engine import synthesize_single_take_tts

    clear_gemini_cooldowns()
    monkeypatch.setenv("GEMINI_TTS_API_KEYS", "tts-k1,tts-k2")
    monkeypatch.setenv("GEMINI_API_KEY", "shared-k")

    seen_urls = []
    audio_b64 = base64.b64encode(b"RIFFfake").decode("ascii")

    class FakeResp:
        def __init__(self, code, payload):
            self.status_code = code
            self._payload = payload

        def json(self):
            return self._payload

    async def fake_post(url, json=None, **kwargs):
        seen_urls.append(url)
        if "key=tts-k1" in url:
            return FakeResp(429, {"error": {"code": 429}})
        return FakeResp(
            200,
            {"candidates": [{"content": {"parts": [{"inlineData": {"data": audio_b64}}]}}]},
        )

    mock_client = MagicMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.post = AsyncMock(side_effect=fake_post)

    with patch("scraper.smm_rubric_engine.httpx.AsyncClient", return_value=mock_client):
        out = await synthesize_single_take_tts("Салом")

    assert out == b"RIFFfake"
    assert any("key=tts-k1" in u for u in seen_urls)
    assert any("key=tts-k2" in u for u in seen_urls)
    clear_gemini_cooldowns()


@pytest.mark.asyncio
async def test_poster_and_translator_use_dedicated_role_keys_with_rotation(monkeypatch):
    from app.core.gemini_keys import clear_gemini_cooldowns
    from app.infrastructure.external import poster_localizer
    from app.infrastructure.external.translator import TranslatorService

    clear_gemini_cooldowns()
    monkeypatch.setenv("GEMINI_POSTER_API_KEYS", "pos-k1,pos-k2")
    monkeypatch.setenv("GEMINI_ENRICH_API_KEYS", "enr-k1,enr-k2")
    monkeypatch.setattr(poster_localizer.settings, "GEMINI_API_KEY", "")

    seen_poster_urls = []

    class FakeResp:
        def __init__(self, code, payload):
            self.status_code = code
            self._payload = payload
            self.text = str(payload)

        def json(self):
            return self._payload

    async def fake_poster_post(url, json=None, **kwargs):
        seen_poster_urls.append(url)
        if "key=pos-k1" in url:
            return FakeResp(429, {"error": {"code": 429}})
        return FakeResp(200, {"candidates": [{"content": {"parts": [{"text": '{"has_text": false, "boxes": []}'}]}}]})

    mock_p_client = MagicMock()
    mock_p_client.__aenter__ = AsyncMock(return_value=mock_p_client)
    mock_p_client.__aexit__ = AsyncMock(return_value=False)
    mock_p_client.post = AsyncMock(side_effect=fake_poster_post)

    with patch("app.infrastructure.external.poster_localizer.httpx.AsyncClient", return_value=mock_p_client):
        res = await poster_localizer._call_gemini_vision_json("prompt", b"jpegbytes")

    assert res == {"has_text": False, "boxes": []}
    assert any("key=pos-k1" in u for u in seen_poster_urls)
    assert any("key=pos-k2" in u for u in seen_poster_urls)
    assert all("enr-" not in u for u in seen_poster_urls)

    svc = TranslatorService()
    assert svc._resolve_keys()[:2] == ["enr-k1", "enr-k2"]
    clear_gemini_cooldowns()
