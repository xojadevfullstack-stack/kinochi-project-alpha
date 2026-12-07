from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.infrastructure.db.models.series import EpisodeModel, SeasonModel, SeriesModel
from app.infrastructure.db.models.source import SourceModel
from app.infrastructure.db.models.translation import EpisodeTranslationModel
from scraper.queue_manager import QueueItem
import scraper.telethon_moderator_pipeline as tmp_mod
from scraper.telethon_moderator_pipeline import TelethonModeratorPipeline


def _make_session_factory(db_session):
    @asynccontextmanager
    async def _ctx():
        orig_commit = db_session.commit
        db_session.commit = db_session.flush
        try:
            yield db_session
        finally:
            db_session.commit = orig_commit

    return _ctx


def test_topic_order_guard_pure_helpers():
    from scraper.topic_order_guard import (
        parse_topic_episode_caption,
        sources_conflict,
        would_break_topic_order,
    )

    assert sources_conflict("uzmovi", "anitoob") is True
    assert sources_conflict("uzmovi", "asilmedia") is True
    assert sources_conflict("uzmovi", "animeelar") is True
    assert sources_conflict("anitoob", "anitoob") is False
    assert sources_conflict("superguruh", "anitoob") is False

    assert parse_topic_episode_caption("🎬 Mob Psycho 100\n🔢 1-Mavsum, 3-Qism") == (1, 3)
    assert parse_topic_episode_caption("2-fasl, 12-qism") == (2, 12)
    assert parse_topic_episode_caption("Attack on Titan S02E05") == (2, 5)
    assert parse_topic_episode_caption("7-qism") == (1, 7)

    assert would_break_topic_order({(1, 2), (1, 3)}, 1, 1) is True
    assert would_break_topic_order({(2, 1)}, 1, 12) is True
    assert would_break_topic_order({(1, 1), (1, 2)}, 1, 3) is False
    assert would_break_topic_order({(1, 12)}, 2, 1) is False


@pytest.mark.asyncio
async def test_anitoob_blocks_cross_source_mixing_into_uzmovi_topic(db_session):
    src = SourceModel(name="Mob Psycho 100", type="superguruh", chat_id=-1001, topic_id=6451)
    db_session.add(src)
    await db_session.flush()
    ser = SeriesModel(
        title="Mob Psycho 100 CrossTest",
        tmdb_id=670750,
        source_type="uzmovi",
        source_id=src.id,
    )
    db_session.add(ser)
    await db_session.commit()

    pipeline = object.__new__(TelethonModeratorPipeline)
    pipeline.copy_only = True
    pipeline.notify_user = False
    pipeline.client = AsyncMock()
    pipeline._last_card_msg = None
    pipeline._notify = AsyncMock()
    pipeline.handle_sponsor_lock = AsyncMock(return_value=None)
    pipeline._save_and_publish_anime_episode = AsyncMock()
    pipeline.dup_checker = SimpleNamespace(
        check=AsyncMock(return_value=SimpleNamespace(is_duplicate=False, is_incomplete=True, matched_type="series", matched_id=ser.id, matched_title=ser.title))
    )
    card_msg = SimpleNamespace(id=10, text="🔑 Kod: 80\n🎬 Nomi: Mob psixo 100\n🎬 Qismi: 12", buttons=[[SimpleNamespace(text="Tomosha qilish", data=b"yuklanolish=80")]])
    pipeline.client.send_message = AsyncMock(return_value=SimpleNamespace(id=5))
    qm = MagicMock()
    qm.update_status_async = AsyncMock()

    item = QueueItem(
        id="anitoob_80_cross",
        source="anitoob",
        source_id="80",
        title="Mob psixo 100",
        year=2016,
        media_type="series",
        url="https://t.me/ANITOOBUZ_BOT?start=80",
    )

    with patch.object(tmp_mod, "async_session_factory", new=_make_session_factory(db_session)), \
         patch.object(tmp_mod, "poll_new_messages", new=AsyncMock(return_value=[card_msg])), \
         patch.object(tmp_mod, "QueueManager", return_value=qm), \
         patch.object(tmp_mod, "enrich_movie_smart", new=AsyncMock(return_value={"title": ser.title, "release_year": 2016, "tmdb_id": 670750, "tmdb_content_type": "tv"})):
        ok = await pipeline.run_anitoob_anime(item)

    assert ok is False
    pipeline._save_and_publish_anime_episode.assert_not_awaited()
    assert any(
        c.args[:2] == (item.id, "needs_review") and "cross_source_conflict" in str(c.kwargs.get("error_message", ""))
        for c in qm.update_status_async.await_args_list
    )


