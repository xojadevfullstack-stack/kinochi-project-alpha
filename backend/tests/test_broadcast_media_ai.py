"""Tests for broadcast AI image generation, upload, and topic-10002 media library."""
import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from PIL import Image


def _make_png_bytes(w: int = 32, h: int = 18) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (229, 9, 20)).save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.asyncio
async def test_build_image_prompt_fallback_forces_no_text_and_cinematic_red():
    from app.core.broadcast_image_ai import build_broadcast_image_prompt

    with patch("app.core.broadcast_image_ai.settings") as mock_settings:
        mock_settings.GEMINI_API_KEY = ""
        prompt = await build_broadcast_image_prompt(
            message_text="Sayt pleeri uchun mablag' yig'ish boshlandi!",
            custom_prompt="dark cinema screen with glowing play button",
        )
    assert "no text" in prompt.lower()
    assert "play button" in prompt.lower()
    assert "16:9" in prompt or "widescreen" in prompt.lower()


@pytest.mark.asyncio
async def test_generate_broadcast_image_bytes_uses_cloudflare_flux_and_budget():
    from app.core.broadcast_image_ai import generate_broadcast_image_bytes

    png = _make_png_bytes(64, 36)
    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.headers = {"content-type": "image/png"}
    fake_resp.content = png

    fake_client = AsyncMock()
    fake_client.post = AsyncMock(return_value=fake_resp)
    fake_client.__aenter__.return_value = fake_client
    fake_client.__aexit__.return_value = False

    with (
        patch("app.core.broadcast_image_ai.settings") as mock_settings,
        patch("app.core.broadcast_image_ai.check_and_consume_budget", AsyncMock(return_value=(True, 400))) as mock_budget,
        patch("app.core.broadcast_image_ai.httpx.AsyncClient", return_value=fake_client),
    ):
        mock_settings.CLOUDFLARE_ACCOUNT_ID = "acc123"
        mock_settings.CLOUDFLARE_API_TOKEN = "tok123"
        jpg_bytes, err = await generate_broadcast_image_bytes("Dark cinema hall, red glow, no text")

    assert err is None
    assert jpg_bytes is not None and jpg_bytes[:2] == b"\xff\xd8"
    mock_budget.assert_awaited_once_with("cloudflare_neurons", units=400)
    called_url = fake_client.post.await_args.args[0]
    assert "flux-2-klein-4b" in called_url


@pytest.mark.asyncio
async def test_generate_broadcast_image_returns_429_reason_when_budget_exhausted():
    from app.core.broadcast_image_ai import generate_broadcast_image_bytes

    with (
        patch("app.core.broadcast_image_ai.settings") as mock_settings,
        patch("app.core.broadcast_image_ai.check_and_consume_budget", AsyncMock(return_value=(False, 8000))),
    ):
        mock_settings.CLOUDFLARE_ACCOUNT_ID = "acc123"
        mock_settings.CLOUDFLARE_API_TOKEN = "tok123"
        jpg_bytes, err = await generate_broadcast_image_bytes("Dark cinema")

    assert jpg_bytes is None
    assert "limit" in (err or "").lower() or "429" in (err or "")


@pytest.mark.asyncio
async def test_store_broadcast_media_mirrors_to_topic_10002_and_persists():
    from app.api.v1.broadcasts import _store_broadcast_photo_and_mirror

    db = AsyncMock()
    db.add = MagicMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()

    storage_res = SimpleNamespace(success=True, file_id="AgACAgIAAxkBAAI1234567890", error=None, message_id=501)
    topic_res = SimpleNamespace(success=True, file_id="AgACAgIAAxkBAAI1234567890", error=None, message_id=10088)

    with (
        patch("app.api.v1.broadcasts.settings") as mock_settings,
        patch("app.api.v1.broadcasts.telegram_client") as mock_tg,
    ):
        mock_settings.STORAGE_CHANNEL_ID = -100111
        mock_settings.AUTO_TOPIC_CHAT_ID = -1003847632555
        mock_settings.BROADCASTS_TOPIC_ID = 10002
        mock_tg.send_photo_with_result = AsyncMock(side_effect=[storage_res, topic_res])

        result = await _store_broadcast_photo_and_mirror(
            db=db,
            photo_bytes=b"\xff\xd8fakejpg",
            filename="ai.jpg",
            source="ai",
            label="Pleer yig'imi",
            prompt="dark cinema screen",
        )

    assert result["file_id"] == "AgACAgIAAxkBAAI1234567890"
    assert result["topic_message_id"] == 10088
    assert mock_tg.send_photo_with_result.await_count == 2
    second_kwargs = mock_tg.send_photo_with_result.await_args_list[1].kwargs
    assert second_kwargs["chat_id"] == -1003847632555
    assert second_kwargs["message_thread_id"] == 10002
    db.add.assert_called_once()
    db.commit.assert_awaited_once()
