import asyncio
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiogram.types import CallbackQuery, Chat, Message, User


@pytest.mark.asyncio
async def test_check_user_banned_uses_lightweight_ban_status_endpoint():
    """APIClient.check_user_banned must call /ban-status instead of heavy /summary."""
    from services.api_client import APIClient

    client = APIClient()
    client._ban_cache.clear()
    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.json.return_value = {"telegram_id": 777001, "is_banned": True}

    with (
        patch.object(client.client, "get", new=AsyncMock(return_value=fake_resp)) as mock_get,
        patch.object(client, "get_user_summary", new=AsyncMock()) as mock_summary,
    ):
        is_banned = await client.check_user_banned(777001)

    assert is_banned is True
    mock_summary.assert_not_awaited()
    mock_get.assert_awaited_once_with("/users/by-telegram/777001/ban-status")
    await client.close()


@pytest.mark.asyncio
async def test_handle_watch_movie_answers_callback_immediately_before_sending():
    """handle_watch_movie must answer callback spinner immediately before slow movie fetch/send."""
    from handlers.browsing import handle_watch_movie

    events_order = []

    async def fake_answer(*args, **kwargs):
        events_order.append("answer")

    async def slow_get_movie(*args, **kwargs):
        events_order.append("get_movie")
        return {"id": 1, "title": "M", "code": "M1", "translations": [{"telegram_file_id": "abc"}]}

    async def slow_send(*args, **kwargs):
        events_order.append("send_movie")
        return True

    cb = MagicMock(spec=CallbackQuery)
    cb.bot = MagicMock()
    cb.from_user = User(id=101, is_bot=False, first_name="U")
    cb.message = MagicMock(spec=Message)
    cb.message.chat = Chat(id=101, type="private")
    cb.message.answer = AsyncMock()
    cb.data = "watch_m_M1"
    cb.answer = AsyncMock(side_effect=fake_answer)

    with (
        patch("handlers.browsing.api_client.get_movie_by_code", side_effect=slow_get_movie),
        patch("handlers.browsing.send_movie_to_user", side_effect=slow_send),
    ):
        await handle_watch_movie(cb)

    assert events_order[0] == "answer", f"Expected callback.answer first, got {events_order}"


@pytest.mark.asyncio
async def test_send_video_translation_does_not_block_on_slow_watch_history():
    """send_video_translation must return right after sending video without awaiting slow DB watch history."""
    from utils.movie_sender import send_video_translation

    mock_bot = MagicMock()
    mock_bot.send_video = AsyncMock()

    async def slow_history(*args, **kwargs):
        await asyncio.sleep(0.15)

    with patch("utils.movie_sender.mark_movie_started", side_effect=slow_history):
        t0 = time.monotonic()
        ok = await send_video_translation(
            mock_bot,
            101,
            {"telegram_file_id": "AgAC123"},
            "Caption",
            item_id=10,
            item_type="M",
        )
        elapsed = time.monotonic() - t0

    assert ok is True
    assert elapsed < 0.08, f"send_video_translation blocked on watch history ({elapsed:.3f}s)"
