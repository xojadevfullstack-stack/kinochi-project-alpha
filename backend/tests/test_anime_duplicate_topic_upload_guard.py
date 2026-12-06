from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from app.infrastructure.db.short_code_alloc import next_global_short_code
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


def _make_anitoob_pipeline(existing_ep_nums, card_ep_count=12):
    pipeline = object.__new__(TelethonModeratorPipeline)
    pipeline.copy_only = True
    pipeline.notify_user = False
    pipeline.client = AsyncMock()
    pipeline.handle_sponsor_lock = AsyncMock(return_value=None)
    pipeline.safe_click = AsyncMock(return_value=(True, 0))
    pipeline._create_topic = AsyncMock(return_value=77)
    pipeline._delete_topic_safe = AsyncMock()
    pipeline._notify = AsyncMock()
    pipeline.verifier = SimpleNamespace(
        extract_frames_from_message=AsyncMock(return_value=[]),
        verify_content=AsyncMock(return_value={}),
    )
    pipeline.dup_checker = SimpleNamespace(
        check=AsyncMock(
            return_value=SimpleNamespace(
                is_duplicate=True,
                is_incomplete=True,
                matched_type="series",
                matched_id=1020,
                matched_title="Po'lat alximik: Birodarlik",
            )
        )
    )

    btn_watch = SimpleNamespace(text="Tomosha qilish", data=b"watch")
    btn_11 = SimpleNamespace(text="11", data=b"ep_11")
    card_msg = SimpleNamespace(
        id=100,
        text=f"Nomi: Po'lat alximik: Birodarlik\nQismi: {card_ep_count}\nYili: 2009\nKod: 4",
        message="",
        buttons=[[btn_watch]],
        click=AsyncMock(),
    )
    ep11_msg = SimpleNamespace(
        id=211,
        text="11-qism",
        message="11-qism",
        buttons=[[btn_11]],
        media=object(),
        file=SimpleNamespace(duration=1469, size=463 * 1024 * 1024, name="alximik_11.mp4"),
        document=object(),
        video=SimpleNamespace(duration=1469),
    )
    storage_msg = SimpleNamespace(
        id=9011,
        text="11-qism",
        message="11-qism",
        buttons=None,
        media=object(),
        file=SimpleNamespace(duration=1469, size=463 * 1024 * 1024, name="alximik_11.mp4"),
        document=object(),
        video=SimpleNamespace(duration=1469),
    )

    pipeline.client.send_message = AsyncMock(return_value=SimpleNamespace(id=99))
    pipeline.client.get_messages = AsyncMock(return_value=[ep11_msg])

    upload_calls = []

    async def _fake_upload(video_msg, target_chat, reply_to=None, caption=None):
        upload_calls.append({"target_chat": target_chat, "reply_to": reply_to})
        return storage_msg

    pipeline._upload_video_to_chat = AsyncMock(side_effect=_fake_upload)

    item = QueueItem(
        id="anitoob_4",
        source="anitoob",
        source_id="4",
        title="Metal alximik aka uka",
        year=2009,
        media_type="series",
        url="https://anitoob.uz/4",
        status="queued",
    )

    db_series = SimpleNamespace(
        id=1020,
        title="Po'lat alximik: Birodarlik",
        source_id=50,
        is_18_plus=False,
        publish_status="published",
        seasons=[SimpleNamespace(id=1301, season_number=1)],
    )
    db_eps = [
        SimpleNamespace(episode_number=n, translations=[SimpleNamespace(id=n)])
        for n in existing_ep_nums
    ]

    return pipeline, item, card_msg, ep11_msg, db_series, db_eps, upload_calls


