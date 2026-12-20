"""Tests for Manba Yangi topic indexer helpers and Bot API forwarding flow."""
import os
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from scripts.index_manba_yangi_topics import (  # noqa: E402
    TOPIC_SPECS,
    build_storage_caption,
    copy_topic_video_via_bot,
    extract_media_meta,
    normalize_uzbek_genres,
)


def test_topic_specs_cover_all_25_valid_topics():
    assert len(TOPIC_SPECS) == 25
    topic_ids = [t["topic_id"] for t in TOPIC_SPECS]
    msg_ids = [t["msg_id"] for t in TOPIC_SPECS]
    assert len(set(topic_ids)) == 25
    assert len(set(msg_ids)) == 25
    assert 13345 in topic_ids
    assert 13357 in topic_ids
    assert 13471 not in topic_ids


def test_build_storage_caption_and_genres():
    cap = build_storage_caption("Qasoskorlar: Qiyomat kuni", "1055", 2026)
    assert "Qasoskorlar: Qiyomat kuni" in cap
    assert "1055" in cap
    assert "2026" in cap
    assert "O'zbek" in cap

    uz = normalize_uzbek_genres("Боевик, Фантастика, Adventure")
    assert "Jangari" in uz
    assert "Ilmiy fantastika" in uz
    assert "Sarguzasht" in uz


def test_extract_media_meta_handles_video_and_document():
    vid_msg = SimpleNamespace(video=SimpleNamespace(file_id="BAAC_vid_1", duration=0, file_size=2_856_000_000), document=None)
    meta = extract_media_meta(vid_msg)
    assert meta == {"telegram_file_id": "BAAC_vid_1", "duration": 0, "file_size": 2_856_000_000}

    doc_msg = SimpleNamespace(video=None, document=SimpleNamespace(file_id="BQAC_doc_2", file_size=900_000_000))
    meta_doc = extract_media_meta(doc_msg)
    assert meta_doc == {"telegram_file_id": "BQAC_doc_2", "duration": 0, "file_size": 900_000_000}


@pytest.mark.asyncio
async def test_copy_topic_video_via_bot_extracts_file_id_copies_cleanly_and_cleans_up():
    fwd_msg = MagicMock()
    fwd_msg.message_id = 5501
    fwd_msg.video = MagicMock(file_id="BAAC_real_bot_id", duration=0, file_size=2_856_000_000)
    fwd_msg.document = None

    copied_msg = MagicMock()
    copied_msg.message_id = 5502

    bot = MagicMock()
    bot.forward_message = AsyncMock(return_value=fwd_msg)
    bot.copy_message = AsyncMock(return_value=copied_msg)
    bot.delete_message = AsyncMock(return_value=True)

    res = await copy_topic_video_via_bot(
        bot=bot,
        chat_id=-1003847632555,
        msg_id=13426,
        storage_chat_id=-1003762157591,
        caption="<b>Doomsday</b>",
        fallback_duration_sec=9000,
    )

    assert res["telegram_file_id"] == "BAAC_real_bot_id"
    assert res["storage_channel_message_id"] == 5502
    assert res["duration"] == 9000
    assert res["file_size"] == 2_856_000_000
    bot.forward_message.assert_awaited_once()
    bot.copy_message.assert_awaited_once()
    bot.delete_message.assert_awaited_once_with(chat_id=-1003762157591, message_id=5501)
