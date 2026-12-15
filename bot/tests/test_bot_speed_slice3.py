import asyncio
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.mark.asyncio
async def test_send_series_info_checks_watch_status_and_subscription_concurrently():
    """send_series_info must run watch status and subscription checks in parallel."""
    from utils.info_sender import send_series_info

    mock_bot = MagicMock()
    mock_bot.send_message = AsyncMock()
    mock_bot.send_photo = AsyncMock()

    async def slow_watch_status(*args, **kwargs):
        await asyncio.sleep(0.06)
        return {"is_fully_completed": False}

    async def slow_sub(*args, **kwargs):
        await asyncio.sleep(0.06)
        return True

    series = {
        "id": 55,
        "title": "Parallel Serial",
        "description": "Test",
        "seasons": [{"id": 1, "season_number": 1}],
        "poster_url": None,
    }

    with (
        patch("app.core.watch_history.get_series_watch_status", side_effect=slow_watch_status),
        patch("utils.info_sender.api_client.check_series_subscription", side_effect=slow_sub),
    ):
        t0 = time.monotonic()
        ok = await send_series_info(mock_bot, 12345, series)
        elapsed = time.monotonic() - t0

    assert ok is True
    assert elapsed < 0.10, f"send_series_info checks ran sequentially ({elapsed:.3f}s)"
