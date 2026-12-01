from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from scraper.queue_manager import QueueItem
import scraper.telethon_moderator_pipeline as tmp_mod
from scraper.telethon_moderator_pipeline import TelethonModeratorPipeline


class _SessionCtx:
    def __init__(self, session):
        self._session = session

    async def __aenter__(self):
        return self._session

    async def __aexit__(self, exc_type, exc, tb):
        return False


def _build_pipeline_and_item():
    pipeline = object.__new__(TelethonModeratorPipeline)
    pipeline.copy_only = True
    pipeline.notify_user = False
    pipeline.client = AsyncMock()
    pipeline.dup_checker = SimpleNamespace(
        check=AsyncMock(
            return_value=SimpleNamespace(
                match_type="exact",
                is_duplicate=True,
                is_incomplete=True,
                matched_id=10,
                matched_title="Gleypnir",
                reason="incomplete",
            )
        )
    )
    pipeline.verifier = SimpleNamespace(
        extract_frames_from_message=AsyncMock(return_value=[]),
        verify_content=AsyncMock(return_value={}),
    )
    pipeline._create_topic = AsyncMock(return_value=300)
    pipeline._delete_topic_safe = AsyncMock()
    pipeline._notify = AsyncMock()
    pipeline._download_video = AsyncMock()
    pipeline._reopen_series_episodes_card = AsyncMock(
        side_effect=lambda **kwargs: (kwargs["card_msg"], kwargs["episodes_grid_msg_id"])
    )
    pipeline.safe_click = AsyncMock(return_value=(True, 0))

    storage_msg = SimpleNamespace(
        id=9001,
        text="Gleypnir 13-qism",
        buttons=None,
        media=object(),
        file=SimpleNamespace(duration=1436, size=209 * 1024 * 1024, name="Gleypnir_ep13.mp4"),
        document=None,
        video=SimpleNamespace(duration=1436),
    )
    bot_video_msg = SimpleNamespace(
        id=5013,
        text="Gleypnir 13-qism",
        buttons=None,
        media=object(),
        file=SimpleNamespace(duration=1436, size=209 * 1024 * 1024, name="Gleypnir_ep13.mp4"),
        document=None,
        video=SimpleNamespace(duration=1436),
    )

    ep_btn = SimpleNamespace(text="13", data=b"ep_13")
    card_msg = SimpleNamespace(id=1001, text="Gleypnir", buttons=[[ep_btn]])
    pipeline.client.send_message = AsyncMock(return_value=SimpleNamespace(id=1000))
    pipeline.client.get_messages = AsyncMock(return_value=card_msg)

    upload_calls = []

    async def _fake_upload(video_msg, target_chat, reply_to=None, caption=None):
        upload_calls.append({"target_chat": target_chat, "reply_to": reply_to})
        return storage_msg

    pipeline._upload_video_to_chat = AsyncMock(side_effect=_fake_upload)
    pipeline.client.edit_message = AsyncMock()

    item = QueueItem(
        id="anitoob_42",
        source="anitoob",
        source_id="42",
        title="Gleypnir",
        year=2020,
        media_type="series",
        url="https://anitoob.uz/42",
        status="queued",
    )
    return pipeline, item, card_msg, bot_video_msg, storage_msg, upload_calls