@pytest.mark.asyncio
async def test_anime_save_skips_duplicate_topic_video_and_flags_out_of_order_rebuild(db_session):
    src = SourceModel(name="OrderGuard Anime", type="superguruh", chat_id=-1001, topic_id=7771)
    db_session.add(src)
    await db_session.flush()
    ser = SeriesModel(title="OrderGuard Anime", tmdb_id=991100, source_type="anitoob", source_id=src.id)
    db_session.add(ser)
    await db_session.flush()
    sea = SeasonModel(series_id=ser.id, season_number=1, title="1-fasl")
    db_session.add(sea)
    await db_session.commit()

    pipeline = object.__new__(TelethonModeratorPipeline)
    pipeline.copy_only = True
    pipeline.notify_user = False
    pipeline.client = AsyncMock()
    pipeline.verifier = MagicMock()
    pipeline._notify = AsyncMock()
    pipeline._topic_eps_cache = {}
    pipeline._topic_needs_rebuild = {}

    uploaded_chats = []

    async def fake_upload(*, video_msg, target_chat, reply_to=None, caption=""):
        uploaded_chats.append((target_chat, reply_to))
        return SimpleNamespace(id=5000 + len(uploaded_chats), media=object(), file=SimpleNamespace(size=40_000_000), document=None, video=None)

    pipeline._upload_video_to_chat = AsyncMock(side_effect=fake_upload)

    # Mock topic already contains S1:E3!
    existing_topic_msg = SimpleNamespace(
        id=9003,
        text="🎬 OrderGuard Anime\n🔢 1-Mavsum, 3-Qism",
        message="🎬 OrderGuard Anime\n🔢 1-Mavsum, 3-Qism",
        video=object(),
        document=None,
        media=object(),
    )
    pipeline.client.get_messages = AsyncMock(return_value=[existing_topic_msg])

    item = QueueItem(id="anitoob_og", source="anitoob", source_id="99", title="OrderGuard Anime", media_type="series", url="https://t.me/ANITOOBUZ_BOT?start=99")
    v_msg_3 = SimpleNamespace(id=103, text="OrderGuard 1-fasl 3-qism", message="OrderGuard 1-fasl 3-qism", video=object(), document=None, media=object(), file=SimpleNamespace(size=40_000_000, name="ep3.mp4"))
    v_msg_1 = SimpleNamespace(id=101, text="OrderGuard 1-fasl 1-qism", message="OrderGuard 1-fasl 1-qism", video=object(), document=None, media=object(), file=SimpleNamespace(size=41_000_000, name="ep1.mp4"))

    with patch.object(tmp_mod, "async_session_factory", new=_make_session_factory(db_session)), \
         patch.object(tmp_mod, "AUTO_TOPIC_CHAT_ID", -1001), \
         patch.object(tmp_mod, "STORAGE_CHANNEL_ID", -1002), \
         patch.object(tmp_mod, "verify_season_episode_consistency", return_value=(True, "")), \
         patch.object(tmp_mod, "detect_text_episode_anomaly", return_value=None), \
         patch.object(tmp_mod, "extract_message_duration", return_value=1400), \
         patch.object(tmp_mod, "final_check", return_value=(True, [])), \
         patch.object(tmp_mod, "verify_autopilot_media_vision", new=AsyncMock(return_value=(True, "ok"))), \
         patch("telethon.utils.pack_bot_file_id", side_effect=[f"fid_{i}" for i in range(1, 10)]), \
         patch("app.core.admission_gate.check_file_belongs_to_multiple_titles", new=AsyncMock(return_value=None)):
        res3 = await pipeline._save_and_publish_anime_episode(
            item=item, title=ser.title, thread_id=7771, series_id=ser.id, season_id=sea.id,
            target_season_num=1, current_ep=3, total_ep_count=3, v_msg=v_msg_3, storage_chat=-1002, downloaded_in_session=0,
        )
        res1 = await pipeline._save_and_publish_anime_episode(
            item=item, title=ser.title, thread_id=7771, series_id=ser.id, season_id=sea.id,
            target_season_num=1, current_ep=1, total_ep_count=3, v_msg=v_msg_1, storage_chat=-1002, downloaded_in_session=1,
        )

    assert res3 == "saved"
    assert res1 == "saved"
    # S1:E3 already in topic -> ONLY uploaded to storage (-1002), NOT topic (-1001)!
    # S1:E1 missing & < E3 -> uploaded to storage + topic AND flagged rebuild!
    topic_uploads = [c for c in uploaded_chats if c[0] == -1001]
    assert len(topic_uploads) == 1
    assert pipeline._topic_needs_rebuild.get(ser.id) is True


