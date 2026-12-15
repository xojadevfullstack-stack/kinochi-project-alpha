import asyncio
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiogram.types import Chat, Message, User


@pytest.mark.asyncio
async def test_subscription_middleware_checks_channels_concurrently():
    """Multiple mandatory channels must be verified in parallel via asyncio.gather."""
    from middlewares import subscription_check as sub_mod

    user_id = 991001
    sub_mod._user_sub_verified_cache.pop(user_id, None)
    sub_mod._user_registered_cache[user_id] = time.monotonic() + 3600.0

    middleware = sub_mod.SubscriptionMiddleware()
    handler = AsyncMock()

    msg = MagicMock(spec=Message)
    msg.from_user = User(id=user_id, is_bot=False, first_name="Fast", username="fastuser")
    msg.chat = Chat(id=user_id, type="private")
    msg.text = "/start"
    msg.answer = AsyncMock()

    channels = [
        {"id": 1, "channel_id": -1001, "channel_username": "chan1", "channel_title": "C1"},
        {"id": 2, "channel_id": -1002, "channel_username": "chan2", "channel_title": "C2"},
        {"id": 3, "channel_id": -1003, "channel_username": "chan3", "channel_title": "C3"},
    ]

    mock_member = MagicMock()
    mock_member.status = "member"

    async def slow_get_chat_member(*args, **kwargs):
        await asyncio.sleep(0.06)
        return mock_member

    mock_bot = MagicMock()
    mock_bot.get_chat_member = AsyncMock(side_effect=slow_get_chat_member)

    try:
        with patch("middlewares.subscription_check._get_channels_cached", new_callable=AsyncMock, return_value=channels):
            t0 = time.monotonic()
            await middleware(handler, msg, {"bot": mock_bot})
            elapsed = time.monotonic() - t0

        handler.assert_awaited_once()
        assert mock_bot.get_chat_member.await_count == 3
        # Sequential would be >= 0.18s; concurrent must finish well under 0.14s
        assert elapsed < 0.14, f"Channel checks ran sequentially ({elapsed:.3f}s)"
    finally:
        sub_mod._user_sub_verified_cache.pop(user_id, None)
        sub_mod._user_registered_cache.pop(user_id, None)


@pytest.mark.asyncio
async def test_cmd_start_skips_duplicate_register_when_middleware_cached():
    """cmd_start must skip duplicate POST /users/register if user was already cached by middleware."""
    from handlers.start import cmd_start
    from middlewares import subscription_check as sub_mod

    user_id = 991002
    sub_mod._user_registered_cache[user_id] = time.monotonic() + 3600.0

    msg = MagicMock(spec=Message)
    msg.from_user = User(id=user_id, is_bot=False, first_name="Cached", username="cacheduser")
    msg.answer = AsyncMock()

    cmd = MagicMock()
    cmd.args = None

    try:
        with patch("handlers.start.api_client.register_user", new_callable=AsyncMock) as mock_reg:
            await cmd_start(msg, cmd)
        mock_reg.assert_not_awaited()
        msg.answer.assert_awaited_once()
    finally:
        sub_mod._user_registered_cache.pop(user_id, None)


def test_api_client_configures_connection_pool_limits():
    """APIClient httpx.AsyncClient must configure keep-alive connection limits."""
    from services.api_client import APIClient

    client = APIClient()
    pool = client.client._transport._pool
    assert pool._max_keepalive_connections >= 10
    assert pool._max_connections >= 20
