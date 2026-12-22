"""RED/GREEN tests ensuring user-facing bot info cards omit source labels/branding."""
import os
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

BOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BOT_DIR not in sys.path:
    sys.path.insert(0, BOT_DIR)

from utils.info_sender import send_movie_info, send_series_info


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "source_type,custom_name,forbidden",
    [
        ("uzmovi", None, "UzMovi"),
        ("asilmedia", None, "AsilMedia"),
        ("anitoob", None, "AniToob"),
        ("animeelar", None, "Animeelar"),
        ("boshqa", "CustomHub", "CustomHub"),
    ],
)
async def test_send_movie_info_omits_source_branding(source_type, custom_name, forbidden):
    bot = MagicMock()
    bot.send_photo = AsyncMock()
    bot.send_message = AsyncMock()

    movie = {
        "id": 101,
        "code": "MOV101",
        "short_code": "101",
        "title": "Test Kino",
        "description": "Tavsif",
        "release_year": 2025,
        "imdb_rating": 8.1,
        "poster_url": "https://example.com/poster.jpg",
        "source_type": source_type,
        "custom_source_name": custom_name,
    }

    with patch("utils.info_sender.api_client.get_movie_franchise_context", AsyncMock(return_value=None)):
        ok = await send_movie_info(bot, 12345, movie)

    assert ok is True
    bot.send_photo.assert_awaited_once()
    caption = bot.send_photo.call_args.kwargs["caption"]
    assert "Manba:" not in caption
    assert forbidden not in caption


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "source_type,custom_name,forbidden",
    [
        ("uzmovi", None, "UzMovi"),
        ("asilmedia", None, "AsilMedia"),
        ("anitoob", None, "AniToob"),
        ("animeelar", None, "Animeelar"),
        ("boshqa", "CustomSeriesHub", "CustomSeriesHub"),
    ],
)
async def test_send_series_info_omits_source_branding(source_type, custom_name, forbidden):
    bot = MagicMock()
    bot.send_photo = AsyncMock()
    bot.send_message = AsyncMock()

    series = {
        "id": 202,
        "title": "Test Serial",
        "description": "Serial tavsifi",
        "release_year": 2025,
        "imdb_rating": 8.4,
        "poster_url": "https://example.com/series.jpg",
        "source_type": source_type,
        "custom_source_name": custom_name,
        "seasons": [{"id": 1, "season_number": 1}],
    }

    with (
        patch("utils.info_sender.api_client.check_series_subscription", AsyncMock(return_value=False)),
        patch("utils.info_sender.api_client.get_series_franchise_context", AsyncMock(return_value=None), create=True),
    ):
        ok = await send_series_info(bot, 12345, series)

    assert ok is True
    bot.send_photo.assert_awaited_once()
    caption = bot.send_photo.call_args.kwargs["caption"]
    assert "Manba:" not in caption
    assert forbidden not in caption
