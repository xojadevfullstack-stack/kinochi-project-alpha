from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from scraper.queue_manager import QueueItem
import scraper.telethon_moderator_pipeline as tmp_mod
from scraper.telethon_moderator_pipeline import (
    TelethonModeratorPipeline,
    matches_episode,
)


class _SessionCtx:
    def __init__(self, session):
        self._session = session

    async def __aenter__(self):
        return self._session

    async def __aexit__(self, exc_type, exc, tb):
        return False


def _make_mock_session(series_id: int):
    session = AsyncMock()
    session.commit = AsyncMock()
    session.flush = AsyncMock()
    session.add = MagicMock()
    session.delete = AsyncMock()
    session.get = AsyncMock(
        return_value=SimpleNamespace(
            id=series_id,
            tmdb_id=777,
            poster_url="https://img/p.jpg",
            publish_status="published",
            source=SimpleNamespace(topic_id=901),
            source_id=1,
        )
    )
    session.execute = AsyncMock(
        return_value=SimpleNamespace(
            scalar_one_or_none=lambda: None,
            scalars=lambda: SimpleNamespace(first=lambda: None, all=lambda: []),
        )
    )
    return session


def test_matches_episode_rejects_mismatched_numeric_and_s01e04_filenames():
    msg_ep4_plain = SimpleNamespace(
        file=SimpleNamespace(name="Avatar_04.mp4"),
        text="",
        caption="",
    )
    msg_ep4_s01e04 = SimpleNamespace(
        file=SimpleNamespace(name="Avatar.S01E04.720p.mkv"),
        text="",
        caption="",
    )
    msg_ep1_plain = SimpleNamespace(
        file=SimpleNamespace(name="Avatar_01.mp4"),
        text="",
        caption="",
    )
    msg_year_2024 = SimpleNamespace(
        file=SimpleNamespace(name="Film_2024_HD.mp4"),
        text="",
        caption="",
    )
    assert matches_episode(msg_ep4_plain, ep_num=1, total_eps=20) is False
    assert matches_episode(msg_ep4_s01e04, ep_num=1, total_eps=20) is False
    assert matches_episode(msg_ep1_plain, ep_num=1, total_eps=20) is True
    assert matches_episode(msg_year_2024, ep_num=1, total_eps=12) is True


