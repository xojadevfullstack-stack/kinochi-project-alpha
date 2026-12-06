from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from scraper.catalog_worker import _parse_flood_sleep_seconds
from scraper.queue_manager import QueueItem
from scraper.smart_enricher import ANIME_TITLE_MAP
import scraper.telethon_moderator_pipeline as tmp_mod
from scraper.telethon_moderator_pipeline import (
    TelethonModeratorPipeline,
    get_flood_wait_seconds,
)


class _SessionCtx:
    def __init__(self, session):
        self._session = session

    async def __aenter__(self):
        return self._session

    async def __aexit__(self, exc_type, exc, tb):
        return False


@pytest.mark.asyncio
async def test_uzmovi_inline_fallback_when_site_id_returns_topilmadi(monkeypatch):
    monkeypatch.setenv("UZMOVI_BOT_CODE_VERIFIED", "true")
    pipeline = object.__new__(TelethonModeratorPipeline)
    pipeline.client = AsyncMock()

    not_found_msg = SimpleNamespace(id=11, text="**Topilmadi.**", file=None, buttons=None)
    inline_res_wrong = SimpleNamespace(title="Boshqa kino", description="Kodi: 1111", click=AsyncMock())
    inline_res_right = SimpleNamespace(
        title="Maverik",
        description="Kodi: 2451",
        click=AsyncMock(
            return_value=SimpleNamespace(
                id=22,
                text="Maverik",
                media=object(),
                file=SimpleNamespace(duration=7815, size=1400 * 1024 * 1024, name="Maverik.mp4"),
            )
        ),
    )

    pipeline.client.send_message = AsyncMock(return_value=SimpleNamespace(id=10))
    pipeline.client.inline_query = AsyncMock(return_value=[inline_res_wrong, inline_res_right])

    item = QueueItem(
        id="uzmovi_9219",
        source="uzmovi",
        source_id="9219",
        title="Maverik",
        year=2022,
        media_type="movie",
        url="https://uzmovi.net/9219-maverik.html",
    )

    with patch.object(tmp_mod, "poll_new_messages", new=AsyncMock(return_value=[not_found_msg])), \
         patch.object(tmp_mod, "QueueManager"):
        msg = await pipeline._fetch_video(item, target_bot="UzmovieTV_Bot")

    assert msg is not None
    assert getattr(msg.file, "name", None) == "Maverik.mp4"
    pipeline.client.inline_query.assert_awaited_once_with("UzmovieTV_Bot", "Maverik")
    inline_res_right.click.assert_awaited_once()
    inline_res_wrong.click.assert_not_awaited()


def test_flood_wait_parses_17_hours_without_1h_cap():
    secs = get_flood_wait_seconds("Chegaraga yetdingiz! 17 soat kutilishi kerak.")
    assert secs >= 17 * 3600

    worker_secs = _parse_flood_sleep_seconds("Bot flood limiti (17 soat kutilishi talab etiladi)")
    assert worker_secs is not None
    assert worker_secs >= 17 * 3600


def test_anitoob_yugurening_abadiyligi_in_anime_title_map():
    entry = ANIME_TITLE_MAP.get("yugurening abadiyligi")
    assert entry is not None
    assert entry.get("tmdb_id") == 294867
    assert "Dusk Beyond the End of the World" in entry.get("en", "")


@pytest.mark.asyncio
async def test_run_single_movie_passes_target_duration_sec_to_enrich(monkeypatch):
    monkeypatch.setenv("UZMOVI_BOT_CODE_VERIFIED", "true")
    pipeline = object.__new__(TelethonModeratorPipeline)
    pipeline.copy_only = True
    pipeline.notify_user = False
    pipeline.client = AsyncMock()
    pipeline._last_card_msg = None
    pipeline._notify = AsyncMock()
    pipeline._validate_and_pre_check = AsyncMock(return_value=False)
    pipeline.dup_checker = SimpleNamespace(
        check=AsyncMock(
            return_value=SimpleNamespace(match_type=None, is_duplicate=False, is_incomplete=False)
        )
    )
    pipeline.verifier = SimpleNamespace(
        extract_frames_from_message=AsyncMock(return_value=[]),
        verify_content=AsyncMock(return_value={}),
    )

    video_msg = SimpleNamespace(
        id=101,
        text="Yakuniy to'qnashuv",
        buttons=None,
        media=object(),
        file=SimpleNamespace(duration=6400, size=900 * 1024 * 1024, name="movie.mp4"),
        video=SimpleNamespace(duration=6400, size=900 * 1024 * 1024),
    )
    pipeline._fetch_video = AsyncMock(return_value=video_msg)

    session = AsyncMock()
    session.commit = AsyncMock()
    mock_qm = SimpleNamespace(update_status=MagicMock(), update_status_async=AsyncMock())
    mock_enrich = AsyncMock(
        return_value={
            "title": "Yakuniy to'qnashuv",
            "release_year": 2024,
            "tmdb_id": 123,
            "tmdb_content_type": "movie",
        }
    )

    item = QueueItem(
        id="asilmedia_18000",
        source="asilmedia",
        source_id="18000",
        title="Yakuniy to'qnashuv",
        year=2024,
        media_type="movie",
        url="https://asilmedia.org/18000.html",
        status="queued",
    )

    with patch.object(tmp_mod, "async_session_factory", return_value=_SessionCtx(session)), \
         patch.object(tmp_mod, "QueueManager", return_value=mock_qm), \
         patch.object(tmp_mod, "enrich_movie_smart", new=mock_enrich):
        await pipeline.run_single_movie(item, target_bot="asilmediabot")

    mock_enrich.assert_awaited_once()
    assert mock_enrich.await_args.kwargs.get("target_duration_sec") == 6400


