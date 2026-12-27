"""RED/GREEN tests for auto-index group middleware bypass, document extension support, and 400 error replies."""
import os
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiogram.types import Chat, Document, Message, User

BOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BOT_DIR not in sys.path:
    sys.path.insert(0, BOT_DIR)

from config import settings
from handlers.auto_index import extract_media_info, process_movie_message
from middlewares.subscription_check import SubscriptionMiddleware


@pytest.mark.asyncio
async def test_subscription_middleware_skips_supergroup_messages():
    middleware = SubscriptionMiddleware()
    handler = AsyncMock(return_value="ok")

    msg = MagicMock(spec=Message)
    msg.from_user = User(id=1087968824, is_bot=True, first_name="GroupAnonymousBot")
    msg.chat = Chat(id=-1003847632555, type="supergroup")
    msg.text = None
    msg.answer = AsyncMock()

    mock_bot = MagicMock()
    mock_bot.get_chat_member = AsyncMock()

    with patch("middlewares.subscription_check._get_channels_cached", new_callable=AsyncMock) as mock_ch:
        mock_ch.return_value = [
            {"id": 4, "channel_id": -1004330292996, "channel_username": "MediaPlusOfficial", "channel_title": "Kino"}
        ]
        result = await middleware(handler, msg, {"bot": mock_bot})

    assert result == "ok"
    handler.assert_awaited_once_with(msg, {"bot": mock_bot})
    mock_bot.get_chat_member.assert_not_called()
    msg.answer.assert_not_called()


def test_extract_media_info_accepts_video_document_by_extension():
    doc_mkv = MagicMock(spec=Document)
    doc_mkv.file_id = "doc_mkv_1"
    doc_mkv.file_name = "Birinchi.qasoskor.2011.mkv"
    doc_mkv.mime_type = "application/octet-stream"

    msg_mkv = MagicMock(spec=Message)
    msg_mkv.video = None
    msg_mkv.document = doc_mkv
    assert extract_media_info(msg_mkv) == ("doc_mkv_1", "Birinchi.qasoskor.2011.mkv")

    doc_txt = MagicMock(spec=Document)
    doc_txt.file_id = "doc_txt_1"
    doc_txt.file_name = "notes.txt"
    doc_txt.mime_type = "text/plain"

    msg_txt = MagicMock(spec=Message)
    msg_txt.video = None
    msg_txt.document = doc_txt
    assert extract_media_info(msg_txt) == (None, None)


@pytest.mark.asyncio
async def test_process_movie_message_replies_on_400_gate_rejection():
    msg = MagicMock(spec=Message)
    msg.message_id = 101
    msg.message_thread_id = 13610
    msg.chat = Chat(id=-1003847632555, type="supergroup")
    msg.video = MagicMock(file_id="vid_1", file_name="cap.mp4", duration=7140)
    msg.document = None
    msg.reply = AsyncMock()

    storage_msg = MagicMock(message_id=5555)
    resp_400 = MagicMock()
    resp_400.status_code = 400
    resp_400.json.return_value = {
        "detail": {
            "message": "Admission gate final_check xatosi",
            "defects": [{"code": "duration_missing", "message": "Video davomiyligi noma'lum"}],
        }
    }

    movie = {"id": 1035, "title": "Birinchi qasoskor", "code": "FLB7SL", "release_year": 2011, "translations": []}
    with patch.object(settings, "STORAGE_CHANNEL_ID", -1003762157591), \
         patch.object(settings, "AUTO_INDEX_DRY_RUN", False), \
         patch("handlers.auto_index.safe_copy_message_with_retry", AsyncMock(return_value=storage_msg)), \
         patch("handlers.auto_index.api_client.client.post", AsyncMock(return_value=resp_400)):
        await process_movie_message(msg, MagicMock(), movie)

    msg.reply.assert_awaited_once()
    reply_text = msg.reply.call_args.args[0]
    assert "qabul qilinmadi" in reply_text.lower() or "davomiyligi" in reply_text.lower()