@pytest.mark.asyncio
async def test_anitoob_new_series_aborts_when_s1_e1_rejected_and_never_tries_ep2():
    pipeline = object.__new__(TelethonModeratorPipeline)
    pipeline.copy_only = True
    pipeline.notify_user = False
    pipeline.client = AsyncMock()
    pipeline.handle_sponsor_lock = AsyncMock(return_value=None)
    pipeline.safe_click = AsyncMock(return_value=(True, 0))
    pipeline._create_topic = AsyncMock(return_value=901)
    pipeline._delete_topic_safe = AsyncMock()
    pipeline._notify = AsyncMock()
    pipeline._validate_and_pre_check = AsyncMock(return_value=True)
    pipeline.dup_checker = SimpleNamespace(
        check=AsyncMock(
            return_value=SimpleNamespace(
                is_duplicate=False,
                is_incomplete=False,
                matched_type=None,
                matched_id=None,
                matched_title=None,
            )
        )
    )
    pipeline.verifier = SimpleNamespace(
        extract_frames_from_message=AsyncMock(return_value=[]),
        verify_content=AsyncMock(return_value={}),
    )

    btn_watch = SimpleNamespace(text="Tomosha qilish", data=b"watch")
    card_msg = SimpleNamespace(
        id=100,
        text="Nomi: Taqdir\nQismi: 3\nYili: 2024\nJanri: Animatsiya",
        message="",
        buttons=[[btn_watch]],
    )
    ep1_msg = SimpleNamespace(
        id=201,
        text="1-qism",
        message="1-qism",
        buttons=None,
        media=object(),
        file=SimpleNamespace(duration=1400, size=200 * 1024 * 1024, name="ep1.mp4"),
        document=object(),
        video=SimpleNamespace(duration=1400),
    )
    ep2_msg = SimpleNamespace(
        id=202,
        text="2-qism",
        message="2-qism",
        buttons=None,
        media=object(),
        file=SimpleNamespace(duration=1400, size=200 * 1024 * 1024, name="ep2.mp4"),
        document=object(),
        video=SimpleNamespace(duration=1400),
    )

    pipeline.client.send_message = AsyncMock(return_value=SimpleNamespace(id=99))
    pipeline.client.send_file = AsyncMock()
    pipeline.client.get_messages = AsyncMock(return_value=[ep1_msg, ep2_msg])
    pipeline._upload_video_to_chat = AsyncMock(return_value=ep1_msg)

    saved_calls = []

    async def _fake_save(**kwargs):
        saved_calls.append(kwargs["current_ep"])
        return "rejected"

    pipeline._save_and_publish_anime_episode = AsyncMock(side_effect=_fake_save)

    session = _make_mock_session(501)
    series_repo = SimpleNamespace(
        get_series_with_seasons=AsyncMock(return_value=None),
        get_episodes_by_season=AsyncMock(return_value=[]),
    )
    series_service = SimpleNamespace(
        create_series=AsyncMock(return_value=SimpleNamespace(id=501)),
        create_season=AsyncMock(return_value=SimpleNamespace(id=601)),
    )
    mock_qm = SimpleNamespace(update_status=MagicMock(), update_status_async=AsyncMock())
    item = QueueItem(
        id="anitoob_99",
        source="anitoob",
        source_id="99",
        title="Taqdir",
        year=2024,
        media_type="series",
        url="https://anitoob.uz/99",
        status="queued",
    )

    with patch.object(tmp_mod, "AUTO_TOPIC_CHAT_ID", -100111), \
         patch.object(tmp_mod, "STORAGE_CHANNEL_ID", -100222), \
         patch.object(tmp_mod, "async_session_factory", return_value=_SessionCtx(session)), \
         patch.object(tmp_mod, "SeriesRepository", return_value=series_repo), \
         patch.object(tmp_mod, "SeriesService", return_value=series_service), \
         patch.object(tmp_mod, "QueueManager", return_value=mock_qm), \
         patch.object(tmp_mod, "poll_new_messages", side_effect=[[card_msg], [ep1_msg, ep2_msg]]), \
         patch.object(
             tmp_mod,
             "enrich_movie_smart",
             new=AsyncMock(
                 return_value={
                     "title": "Taqdir",
                     "release_year": 2024,
                     "tmdb_id": 8881,
                     "description": "Anime",
                     "genres": "Animatsiya",
                     "poster_url": "https://img.example/p.jpg",
                 }
             ),
         ), \
         patch.object(tmp_mod, "localize_media_poster_safe", new=AsyncMock()), \
         patch.object(tmp_mod, "delete_cache_pattern", new=AsyncMock()), \
         patch("asyncio.sleep", new=AsyncMock()):
        ok = await pipeline.run_anitoob_anime(item)

    assert ok is False
    assert saved_calls == [1], f"Episode 2 must NEVER run when S1:E1 is rejected: {saved_calls}"
    pipeline._delete_topic_safe.assert_awaited_once()
    assert mock_qm.update_status_async.await_args_list[-1].args[1] == "failed"