@pytest.mark.asyncio
async def test_anitoob_rejects_mismatched_ep20_resume_msg_for_ep1():
    pipeline = object.__new__(TelethonModeratorPipeline)
    pipeline.copy_only = True
    pipeline.notify_user = False
    pipeline.client = AsyncMock()
    pipeline._last_card_msg = None
    pipeline.handle_sponsor_lock = AsyncMock(return_value=None)
    pipeline.safe_click = AsyncMock(return_value=(True, 0))
    pipeline._create_topic = AsyncMock(return_value=990)
    pipeline._delete_topic_safe = AsyncMock()
    pipeline._notify = AsyncMock()
    pipeline._validate_and_pre_check = AsyncMock(return_value=True)
    pipeline.dup_checker = SimpleNamespace(
        check=AsyncMock(
            return_value=SimpleNamespace(is_duplicate=False, is_incomplete=False, matched_type=None, matched_id=None)
        )
    )
    pipeline._save_and_publish_anime_episode = AsyncMock(return_value="saved")

    btn_watch = SimpleNamespace(text="🖥 Tomosha qilish", data=b"watch")
    card_msg = SimpleNamespace(
        id=100,
        text="Nomi: Avatar\nQismi: 20\nYili: 2005\nJanri: Animatsiya",
        message="",
        buttons=[[btn_watch]],
    )
    ep20_resume_msg = SimpleNamespace(
        id=220,
        text="Avatar ang haqida afsona\n\n1-fasl, 20-qism",
        message="1-fasl, 20-qism",
        buttons=None,
        media=object(),
        file=SimpleNamespace(duration=1400, size=120 * 1024 * 1024, name="Avatar_20.mp4"),
        document=object(),
        video=SimpleNamespace(duration=1400),
    )

    pipeline.client.send_message = AsyncMock(return_value=SimpleNamespace(id=99))
    pipeline.client.send_file = AsyncMock()
    pipeline.client.get_messages = AsyncMock(return_value=[ep20_resume_msg])

    session = AsyncMock()
    session.commit = AsyncMock()
    session.flush = AsyncMock()
    session.add = MagicMock()
    session.get = AsyncMock(return_value=SimpleNamespace(id=880))
    session.delete = AsyncMock()
    session.execute = AsyncMock(
        return_value=SimpleNamespace(
            scalar_one_or_none=lambda: None,
            scalars=lambda: SimpleNamespace(first=lambda: None, all=lambda: []),
        )
    )
    series_repo = SimpleNamespace(get_series_with_seasons=AsyncMock(return_value=None), get_episodes_by_season=AsyncMock(return_value=[]))
    series_service = SimpleNamespace(
        create_series=AsyncMock(return_value=SimpleNamespace(id=880)),
        create_season=AsyncMock(return_value=SimpleNamespace(id=881)),
    )
    mock_qm = SimpleNamespace(update_status=MagicMock(), update_status_async=AsyncMock())
    item = QueueItem(
        id="anitoob_65",
        source="anitoob",
        source_id="65",
        title="Avatar",
        year=2005,
        media_type="series",
        url="https://t.me/ANITOOBUZ_BOT?start=65",
        status="queued",
    )

    with patch.object(tmp_mod, "AUTO_TOPIC_CHAT_ID", -100111), \
         patch.object(tmp_mod, "STORAGE_CHANNEL_ID", -100222), \
         patch.object(tmp_mod, "async_session_factory", return_value=_SessionCtx(session)), \
         patch.object(tmp_mod, "SeriesRepository", return_value=series_repo), \
         patch.object(tmp_mod, "SeriesService", return_value=series_service), \
         patch.object(tmp_mod, "QueueManager", return_value=mock_qm), \
         patch.object(tmp_mod, "poll_new_messages", side_effect=[[card_msg], [ep20_resume_msg]]), \
         patch.object(
             tmp_mod,
             "enrich_movie_smart",
             new=AsyncMock(return_value={"title": "Avatar", "release_year": 2005, "tmdb_id": 246, "description": "Desc", "genres": "Animatsiya"}),
         ), \
         patch.object(tmp_mod, "localize_media_poster_safe", new=AsyncMock()), \
         patch.object(tmp_mod, "delete_cache_pattern", new=AsyncMock()), \
         patch("asyncio.sleep", new=AsyncMock()):
        ok = await pipeline.run_anitoob_anime(item)

    assert ok is False
    pipeline._save_and_publish_anime_episode.assert_not_awaited()