def _common_patches(session, series_repo, series_service, card_msg, bot_video_msg, mock_qm):
    return (
        patch.object(tmp_mod, "AUTO_TOPIC_CHAT_ID", -100111),
        patch.object(tmp_mod, "STORAGE_CHANNEL_ID", -100222),
        patch.object(tmp_mod, "async_session_factory", return_value=_SessionCtx(session)),
        patch.object(tmp_mod, "SeriesRepository", return_value=series_repo),
        patch.object(tmp_mod, "SeriesService", return_value=series_service),
        patch.object(tmp_mod, "QueueManager", return_value=mock_qm),
        patch.object(tmp_mod, "poll_new_messages", side_effect=[[card_msg], [bot_video_msg], [bot_video_msg]]),
        patch.object(
            tmp_mod,
            "enrich_movie_smart",
            new=AsyncMock(
                return_value={
                    "title": "Gleypnir",
                    "release_year": 2020,
                    "original_title": "Gleipnir",
                    "tmdb_id": 999,
                    "description": "Anime",
                    "genres": "Animatsiya",
                    "tmdb_content_type": "series",
                }
            ),
        ),
        patch.object(tmp_mod.autopilot_engine, "process_incoming_media", return_value=(True, "ok", {})),
        patch.object(tmp_mod, "final_check", return_value=(True, [])),
        patch.object(tmp_mod, "verify_autopilot_media_vision", new=AsyncMock(return_value=(True, ""))),
        patch.object(tmp_mod, "record_rejection", new=AsyncMock()),
        patch.object(tmp_mod, "promote_to_published", new=AsyncMock()),
        patch.object(tmp_mod, "delete_cache_pattern", new=AsyncMock()),
        patch("asyncio.sleep", new=AsyncMock()),
    )


@pytest.mark.asyncio
async def test_multi_defect_skips_before_topic_upload_and_marks_failed():
    pipeline, item, card_msg, bot_video_msg, _, upload_calls = _build_pipeline_and_item()

    session = AsyncMock()
    session.commit = AsyncMock()
    session.get = AsyncMock(return_value=None)
    session.execute = AsyncMock(return_value=SimpleNamespace(scalar_one_or_none=lambda: None))

    db_series = SimpleNamespace(id=10, source_id=5, is_18_plus=False, source=SimpleNamespace(topic_id=300))
    series_repo = SimpleNamespace(
        get_seasons_by_series=AsyncMock(return_value=[SimpleNamespace(id=20, season_number=1)]),
        get_season_by_id=AsyncMock(return_value=SimpleNamespace(id=20, episodes=[])),
        add_episode_translation=AsyncMock(),
    )
    series_service = SimpleNamespace(
        get_series_by_id=AsyncMock(return_value=db_series),
        create_episode=AsyncMock(),
    )
    mock_qm = SimpleNamespace(
        update_status=MagicMock(),
        update_status_async=AsyncMock(),
    )

    patches = _common_patches(session, series_repo, series_service, card_msg, bot_video_msg, mock_qm)
    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], patches[7], patches[8], patches[9], patches[10], patches[11], patches[12], patches[13], patches[14], \
         patch("app.core.admission_gate.check_file_belongs_to_multiple_titles", new=AsyncMock(return_value={"code": "multi_title", "message": "dup"})):
        ok = await pipeline.run_single_series(item, target_bot="anitoob_bot")

    assert ok is False
    topic_uploads = [c for c in upload_calls if c["target_chat"] == -100111]
    assert topic_uploads == [], f"Should NEVER upload to topic when multi_defect rejects: {upload_calls}"
    storage_uploads = [c for c in upload_calls if c["target_chat"] == -100222]
    assert len(storage_uploads) == 1, f"Pass 2 must not retry permanently rejected episode: {upload_calls}"
    mock_qm.update_status_async.assert_awaited_with("anitoob_42", "failed", error_message="file_belongs_to_multiple_titles")