@pytest.mark.asyncio
async def test_animeelar_new_series_aborts_when_s1_e1_missing_video():
    pipeline = object.__new__(TelethonModeratorPipeline)
    pipeline.copy_only = True
    pipeline.notify_user = False
    pipeline.client = AsyncMock()
    pipeline.handle_sponsor_lock = AsyncMock(return_value=None)
    pipeline.safe_click = AsyncMock(return_value=(True, 0))
    pipeline._create_topic = AsyncMock(return_value=902)
    pipeline._delete_topic_safe = AsyncMock()
    pipeline._notify = AsyncMock()
    pipeline._validate_and_pre_check = AsyncMock(return_value=True)
    pipeline.dup_checker = SimpleNamespace(
        check=AsyncMock(
            return_value=SimpleNamespace(
                is_duplicate=False,
                is_incomplete=False,
                matched_type=None,
                matched_id=None,
                matched_title=None,
            )
        )
    )

    btn_watch = SimpleNamespace(text="YUKLAB OLISH", data=b"yuklanolish=55")
    card_msg = SimpleNamespace(
        id=100,
        text="Nomi: Abadiy\nQismi: 3\nYili: 2023\nJanri: Animatsiya",
        message="",
        buttons=[[btn_watch]],
    )
    ep1_msg = SimpleNamespace(
        id=201,
        text="1-qism",
        message="1-qism",
        buttons=[[SimpleNamespace(text="2", data=b"ep=2=")]],
        media=object(),
        file=SimpleNamespace(duration=1400, size=200 * 1024 * 1024, name="ep1.mp4"),
        document=object(),
        video=SimpleNamespace(duration=1400),
    )
    ep2_msg = SimpleNamespace(
        id=202,
        text="2-qism",
        message="2-qism",
        buttons=None,
        media=object(),
        file=SimpleNamespace(duration=1400, size=200 * 1024 * 1024, name="ep2.mp4"),
        document=object(),
        video=SimpleNamespace(duration=1400),
    )

    pipeline.client.send_message = AsyncMock(return_value=SimpleNamespace(id=99))
    pipeline.client.send_file = AsyncMock()
    pipeline.client.get_messages = AsyncMock(return_value=card_msg)
    saved_animeelar_eps = []

    async def _fake_save_animeelar(**kwargs):
        saved_animeelar_eps.append(kwargs["current_ep"])
        return "rejected" if kwargs["current_ep"] == 1 else "saved"

    pipeline._save_and_publish_anime_episode = AsyncMock(side_effect=_fake_save_animeelar)

    session = _make_mock_session(502)
    series_repo = SimpleNamespace(
        get_series_with_seasons=AsyncMock(return_value=None),
        get_episodes_by_season=AsyncMock(return_value=[]),
    )
    series_service = SimpleNamespace(
        create_series=AsyncMock(return_value=SimpleNamespace(id=502)),
        create_season=AsyncMock(return_value=SimpleNamespace(id=602)),
    )
    mock_qm = SimpleNamespace(update_status=MagicMock(), update_status_async=AsyncMock())
    item = QueueItem(
        id="animeelar_55",
        source="animeelar",
        source_id="55",
        title="Abadiy",
        year=2023,
        media_type="series",
        url="https://t.me/Animeelar_Bot?start=55",
        status="queued",
    )

    with patch.object(tmp_mod, "AUTO_TOPIC_CHAT_ID", -100111), \
         patch.object(tmp_mod, "STORAGE_CHANNEL_ID", -100222), \
         patch.object(tmp_mod, "async_session_factory", return_value=_SessionCtx(session)), \
         patch.object(tmp_mod, "SeriesRepository", return_value=series_repo), \
         patch.object(tmp_mod, "SeriesService", return_value=series_service), \
         patch.object(tmp_mod, "QueueManager", return_value=mock_qm), \
         patch.object(tmp_mod, "poll_new_messages", side_effect=[[card_msg], [ep1_msg], [ep2_msg]]), \
         patch.object(
             tmp_mod,
             "enrich_movie_smart",
             new=AsyncMock(
                 return_value={
                     "title": "Abadiy",
                     "release_year": 2023,
                     "tmdb_id": 8882,
                     "description": "Anime",
                     "genres": "Animatsiya",
                     "poster_url": "https://img.example/p.jpg",
                 }
             ),
         ), \
         patch.object(tmp_mod, "localize_media_poster_safe", new=AsyncMock()), \
         patch.object(tmp_mod, "delete_cache_pattern", new=AsyncMock()), \
         patch("asyncio.sleep", new=AsyncMock()):
        ok = await pipeline.run_animeelar_anime(item)

    assert ok is False
    assert saved_animeelar_eps == [1], f"Animeelar must abort at S1:E1 reject, got {saved_animeelar_eps}"
    pipeline._delete_topic_safe.assert_awaited_once()
    assert mock_qm.update_status_async.await_args_list[-1].args[1] == "failed"