@pytest.mark.asyncio
async def test_anitoob_vision_reject_and_db_error_never_upload_to_topic_and_mark_failed():
    pipeline, item, card_msg, ep11_msg, db_series, db_eps, upload_calls = _make_anitoob_pipeline(
        existing_ep_nums=list(range(1, 11)) + [12],
        card_ep_count=12,
    )

    session = AsyncMock()
    session.commit = AsyncMock()
    session.get = AsyncMock(side_effect=lambda cls, pk: db_series if pk == 1020 else SimpleNamespace(topic_id=77))
    session.execute = AsyncMock(
        return_value=SimpleNamespace(
            scalar_one_or_none=lambda: None,
            scalars=lambda: SimpleNamespace(first=lambda: None),
        )
    )

    series_repo = SimpleNamespace(
        get_series_with_seasons=AsyncMock(return_value=db_series),
        get_episodes_by_season=AsyncMock(return_value=db_eps),
        add_episode_translation=AsyncMock(),
    )
    series_service = SimpleNamespace(
        get_series_by_id=AsyncMock(return_value=db_series),
        create_episode=AsyncMock(),
    )
    mock_qm = SimpleNamespace(update_status=MagicMock(), update_status_async=AsyncMock())

    with patch.object(tmp_mod, "AUTO_TOPIC_CHAT_ID", -100111), \
         patch.object(tmp_mod, "STORAGE_CHANNEL_ID", -100222), \
         patch.object(tmp_mod, "async_session_factory", return_value=_SessionCtx(session)), \
         patch.object(tmp_mod, "SeriesRepository", return_value=series_repo), \
         patch.object(tmp_mod, "SeriesService", return_value=series_service), \
         patch.object(tmp_mod, "QueueManager", return_value=mock_qm), \
         patch.object(tmp_mod, "poll_new_messages", side_effect=[[card_msg], [ep11_msg]]), \
         patch.object(
             tmp_mod,
             "enrich_movie_smart",
             new=AsyncMock(
                 return_value={
                     "title": "Po'lat alximik: Birodarlik",
                     "release_year": 2009,
                     "tmdb_id": 31911,
                     "description": "Anime",
                     "genres": "Animatsiya",
                 }
             ),
         ), \
         patch.object(tmp_mod, "final_check", return_value=(True, [])), \
         patch.object(tmp_mod, "verify_autopilot_media_vision", new=AsyncMock(return_value=(False, "wrong anime"))), \
         patch.object(tmp_mod, "record_rejection", new=AsyncMock()) as mock_rej, \
         patch.object(tmp_mod, "delete_cache_pattern", new=AsyncMock()), \
         patch("app.core.admission_gate.check_file_belongs_to_multiple_titles", new=AsyncMock(return_value=None)), \
         patch("asyncio.sleep", new=AsyncMock()):
        ok = await pipeline.run_anitoob_anime(item)

    assert ok is False
    topic_uploads = [c for c in upload_calls if c["target_chat"] == -100111]
    assert topic_uploads == [], f"Rejected episode must NEVER upload to topic: {upload_calls}"
    mock_rej.assert_awaited_once()
    series_service.create_episode.assert_not_awaited()
    assert mock_qm.update_status_async.await_args_list[-1].args[1] == "failed"


@pytest.mark.asyncio
async def test_anitoob_db_error_never_uploads_to_topic_and_marks_failed():
    pipeline, item, card_msg, ep11_msg, db_series, db_eps, upload_calls = _make_anitoob_pipeline(
        existing_ep_nums=list(range(1, 11)) + [12],
        card_ep_count=12,
    )

    session = AsyncMock()
    session.commit = AsyncMock()
    session.get = AsyncMock(side_effect=lambda cls, pk: db_series if pk == 1020 else SimpleNamespace(topic_id=77))
    session.execute = AsyncMock(
        return_value=SimpleNamespace(
            scalar_one_or_none=lambda: None,
            scalars=lambda: SimpleNamespace(first=lambda: None),
        )
    )

    series_repo = SimpleNamespace(
        get_series_with_seasons=AsyncMock(return_value=db_series),
        get_episodes_by_season=AsyncMock(return_value=db_eps),
        add_episode_translation=AsyncMock(side_effect=ValueError("dup file")),
    )
    series_service = SimpleNamespace(
        get_series_by_id=AsyncMock(return_value=db_series),
        create_episode=AsyncMock(return_value=SimpleNamespace(id=999, code="999", display_code="S1-CH11"))
    )
    mock_qm = SimpleNamespace(update_status=MagicMock(), update_status_async=AsyncMock())

    with patch.object(tmp_mod, "AUTO_TOPIC_CHAT_ID", -100111), \
         patch.object(tmp_mod, "STORAGE_CHANNEL_ID", -100222), \
         patch.object(tmp_mod, "async_session_factory", return_value=_SessionCtx(session)), \
         patch.object(tmp_mod, "SeriesRepository", return_value=series_repo), \
         patch.object(tmp_mod, "SeriesService", return_value=series_service), \
         patch.object(tmp_mod, "QueueManager", return_value=mock_qm), \
         patch.object(tmp_mod, "poll_new_messages", side_effect=[[card_msg], [ep11_msg]]), \
         patch.object(
             tmp_mod,
             "enrich_movie_smart",
             new=AsyncMock(
                 return_value={
                     "title": "Po'lat alximik: Birodarlik",
                     "release_year": 2009,
                     "tmdb_id": 31911,
                     "description": "Anime",
                     "genres": "Animatsiya",
                 }
             ),
         ), \
         patch.object(tmp_mod, "final_check", return_value=(True, [])), \
         patch.object(tmp_mod, "verify_autopilot_media_vision", new=AsyncMock(return_value=(True, ""))), \
         patch.object(tmp_mod, "record_rejection", new=AsyncMock()), \
         patch.object(tmp_mod, "delete_cache_pattern", new=AsyncMock()), \
         patch("app.core.admission_gate.check_file_belongs_to_multiple_titles", new=AsyncMock(return_value=None)), \
         patch("asyncio.sleep", new=AsyncMock()):
        ok = await pipeline.run_anitoob_anime(item)

    assert ok is False
    topic_uploads = [c for c in upload_calls if c["target_chat"] == -100111]
    assert topic_uploads == [], f"Failed DB save must NEVER upload to topic: {upload_calls}"
    assert mock_qm.update_status_async.await_args_list[-1].args[1] == "failed"