@pytest.mark.asyncio
async def test_rebuild_series_topic_in_order_aborts_if_missing_storage_else_forwards_sorted(db_session):
    from scraper.topic_order_guard import rebuild_series_topic_in_order

    src = SourceModel(name="Sorted Series", type="superguruh", chat_id=-1001, topic_id=8881)
    db_session.add(src)
    await db_session.flush()
    ser = SeriesModel(title="Sorted Series", tmdb_id=991200, release_year=2024, source_type="anitoob", source_id=src.id)
    db_session.add(ser)
    await db_session.flush()
    sea2 = SeasonModel(series_id=ser.id, season_number=2, title="2-fasl")
    sea1 = SeasonModel(series_id=ser.id, season_number=1, title="1-fasl")
    db_session.add_all([sea2, sea1])
    await db_session.flush()
    for sea, ep_num, msg_id in [(sea2, 1, 201), (sea1, 2, 102), (sea1, 1, 101)]:
        ep = EpisodeModel(season_id=sea.id, episode_number=ep_num, code=f"ss_{sea.season_number}_{ep_num}", display_code=f"ss_{sea.season_number}_{ep_num}", title=f"{ep_num}-qism")
        db_session.add(ep)
        await db_session.flush()
        db_session.add(EpisodeTranslationModel(episode_id=ep.id, language="O'zbekcha", storage_channel_message_id=msg_id))
    await db_session.commit()

    pipeline = object.__new__(TelethonModeratorPipeline)
    pipeline.client = AsyncMock()
    pipeline._create_topic = AsyncMock(return_value=9999)
    pipeline._delete_topic_safe = AsyncMock()
    forwarded_captions = []

    async def fake_upload(*, video_msg, target_chat, reply_to=None, caption=""):
        forwarded_captions.append((video_msg.id, reply_to, caption))
        return SimpleNamespace(id=7000 + len(forwarded_captions))

    pipeline._upload_video_to_chat = AsyncMock(side_effect=fake_upload)

    # Case A: missing storage msg -> aborts safely!
    pipeline.client.get_messages = AsyncMock(return_value=[SimpleNamespace(id=101, media=object()), None, SimpleNamespace(id=201, media=object())])
    with patch("scraper.topic_order_guard.async_session_factory", new=_make_session_factory(db_session)):
        aborted = await rebuild_series_topic_in_order(pipeline, ser.id, storage_chat=-1002, target_chat=-1001)
    assert aborted is None
    pipeline._create_topic.assert_not_awaited()
    pipeline._delete_topic_safe.assert_not_awaited()

    # Case B: all storage msgs present -> creates new topic 9999, uploads S1E1, S1E2, S2E1 in order, updates topic_id, deletes 8881!
    pipeline.client.get_messages = AsyncMock(
        return_value=[
            SimpleNamespace(id=101, media=object(), video=object()),
            SimpleNamespace(id=102, media=object(), video=object()),
            SimpleNamespace(id=201, media=object(), video=object()),
        ]
    )
    with patch("scraper.topic_order_guard.async_session_factory", new=_make_session_factory(db_session)), \
         patch("scraper.topic_order_guard.asyncio.sleep", new=AsyncMock()):
        new_tid = await rebuild_series_topic_in_order(pipeline, ser.id, storage_chat=-1002, target_chat=-1001)

    assert new_tid == 9999
    assert [x[0] for x in forwarded_captions] == [101, 102, 201]
    await db_session.refresh(src)
    assert src.topic_id == 9999
    pipeline._delete_topic_safe.assert_awaited_once_with(-1001, 8881)


@pytest.mark.asyncio
async def test_run_single_series_blocks_cross_source_mixing_into_uzmovi_topic(db_session):
    src = SourceModel(name="Breaking Bad Uzmovi", type="superguruh", chat_id=-1001, topic_id=3001)
    db_session.add(src)
    await db_session.flush()
    ser = SeriesModel(title="Breaking Bad Uzmovi", tmdb_id=139699, release_year=2008, source_type="uzmovi", source_id=src.id)
    db_session.add(ser)
    await db_session.commit()

    pipeline = object.__new__(TelethonModeratorPipeline)
    pipeline.copy_only = True
    pipeline.notify_user = False
    pipeline.client = AsyncMock()
    pipeline._notify = AsyncMock()
    pipeline._upload_video_to_chat = AsyncMock()
    pipeline.dup_checker = SimpleNamespace(
        check=AsyncMock(return_value=SimpleNamespace(is_duplicate=False, is_incomplete=True, match_type=None, matched_id=ser.id, matched_title=ser.title, reason=None))
    )
    ep_btn = SimpleNamespace(text="1-qism", data=b"ep1")
    card_msg = SimpleNamespace(id=10, text="Breaking Bad", buttons=[[ep_btn]])
    pipeline.client.send_message = AsyncMock(return_value=SimpleNamespace(id=5))
    qm = MagicMock()
    qm.update_status_async = AsyncMock()

    item = QueueItem(
        id="asilmedia_555",
        source="asilmedia",
        source_id="555",
        title="Breaking Bad",
        year=2008,
        media_type="series",
        url="https://asilmedia.org/555",
    )

    with patch.object(tmp_mod, "async_session_factory", new=_make_session_factory(db_session)), \
         patch.object(tmp_mod, "poll_new_messages", new=AsyncMock(return_value=[card_msg])), \
         patch.object(tmp_mod, "QueueManager", return_value=qm), \
         patch.object(tmp_mod.autopilot_engine, "process_incoming_media", return_value=(True, "ok", {})), \
         patch.object(tmp_mod, "enrich_movie_smart", new=AsyncMock(return_value={"title": ser.title, "release_year": 2008, "tmdb_id": 139699, "tmdb_content_type": "tv", "genres": "Drama"})):
        ok = await pipeline.run_single_series(item, target_bot="asilmediabot")

    assert ok is False
    pipeline._upload_video_to_chat.assert_not_awaited()
    assert any(
        c.args[:2] == (item.id, "needs_review") and "cross_source_conflict" in str(c.kwargs.get("error_message", ""))
        for c in qm.update_status_async.await_args_list
    )