@pytest.mark.asyncio
async def test_anitoob_new_series_localizes_poster_and_fetches_missing_year():
    pipeline = object.__new__(TelethonModeratorPipeline)
    pipeline.copy_only = True
    pipeline.notify_user = False
    pipeline.client = AsyncMock()
    pipeline.handle_sponsor_lock = AsyncMock(return_value=None)
    pipeline.safe_click = AsyncMock(return_value=(True, 0))
    pipeline._create_topic = AsyncMock(return_value=903)
    pipeline._delete_topic_safe = AsyncMock()
    pipeline._notify = AsyncMock()
    pipeline._validate_and_pre_check = AsyncMock(return_value=True)
    pipeline.dup_checker = SimpleNamespace(
        check=AsyncMock(
            return_value=SimpleNamespace(
                is_duplicate=False,
                is_incomplete=False,
                matched_type=None,
                matched_id=None,
                matched_title=None,
            )
        )
    )

    btn_watch = SimpleNamespace(text="Tomosha qilish", data=b"watch")
    card_msg = SimpleNamespace(
        id=100,
        text="Nomi: Ragnarok\nQismi: 2",
        message="",
        buttons=[[btn_watch]],
    )
    ep1_msg = SimpleNamespace(
        id=201,
        text="1-qism",
        message="1-qism",
        buttons=None,
        media=object(),
        file=SimpleNamespace(duration=1400, size=200 * 1024 * 1024, name="ep1.mp4"),
        document=object(),
        video=SimpleNamespace(duration=1400),
    )
    ep2_msg = SimpleNamespace(
        id=202,
        text="2-qism",
        message="2-qism",
        buttons=None,
        media=object(),
        file=SimpleNamespace(duration=1400, size=200 * 1024 * 1024, name="ep2.mp4"),
        document=object(),
        video=SimpleNamespace(duration=1400),
    )
    pipeline.client.send_message = AsyncMock(return_value=SimpleNamespace(id=99))
    pipeline.client.send_file = AsyncMock()
    pipeline.client.get_messages = AsyncMock(return_value=[ep1_msg, ep2_msg])
    pipeline._save_and_publish_anime_episode = AsyncMock(side_effect=["saved", "saved"])

    session = _make_mock_session(503)
    series_repo = SimpleNamespace(
        get_series_with_seasons=AsyncMock(return_value=None),
        get_episodes_by_season=AsyncMock(return_value=[]),
    )
    series_service = SimpleNamespace(
        create_series=AsyncMock(return_value=SimpleNamespace(id=503)),
        create_season=AsyncMock(return_value=SimpleNamespace(id=603)),
    )
    mock_qm = SimpleNamespace(update_status=MagicMock(), update_status_async=AsyncMock())
    item = QueueItem(
        id="anitoob_12",
        source="anitoob",
        source_id="12",
        title="Ragnarok",
        year=None,
        media_type="series",
        url="https://anitoob.uz/12",
        status="queued",
    )

    mock_fetch_html = AsyncMock(
        return_value={"year": 2021, "genres": ["Jangari"], "description": "Html desc"}
    )
    mock_enrich = AsyncMock(
        return_value={
            "title": "Ragnarok",
            "release_year": 2021,
            "tmdb_id": 777,
            "description": "Uzbek desc",
            "genres": "Jangari",
            "poster_url": "https://img.example/en.jpg",
        }
    )
    mock_loc = AsyncMock(return_value="local.jpg")

    with patch.object(tmp_mod, "AUTO_TOPIC_CHAT_ID", -100111), \
         patch.object(tmp_mod, "STORAGE_CHANNEL_ID", -100222), \
         patch.object(tmp_mod, "async_session_factory", return_value=_SessionCtx(session)), \
         patch.object(tmp_mod, "SeriesRepository", return_value=series_repo), \
         patch.object(tmp_mod, "SeriesService", return_value=series_service), \
         patch.object(tmp_mod, "QueueManager", return_value=mock_qm), \
         patch.object(tmp_mod, "poll_new_messages", side_effect=[[card_msg], [ep1_msg, ep2_msg]]), \
         patch("scraper.anitoob_parser.get_anitoob_catalog", return_value={}), \
         patch("scraper.anitoob_parser.fetch_anitoob_metadata_async", new=mock_fetch_html), \
         patch.object(tmp_mod, "enrich_movie_smart", new=mock_enrich), \
         patch.object(tmp_mod, "localize_media_poster_safe", new=mock_loc), \
         patch.object(tmp_mod, "delete_cache_pattern", new=AsyncMock()), \
         patch("asyncio.sleep", new=AsyncMock()):
        ok = await pipeline.run_anitoob_anime(item)

    assert ok is True
    mock_fetch_html.assert_awaited()
    assert mock_enrich.await_args.kwargs.get("year") == 2021
    mock_loc.assert_awaited_once_with(
        "series",
        503,
        tmdb_id=777,
        poster_url="https://img.example/en.jpg",
    )