def test_bot_and_backend_settings_parse_single_negative_chat_id_env(monkeypatch):
    from config import Settings as BotSettings
    from app.core.config import Settings as BackendSettings

    monkeypatch.setenv("AUTO_INDEX_ALLOWED_CHAT_IDS", "-1003847632555")
    monkeypatch.setenv("SCRAPER_ACCOUNT_IDS", "8258801367")

    bot_s = BotSettings(_env_file=None)
    be_s = BackendSettings(_env_file=None, BOT_TOKEN="t", STORAGE_CHANNEL_ID=-1001)

    assert bot_s.AUTO_INDEX_ALLOWED_CHAT_IDS == [-1003847632555]
    assert bot_s.SCRAPER_ACCOUNT_IDS == [8258801367]
    assert be_s.AUTO_INDEX_ALLOWED_CHAT_IDS == [-1003847632555]


@pytest.mark.asyncio
async def test_process_movie_message_sends_informative_reply():
    msg = MagicMock(spec=Message)
    msg.message_id = 102
    msg.message_thread_id = 13610
    msg.chat = Chat(id=-1003847632555, type="supergroup")
    msg.video = MagicMock(file_id="vid_1035", file_name="cap.mp4", duration=7451)
    msg.document = None
    msg.reply = AsyncMock()

    storage_msg = MagicMock(message_id=8058)
    resp_200 = MagicMock()
    resp_200.status_code = 200
    resp_200.raise_for_status = MagicMock()
    resp_200.json.return_value = {}

    bot = MagicMock()
    bot.get_me = AsyncMock(return_value=MagicMock(username="MediaPlusOfficialBot"))

    movie = {
        "id": 1035,
        "title": "Birinchi qasoskor",
        "code": "FLB7SL",
        "short_code": "5106",
        "release_year": 2011,
        "translations": [],
    }
    with patch.object(settings, "STORAGE_CHANNEL_ID", -1003762157591), \
         patch.object(settings, "AUTO_INDEX_DRY_RUN", False), \
         patch("handlers.auto_index.safe_copy_message_with_retry", AsyncMock(return_value=storage_msg)), \
         patch("handlers.auto_index.api_client.client.post", AsyncMock(return_value=resp_200)), \
         patch("handlers.auto_index.api_client.get_movie_franchise_context", AsyncMock(return_value=None)):
        await process_movie_message(msg, bot, movie)

    msg.reply.assert_awaited_once()
    reply_text = msg.reply.call_args.args[0]
    kwargs = msg.reply.call_args.kwargs
    assert "Birinchi qasoskor" in reply_text
    assert "(2011)" in reply_text
    assert "5106" in reply_text
    assert "FLB7SL" in reply_text
    assert "8058" in reply_text
    assert "2s 4d" in reply_text
    assert "MediaPlusOfficialBot?start=5106" in reply_text
    assert kwargs.get("parse_mode") == "HTML"
    assert kwargs.get("disable_web_page_preview") is True


@pytest.mark.asyncio
async def test_throttling_middleware_skips_supergroup_batch_uploads():
    from middlewares.throttling import ThrottlingMiddleware, _memory_rate_limits

    _memory_rate_limits.clear()
    mw = ThrottlingMiddleware(limit_per_minute=2)
    handler = AsyncMock(return_value="ok")

    for i in range(5):
        msg = MagicMock(spec=Message)
        msg.from_user = User(id=1990156236, is_bot=False, first_name="XOJA")
        msg.chat = Chat(id=-1003847632555, type="supergroup")
        msg.answer = AsyncMock()
        res = await mw(handler, msg, {})
        assert res == "ok"
        msg.answer.assert_not_called()

    assert handler.await_count == 5


@pytest.mark.asyncio
async def test_process_movie_message_reply_failure_does_not_emit_link_error():
    msg = MagicMock(spec=Message)
    msg.message_id = 14623
    msg.message_thread_id = 14587
    msg.chat = Chat(id=-1003847632555, type="supergroup")
    msg.video = MagicMock(file_id="vid_1056", file_name="wardriver.mp4", duration=5637)
    msg.document = None
    # First reply raises transient TLS reset, retry succeeds
    msg.reply = AsyncMock(side_effect=[RuntimeError("Connection reset by peer"), None])

    storage_msg = MagicMock(message_id=8496)
    resp_200 = MagicMock()
    resp_200.status_code = 200
    resp_200.raise_for_status = MagicMock()
    resp_200.json.return_value = {}

    bot = MagicMock()
    bot.get_me = AsyncMock(return_value=MagicMock(username="MediaPlusOfficialBot"))

    movie = {
        "id": 1056,
        "title": "Million dollarlik tuzoq",
        "code": "L48BQH",
        "short_code": "5127",
        "release_year": 2026,
        "translations": [],
    }
    with patch.object(settings, "STORAGE_CHANNEL_ID", -1003762157591), \
         patch.object(settings, "AUTO_INDEX_DRY_RUN", False), \
         patch("handlers.auto_index.safe_copy_message_with_retry", AsyncMock(return_value=storage_msg)), \
         patch("handlers.auto_index.api_client.client.post", AsyncMock(return_value=resp_200)), \
         patch("handlers.auto_index.api_client.get_movie_franchise_context", AsyncMock(return_value=None)), \
         patch("handlers.auto_index.asyncio.sleep", AsyncMock()):
        await process_movie_message(msg, bot, movie)

    replies = [c.args[0] for c in msg.reply.call_args_list]
    assert not any("videoni ulashda xatolik" in text for text in replies)
    assert any("Kino videosi saqlandi va indekslandi" in text for text in replies)