@pytest.mark.asyncio
async def test_rebuild_series_topic_via_bot_api_copies_in_order_and_rolls_back_on_error(db_session):
    from scraper.topic_order_guard import rebuild_series_topic_via_bot_api

    src = SourceModel(name="Bot Rebuild", type="superguruh", chat_id=-1001, topic_id=6451)
    db_session.add(src)
    await db_session.flush()
    ser = SeriesModel(
        title="Mob Psycho Test",
        tmdb_id=992000,
        source_type="uzmovi",
        source_id=src.id,
        poster_url="https://api/api/v1/posters/tg/FILEID_POSTER_1234567890",
    )
    db_session.add(ser)
    await db_session.flush()
    sea1 = SeasonModel(series_id=ser.id, season_number=1, title="1-fasl")
    db_session.add(sea1)
    await db_session.flush()
    # Insert out of order (E2 then E1) to confirm strict ascending order rebuild!
    for ep_num, msg_id, sc in [(2, 4432, "3418"), (1, 6807, "4826")]:
        ep = EpisodeModel(season_id=sea1.id, episode_number=ep_num, code=f"c{ep_num}", display_code=f"S1-CH{ep_num}", short_code=sc)
        db_session.add(ep)
        await db_session.flush()
        db_session.add(EpisodeTranslationModel(episode_id=ep.id, language="O'zbekcha", storage_channel_message_id=msg_id))
    await db_session.commit()

    calls = []
    fail_on_second_copy = False

    async def fake_post(client, token, method, payload):
        calls.append((method, dict(payload)))
        if method == "createForumTopic":
            return {"ok": True, "result": {"message_thread_id": 7777}}
        if method == "copyMessage":
            if fail_on_second_copy and payload.get("message_id") == 4432:
                return {"ok": False, "description": "Bad Request: message to copy not found"}
            return {"ok": True, "result": {"message_id": 8000 + len(calls)}}
        if method in ("sendPhoto", "sendMessage"):
            return {"ok": True, "result": {"message_id": 7999}}
        if method == "deleteForumTopic":
            return {"ok": True, "result": True}
        return {"ok": True, "result": {}}

    # Case A: mid-rebuild copyMessage failure -> rolls back topic 7777 and preserves old topic 6451
    fail_on_second_copy = True
    with patch("scraper.topic_order_guard.async_session_factory", new=_make_session_factory(db_session)), \
         patch("scraper.topic_order_guard._bot_api_post", side_effect=fake_post), \
         patch("scraper.topic_order_guard.asyncio.sleep", new=AsyncMock()):
        res_fail = await rebuild_series_topic_via_bot_api(ser.id, bot_token="tok", storage_chat=-1002, target_chat=-1001)

    assert res_fail is None
    await db_session.refresh(src)
    assert src.topic_id == 6451
    assert ("deleteForumTopic", {"chat_id": -1001, "message_thread_id": 7777}) in calls

    # Case B: clean rebuild -> copies 6807 (E1) then 4432 (E2), updates topic_id=7777, deletes old 6451
    calls.clear()
    fail_on_second_copy = False
    with patch("scraper.topic_order_guard.async_session_factory", new=_make_session_factory(db_session)), \
         patch("scraper.topic_order_guard._bot_api_post", side_effect=fake_post), \
         patch("scraper.topic_order_guard.asyncio.sleep", new=AsyncMock()):
        res_ok = await rebuild_series_topic_via_bot_api(ser.id, bot_token="tok", storage_chat=-1002, target_chat=-1001)

    assert res_ok == 7777
    copied_mids = [p["message_id"] for m, p in calls if m == "copyMessage"]
    assert copied_mids == [6807, 4432]
    await db_session.refresh(src)
    assert src.topic_id == 7777
    assert ("deleteForumTopic", {"chat_id": -1001, "message_thread_id": 6451}) in calls