@pytest.mark.asyncio
async def test_existing_episode_with_translation_skips_before_topic_upload_and_marks_already_exists():
    pipeline, item, card_msg, bot_video_msg, _, upload_calls = _build_pipeline_and_item()

    session = AsyncMock()
    session.commit = AsyncMock()
    session.get = AsyncMock(return_value=None)
    # 1st execute: dup_ep_stmt -> ep id 99; 2nd execute: translation exists -> tr id 555
    session.execute = AsyncMock(
        side_effect=[
            SimpleNamespace(scalar_one_or_none=lambda: 99),
            SimpleNamespace(scalar_one_or_none=lambda: 555),
        ]
    )

    db_series = SimpleNamespace(id=10, source_id=5, is_18_plus=False, source=SimpleNamespace(topic_id=300))
    series_repo = SimpleNamespace(
        get_seasons_by_series=AsyncMock(return_value=[SimpleNamespace(id=20, season_number=1)]),
        get_season_by_id=AsyncMock(return_value=SimpleNamespace(id=20, episodes=[])),
        add_episode_translation=AsyncMock(),
    )
    series_service = SimpleNamespace(
        get_series_by_id=AsyncMock(return_value=db_series),
        create_episode=AsyncMock(),
    )
    mock_qm = SimpleNamespace(
        update_status=MagicMock(),
        update_status_async=AsyncMock(),
    )

    patches = _common_patches(session, series_repo, series_service, card_msg, bot_video_msg, mock_qm)
    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], patches[7], patches[8], patches[9], patches[10], patches[11], patches[12], patches[13], patches[14], \
         patch("app.core.admission_gate.check_file_belongs_to_multiple_titles", new=AsyncMock(return_value=None)):
        ok = await pipeline.run_single_series(item, target_bot="anitoob_bot")

    assert ok is False
    topic_uploads = [c for c in upload_calls if c["target_chat"] == -100111]
    assert topic_uploads == [], f"Existing translated episode must NOT upload to topic: {upload_calls}"
    storage_uploads = [c for c in upload_calls if c["target_chat"] == -100222]
    assert len(storage_uploads) == 1
    mock_qm.update_status_async.assert_awaited_with(
        "anitoob_42", "already_exists", error_message="Barcha qismlar allaqachon mavjud"
    )


@pytest.mark.asyncio
async def test_orphan_episode_without_translation_attaches_translation_and_marks_published():
    pipeline, item, card_msg, bot_video_msg, _, upload_calls = _build_pipeline_and_item()

    orphan_ep = SimpleNamespace(id=99, episode_number=13, code="13013", display_code="13013")
    session = AsyncMock()
    session.commit = AsyncMock()
    session.get = AsyncMock(return_value=orphan_ep)
    # 1st execute: dup_ep_stmt -> ep id 99; 2nd execute: translation check -> None (orphan!)
    session.execute = AsyncMock(
        side_effect=[
            SimpleNamespace(scalar_one_or_none=lambda: 99),
            SimpleNamespace(scalar_one_or_none=lambda: None),
        ]
    )

    db_series = SimpleNamespace(id=10, source_id=5, is_18_plus=False, source=SimpleNamespace(topic_id=300))
    series_repo = SimpleNamespace(
        get_seasons_by_series=AsyncMock(return_value=[SimpleNamespace(id=20, season_number=1)]),
        get_season_by_id=AsyncMock(return_value=SimpleNamespace(id=20, episodes=[])),
        add_episode_translation=AsyncMock(),
    )
    series_service = SimpleNamespace(
        get_series_by_id=AsyncMock(return_value=db_series),
        create_episode=AsyncMock(),
    )
    mock_qm = SimpleNamespace(
        update_status=MagicMock(),
        update_status_async=AsyncMock(),
    )

    patches = _common_patches(session, series_repo, series_service, card_msg, bot_video_msg, mock_qm)
    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], patches[7], patches[8], patches[9], patches[10], patches[11], patches[12], patches[13], patches[14], \
         patch("app.core.admission_gate.check_file_belongs_to_multiple_titles", new=AsyncMock(return_value=None)):
        ok = await pipeline.run_single_series(item, target_bot="anitoob_bot")

    assert ok is True
    topic_uploads = [c for c in upload_calls if c["target_chat"] == -100111]
    assert len(topic_uploads) == 1
    series_service.create_episode.assert_not_awaited()
    series_repo.add_episode_translation.assert_awaited_once()
    mock_qm.update_status_async.assert_awaited_with(
        "anitoob_42",
        "published",
        topic_chat_id=-100111,
        topic_id=300,
        media_id=10,
    )