@pytest.mark.asyncio
async def test_anitoob_partial_series_finishes_published_never_in_progress():
    # Episodes 1..10 & 12 already in DB; 11 succeeds now; 13 missing from bot -> loop breaks cleanly
    pipeline, item, card_msg, ep11_msg, db_series, db_eps, upload_calls = _make_anitoob_pipeline(
        existing_ep_nums=list(range(1, 11)) + [12],
        card_ep_count=13,
    )
    pipeline.client.get_messages = AsyncMock(
        side_effect=lambda chat, **kw: [] if chat == -100111 else [ep11_msg]
    )

    session = AsyncMock()
    session.commit = AsyncMock()
    session.get = AsyncMock(side_effect=lambda cls, pk: db_series if pk == 1020 else SimpleNamespace(topic_id=77))
    session.execute = AsyncMock(
        return_value=SimpleNamespace(
            scalar_one_or_none=lambda: None,
            scalars=lambda: SimpleNamespace(first=lambda: None),
        )
    )

    ep_entity = SimpleNamespace(id=5011, code="5011", display_code="S1-CH11")
    series_repo = SimpleNamespace(
        get_series_with_seasons=AsyncMock(return_value=db_series),
        get_episodes_by_season=AsyncMock(return_value=db_eps),
        add_episode_translation=AsyncMock(),
    )
    series_service = SimpleNamespace(
        get_series_by_id=AsyncMock(return_value=db_series),
        create_episode=AsyncMock(return_value=ep_entity),
    )
    mock_qm = SimpleNamespace(update_status=MagicMock(), update_status_async=AsyncMock())

    with patch.object(tmp_mod, "AUTO_TOPIC_CHAT_ID", -100111), \
         patch.object(tmp_mod, "STORAGE_CHANNEL_ID", -100222), \
         patch.object(tmp_mod, "async_session_factory", return_value=_SessionCtx(session)), \
         patch.object(tmp_mod, "SeriesRepository", return_value=series_repo), \
         patch.object(tmp_mod, "SeriesService", return_value=series_service), \
         patch.object(tmp_mod, "QueueManager", return_value=mock_qm), \
         patch.object(tmp_mod, "poll_new_messages", side_effect=[[card_msg], [ep11_msg]]), \
         patch.object(
             tmp_mod,
             "enrich_movie_smart",
             new=AsyncMock(
                 return_value={
                     "title": "Po'lat alximik: Birodarlik",
                     "release_year": 2009,
                     "tmdb_id": 31911,
                     "description": "Anime",
                     "genres": "Animatsiya",
                 }
             ),
         ), \
         patch.object(tmp_mod, "final_check", return_value=(True, [])), \
         patch.object(tmp_mod, "verify_autopilot_media_vision", new=AsyncMock(return_value=(True, ""))), \
         patch.object(tmp_mod, "record_rejection", new=AsyncMock()), \
         patch.object(tmp_mod, "promote_to_published", new=AsyncMock()), \
         patch.object(tmp_mod, "delete_cache_pattern", new=AsyncMock()), \
         patch("app.core.admission_gate.check_file_belongs_to_multiple_titles", new=AsyncMock(return_value=None)), \
         patch("asyncio.sleep", new=AsyncMock()):
        ok = await pipeline.run_anitoob_anime(item)

    assert ok is True
    topic_uploads = [c for c in upload_calls if c["target_chat"] == -100111]
    assert len(topic_uploads) == 1
    final_status = mock_qm.update_status_async.await_args_list[-1].args[1]
    assert final_status == "published", f"Finished series must NOT be left in_progress (got {final_status})"


@pytest.mark.asyncio
async def test_next_global_short_code_uses_fast_max_on_postgres():
    executed_sql = []

    async def _fake_execute(stmt, *args, **kwargs):
        sql = str(stmt)
        executed_sql.append(sql)
        if "MAX(" in sql and "movies" in sql:
            return SimpleNamespace(scalar_one=lambda: 1500)
        if "MAX(" in sql and "episodes" in sql:
            return SimpleNamespace(scalar_one=lambda: 4200)
        if "SELECT" in sql and "LIMIT" in sql:
            return SimpleNamespace(scalar_one_or_none=lambda: None)
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: []))

    session = SimpleNamespace(
        get_bind=lambda: SimpleNamespace(dialect=SimpleNamespace(name="postgresql")),
        execute=AsyncMock(side_effect=_fake_execute),
    )

    code = await next_global_short_code(session)
    assert code == "4201"
    assert any("MAX(" in s for s in executed_sql), f"Postgres must use MAX() instead of full scan: {executed_sql}"