@pytest.mark.asyncio
async def test_enqueue_video_message_ignores_donor_already_indexed_topic_messages():
    from handlers.auto_index import enqueue_video_message, source_batches

    source_batches.clear()
    msg = MagicMock(spec=Message)
    msg.message_id = 555
    msg.message_thread_id = 14688
    msg.chat = Chat(id=-1003847632555, type="supergroup")
    msg.from_user = MagicMock(id=1990156236)
    msg.sender_chat = None
    msg.caption = "📺 Ko'rkam yigitlar (1-mavsum, 5-qism)\n✅ Bazaga avtomatik indekslandi"
    msg.text = None
    msg.video = MagicMock(file_id="vid_5")
    msg.document = None

    with (
        patch.object(settings, "AUTO_INDEX_ALLOWED_CHAT_IDS", [-1003847632555]),
        patch.object(settings, "SCRAPER_ACCOUNT_IDS", [8258801367]),
        patch.object(settings, "AUTO_INDEX_DRY_RUN", False),
        patch.object(settings, "AUTO_CONTENT_ENABLED", True),
    ):
        await enqueue_video_message(msg, MagicMock())

    assert "-1003847632555:14688" not in source_batches


@pytest.mark.asyncio
async def test_reserve_episodes_retries_once_on_timeout():
    import httpx
    from services.api_client import APIClient

    client_obj = APIClient()
    resp_ok = MagicMock()
    resp_ok.status_code = 200
    resp_ok.raise_for_status = MagicMock()
    resp_ok.json.return_value = [{"id": 1, "episode_number": 2, "code": "abc", "display_code": "S4-CH2"}]

    with patch.object(
        client_obj.client,
        "post",
        AsyncMock(side_effect=[httpx.ReadTimeout("timed out"), resp_ok]),
    ) as post_mock, patch("asyncio.sleep", AsyncMock()):
        res = await client_obj.reserve_episodes(2281, [{"source_message_id": 1, "explicit_episode_number": 2}])
    await client_obj.close()

    assert res is not None and len(res) == 1
    assert post_mock.await_count == 2
    assert post_mock.call_args.kwargs.get("timeout", 0) >= 45.0


@pytest.mark.asyncio
async def test_process_movie_message_skips_storage_copy_when_precheck_fails_runtime():
    msg = MagicMock(spec=Message)
    msg.message_id = 15344
    msg.message_thread_id = 15343
    msg.chat = Chat(id=-1003847632555, type="supergroup")
    msg.video = MagicMock(file_id="vid_thor", file_name="thor.mp4", duration=6888)
    msg.document = None
    msg.reply = AsyncMock()

    resp_400 = MagicMock()
    resp_400.status_code = 400
    resp_400.json.return_value = {
        "detail": {"defects": [{"code": "runtime_mismatch", "message": "Video davomiyligi mos kelmadi"}]}
    }
    copy_mock = AsyncMock()
    movie = {"id": 1173, "title": "Thor", "code": "THOR1", "tmdb_id": 10195, "runtime": 130, "translations": []}

    with patch.object(settings, "STORAGE_CHANNEL_ID", -1003762157591), \
         patch.object(settings, "AUTO_INDEX_DRY_RUN", False), \
         patch("handlers.auto_index.safe_copy_message_with_retry", copy_mock), \
         patch("handlers.auto_index.api_client.client.post", AsyncMock(return_value=resp_400)):
        await process_movie_message(msg, MagicMock(), movie)

    copy_mock.assert_not_awaited()
    assert any("Video qabul qilinmadi" in c.args[0] for c in msg.reply.call_args_list)


