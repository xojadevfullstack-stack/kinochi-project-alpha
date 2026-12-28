"""Tests for broadcast AI text enhance, emojify, grammar fix, and style rewrite."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.mark.asyncio
async def test_enhance_broadcast_text_calls_gemini_with_mode_and_style():
    from app.core.broadcast_image_ai import enhance_broadcast_text

    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": "<b>Hurmatli foydalanuvchilar!</b>\n\nSayt pleeri uchun yig'im boshlandi. 🎬"}
                    ]
                }
            }
        ]
    }
    fake_client = AsyncMock()
    fake_client.post = AsyncMock(return_value=fake_resp)
    fake_client.__aenter__.return_value = fake_client
    fake_client.__aexit__.return_value = False

    with (
        patch("app.core.broadcast_image_ai.settings") as mock_settings,
        patch("app.core.broadcast_image_ai.httpx.AsyncClient", return_value=fake_client),
    ):
        mock_settings.GEMINI_API_KEY = "gem_test_key"
        text, err = await enhance_broadcast_text(
            message_text="saytga player qoshildi pul yigish boshlandi 5000 / 1500000 som",
            mode="enhance",
            style="formal",
            max_length=1024,
        )

    assert err is None
    assert "Hurmatli foydalanuvchilar" in (text or "")
    sent_payload = fake_client.post.await_args.kwargs["json"]
    prompt_text = sent_payload["contents"][0]["parts"][0]["text"]
    assert "formal" in prompt_text.lower()
    assert "5000" in prompt_text


@pytest.mark.asyncio
async def test_enhance_broadcast_text_returns_error_when_key_missing():
    from app.core.broadcast_image_ai import enhance_broadcast_text

    with patch("app.core.broadcast_image_ai.settings") as mock_settings:
        mock_settings.GEMINI_API_KEY = ""
        text, err = await enhance_broadcast_text(
            message_text="Salom",
            mode="fix_grammar",
            style="formal",
        )

    assert text is None
    assert "GEMINI_API_KEY" in (err or "")
