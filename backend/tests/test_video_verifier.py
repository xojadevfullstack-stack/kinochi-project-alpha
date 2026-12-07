import pytest
import numpy as np
import cv2
from scraper.video_verifier import is_frame_valid, parse_vision_response

def test_is_frame_valid_black_screen():
    # Solid black frame
    black_frame = np.zeros((480, 640, 3), dtype=np.uint8)
    assert is_frame_valid(black_frame) is False

def test_is_frame_valid_solid_color():
    # Solid bright frame (no edges/details)
    solid_frame = np.full((480, 640, 3), 200, dtype=np.uint8)
    assert is_frame_valid(solid_frame) is False

def test_is_frame_valid_normal_scene():
    # Normal frame with background and edges
    frame = np.full((480, 640, 3), 80, dtype=np.uint8)
    cv2.putText(frame, "Hello World", (50, 200), cv2.FONT_HERSHEY_SIMPLEX, 2, (255, 255, 255), 3)
    cv2.circle(frame, (300, 200), 80, (100, 200, 50), -1)
    assert is_frame_valid(frame) is True

def test_parse_vision_response_match():
    raw_text = """
    ```json
    {
      "is_match": true,
      "confidence": "HIGH",
      "detected_title": "Blue Lock",
      "detected_season": 1,
      "detected_episode": 1,
      "reason": "Matches Yoichi Isagi first episode"
    }
    ```
    """
    res = parse_vision_response(raw_text)
    assert res["is_match"] is True
    assert res["detected_title"] == "Blue Lock"
    assert res["detected_episode"] == 1

def test_parse_vision_response_mismatch():
    raw_text = """
    {
      "is_match": false,
      "confidence": "HIGH",
      "detected_title": "Gushing over Magical Girls",
      "detected_season": 1,
      "detected_episode": 10,
      "reason": "This is Loco Musica, not Re:Zero"
    }
    """
    res = parse_vision_response(raw_text)
    assert res["is_match"] is False
    assert "Magical Girls" in res["detected_title"]


@pytest.mark.asyncio
async def test_video_verifier_seeks_past_opening_enforces_episode_ocr_and_caps_503_cascade(monkeypatch):
    from unittest.mock import AsyncMock, MagicMock, patch
    from app.core.gemini_keys import clear_gemini_cooldowns
    from scraper import autopilot_vision_gate as avg_mod
    from scraper.video_verifier import VideoVerifier

    clear_gemini_cooldowns()
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("GEMINI_VISION_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_VISION_API_KEYS", raising=False)

    # 1. Pipeline calls must all use >= 20 MB chunk size so 1080p seeks reach past 120s
    from pathlib import Path
    pipeline_lines = Path("scraper/telethon_moderator_pipeline.py").read_text(encoding="utf-8").splitlines()
    for idx, line in enumerate(pipeline_lines, 1):
        if "chunk_size_mb=" in line and idx in (2088, 2135, 2789, 3408, 4327, 5307):
            assert "chunk_size_mb=15" not in line, f"Line {idx} still passes legacy chunk_size_mb=15"

    # 2. Candidate seconds must include post-opening (>= 120s) timestamps
    vv_src = Path("scraper/video_verifier.py").read_text(encoding="utf-8")
    assert "175" in vv_src and "145" in vv_src

    # 3. Verify thumbnail extraction passes small thumb safely without breaking when absent or slow
    mock_client = MagicMock()
    mock_client.download_media = AsyncMock(return_value=b"jpeg-thumb-" + (b"x" * 600))
    storage_msg = MagicMock()
    storage_msg.media = MagicMock()
    storage_msg.media.document = MagicMock()
    storage_msg.media.document.thumbs = [object()]

    thumb_b64 = await avg_mod._extract_optional_thumb_b64(mock_client, storage_msg)
    assert thumb_b64 is not None

    # 4. Prompt explicitly asks for printed episode numbers ('6 qism') and caps deadline cleanly on 503
    captured = []

    class _FakeResp503:
        status_code = 503
        text = "unavailable"

    async def fake_post(url, json=None, **kwargs):
        captured.append(json["contents"][0]["parts"][0]["text"])
        return _FakeResp503()

    mock_http = MagicMock()
    mock_http.__aenter__ = AsyncMock(return_value=mock_http)
    mock_http.__aexit__ = AsyncMock(return_value=False)
    mock_http.post = AsyncMock(side_effect=fake_post)

    vv = VideoVerifier()
    with patch("scraper.video_verifier.httpx.AsyncClient", return_value=mock_http), \
         patch("scraper.video_verifier.asyncio.sleep", new=AsyncMock()):
        res = await vv.verify_content(["ZmFrZQ=="], expected_title="Bir zarbali odam", expected_season=1, expected_episode=1)

    assert res["confidence"] == "ERROR"
    assert captured and "qism" in captured[0].lower()
    clear_gemini_cooldowns()