@pytest.mark.asyncio
async def test_run_single_series_stops_sequentially_on_gap_without_pass2_and_localizes_poster():
    pipeline = object.__new__(TelethonModeratorPipeline)
    pipeline.copy_only = True
    pipeline.notify_user = False
    pipeline.client = AsyncMock()
    pipeline.dup_checker = SimpleNamespace(
        check=AsyncMock(
            return_value=SimpleNamespace(
                match_type=None,
                is_duplicate=False,
                is_incomplete=False,
                matched_id=None,
                matched_title=None,
                reason=None,
            )
        )
    )
    pipeline.verifier = SimpleNamespace(
        extract_frames_from_message=AsyncMock(return_value=[]),
        verify_content=AsyncMock(return_value={}),
    )
    pipeline._create_topic = AsyncMock(return_value=400)
    pipeline._delete_topic_safe = AsyncMock()
    pipeline._notify = AsyncMock()
    pipeline._download_video = AsyncMock()
    pipeline._validate_and_pre_check = AsyncMock(return_value=True)
    pipeline.safe_click = AsyncMock(return_value=(True, 0))

    ep1_btn = SimpleNamespace(text="1", data=b"ep_1")
    ep2_btn = SimpleNamespace(text="2", data=b"ep_2")
    ep3_btn = SimpleNamespace(text="3", data=b"ep_3")
    card_msg = SimpleNamespace(id=1001, text="Avatar", buttons=[[ep1_btn, ep2_btn, ep3_btn]])
    pipeline._reopen_series_episodes_card = AsyncMock(return_value=(card_msg, card_msg.id))

    ep1_vid = SimpleNamespace(
        id=5001,
        text="Avatar 1-qism",
        buttons=None,
        media=object(),
        file=SimpleNamespace(duration=1400, size=150 * 1024 * 1024, name="Avatar_01.mp4"),
        document=None,
        video=SimpleNamespace(duration=1400),
    )
    async def _empty_iter(*args, **kwargs):
        if False:
            yield None

    pipeline.client.send_message = AsyncMock(return_value=SimpleNamespace(id=1000))
    pipeline.client.get_messages = AsyncMock(return_value=card_msg)
    pipeline.client.iter_messages = MagicMock(side_effect=_empty_iter)
    pipeline.client.send_file = AsyncMock()

    uploaded_episodes = []

    async def _fake_upload(video_msg, target_chat, reply_to=None, caption=None):
        uploaded_episodes.append((target_chat, caption or ""))
        return ep1_vid

    pipeline._upload_video_to_chat = AsyncMock(side_effect=_fake_upload)

    session = _make_mock_session(701)
    series_repo = SimpleNamespace(
        get_seasons_by_series=AsyncMock(return_value=[]),
        get_season_by_id=AsyncMock(return_value=None),
        add_episode_translation=AsyncMock(),
    )
    series_service = SimpleNamespace(
        create_series=AsyncMock(return_value=SimpleNamespace(id=701)),
        create_season=AsyncMock(return_value=SimpleNamespace(id=801)),
        create_episode=AsyncMock(return_value=SimpleNamespace(id=901, code="e_901", display_code="e_901")),
        get_series_by_id=AsyncMock(return_value=SimpleNamespace(id=701, source_id=1, is_18_plus=False, publish_status="published")),
    )
    mock_qm = SimpleNamespace(update_status=MagicMock(), update_status_async=AsyncMock())
    mock_loc = AsyncMock(return_value="local.jpg")

    item = QueueItem(
        id="uzmovi_701",
        source="uzmovi",
        source_id="701",
        title="Avatar",
        year=2005,
        media_type="series",
        url="https://uzmovi.com/701",
        status="queued",
    )

    # poll calls: [card_msg], [ep1_vid], then ep2 attempts x3 all empty -> no ep3 should ever be tried!
    with patch.object(tmp_mod, "AUTO_TOPIC_CHAT_ID", -100111), \
         patch.object(tmp_mod, "STORAGE_CHANNEL_ID", -100222), \
         patch.object(tmp_mod, "async_session_factory", return_value=_SessionCtx(session)), \
         patch.object(tmp_mod, "SeriesRepository", return_value=series_repo), \
         patch.object(tmp_mod, "SeriesService", return_value=series_service), \
         patch.object(tmp_mod, "QueueManager", return_value=mock_qm), \
         patch.object(tmp_mod, "poll_new_messages", side_effect=[[card_msg], [ep1_vid], [], [], [], [ep1_vid]]), \
         patch.object(
             tmp_mod,
             "enrich_movie_smart",
             new=AsyncMock(
                 return_value={
                     "title": "Avatar",
                     "release_year": 2005,
                     "original_title": "Avatar",
                     "tmdb_id": 246,
                     "description": "Anime",
                     "genres": "Animatsiya",
                     "poster_url": "https://img.example/av.jpg",
                     "tmdb_content_type": "series",
                 }
             ),
         ), \
         patch.object(tmp_mod, "localize_media_poster_safe", new=mock_loc), \
         patch.object(tmp_mod.autopilot_engine, "process_incoming_media", return_value=(True, "ok", {})), \
         patch.object(tmp_mod, "final_check", return_value=(True, [])), \
         patch.object(tmp_mod, "verify_autopilot_media_vision", new=AsyncMock(return_value=(True, ""))), \
         patch.object(tmp_mod, "record_rejection", new=AsyncMock()), \
         patch.object(tmp_mod, "promote_to_published", new=AsyncMock()), \
         patch.object(tmp_mod, "delete_cache_pattern", new=AsyncMock()), \
         patch("app.core.admission_gate.check_file_belongs_to_multiple_titles", new=AsyncMock(return_value=None)), \
         patch("asyncio.sleep", new=AsyncMock()):
        ok = await pipeline.run_single_series(item, target_bot="UzmovieTV_Bot")

    assert ok is True
    # Must stop when ep2 fails so ep3 is NEVER uploaded ahead of ep2, and Pass-2 never re-tries
    assert len(uploaded_episodes) == 2  # 1 storage + 1 topic for ep1 only
    assert "2-Qism" not in str(uploaded_episodes) and "3-Qism" not in str(uploaded_episodes)
    mock_loc.assert_awaited_once_with(
        "series",
        701,
        tmdb_id=246,
        poster_url="https://img.example/av.jpg",
    )
