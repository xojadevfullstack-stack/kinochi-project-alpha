"""RED/GREEN tests for Telegram 1024-char video caption limit on long movie descriptions."""
import os
import sys
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, User

BOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BOT_DIR not in sys.path:
    sys.path.insert(0, BOT_DIR)

from handlers.translation_callback import process_translation_selection
from utils.movie_sender import send_movie_to_user


def _make_telegram_caption_checker():
    async def _send_video(chat_id, video, caption="", **kwargs):
        if len(caption or "") > 1024:
            raise TelegramBadRequest(method=MagicMock(), message="Bad Request: message caption is too long")
        return MagicMock()

    async def _copy_message(chat_id, from_chat_id, message_id, caption="", **kwargs):
        if len(caption or "") > 1024:
            raise TelegramBadRequest(method=MagicMock(), message="Bad Request: message caption is too long")
        return MagicMock()

    return _send_video, _copy_message


@pytest.mark.asyncio
async def test_send_movie_to_user_truncates_long_description_below_telegram_1024_limit():
    bot = MagicMock()
    sv, cm = _make_telegram_caption_checker()
    bot.send_video = AsyncMock(side_effect=sv)
    bot.copy_message = AsyncMock(side_effect=cm)

    movie = {
        "id": 1037,
        "code": "BAKKGH",
        "title": "Kapitan Amerika: Fuqarolar urushi",
        "description": "A" * 1120 + " & <tag>",
        "translations": [{"id": 981, "telegram_file_id": "BAACAg_test", "storage_channel_message_id": 8062}],
    }
    ok = await send_movie_to_user(bot, 1990156236, movie)
    assert ok is True
    bot.send_video.assert_awaited_once()
    sent_caption = bot.send_video.call_args.kwargs["caption"]
    assert len(sent_caption) <= 1024
    assert "<b>Kapitan Amerika: Fuqarolar urushi</b>" in sent_caption


@pytest.mark.asyncio
async def test_translation_callback_truncates_and_escapes_long_movie_caption(monkeypatch):
    bot = MagicMock()
    sv, cm = _make_telegram_caption_checker()
    bot.send_video = AsyncMock(side_effect=sv)
    bot.copy_message = AsyncMock(side_effect=cm)

    movie = {
        "id": 1037,
        "code": "BAKKGH",
        "title": "Tom & Jerry",
        "description": "B" * 1150,
        "translations": [
            {"id": 1, "language": "O'zbekcha", "telegram_file_id": "fid1", "storage_channel_message_id": 10},
            {"id": 2, "language": "Ruscha", "telegram_file_id": "fid2", "storage_channel_message_id": 11},
        ],
    }
    monkeypatch.setattr("handlers.translation_callback.api_client.get_movie_by_code", AsyncMock(return_value=movie))

    cb = MagicMock(spec=CallbackQuery)
    cb.data = "tr_M_BAKKGH_1"
    cb.bot = bot
    cb.from_user = User(id=1990156236, is_bot=False, first_name="XOJA")
    cb.answer = AsyncMock()

    await process_translation_selection(cb)
    bot.send_video.assert_awaited_once()
    sent_caption = bot.send_video.call_args.kwargs["caption"]
    assert len(sent_caption) <= 1024
    assert "Tom &amp; Jerry" in sent_caption
