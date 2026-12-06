from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from scraper.queue_manager import QueueItem
import scraper.telethon_moderator_pipeline as tmp_mod
from scraper.telethon_moderator_pipeline import (
    TelethonModeratorPipeline,
    _infer_anime_is_single_movie,
)


def test_infer_anime_is_single_movie_prefers_tmdb_content_type():
    assert _infer_anime_is_single_movie({"tmdb_content_type": "tv"}, ep_count=1, title="One Ep Series") is False
    assert _infer_anime_is_single_movie({"tmdb_content_type": "movie"}, ep_count=1, title="Movie") is True
    assert _infer_anime_is_single_movie({}, ep_count=1, title="Test Film") is True
    assert _infer_anime_is_single_movie({}, ep_count=12, title="Long Series") is False


@pytest.mark.asyncio
async def test_anitoob_preserves_release_year_from_enrich_meta():
    pipeline = object.__new__(TelethonModeratorPipeline)
    pipeline.copy_only = True
    pipeline.notify_user = False
    pipeline.client = AsyncMock()
    pipeline._last_card_msg = None
    pipeline._notify = AsyncMock()
    pipeline.handle_sponsor_lock = AsyncMock(return_value=None)

    card_msg = SimpleNamespace(
        id=10,
        text="🔑 Kod: 87\n🎬 Nomi: Dunyo chetidagi shom\n🎬 Qismi: 7",
        buttons=None,
    )
    pipeline.client.send_message = AsyncMock(return_value=SimpleNamespace(id=5))

    dup_calls = []

    async def fake_dup_check(**kwargs):
        dup_calls.append(kwargs)
        return SimpleNamespace(is_duplicate=False, is_incomplete=False, matched_type=None)

    pipeline.dup_checker = SimpleNamespace(check=AsyncMock(side_effect=fake_dup_check))

    mock_enrich = AsyncMock(
        return_value={
            "title": "Dunyo chetidagi shom",
            "release_year": 2025,
            "tmdb_id": 294867,
            "tmdb_content_type": "tv",
            "genres": "Anime",
        }
    )

    item = QueueItem(
        id="anitoob_87",
        source="anitoob",
        source_id="87",
        title="Yugurening abadiyligi",
        year=None,
        media_type="series",
        url="https://t.me/ANITOOBUZ_BOT?start=87",
    )

    with patch.object(tmp_mod, "poll_new_messages", new=AsyncMock(return_value=[card_msg])), \
         patch.object(tmp_mod, "QueueManager", return_value=MagicMock()), \
         patch.object(tmp_mod, "enrich_movie_smart", new=mock_enrich):
        await pipeline.run_anitoob_anime(item)

    assert len(dup_calls) >= 2
    assert dup_calls[1]["year"] == 2025
    assert dup_calls[1]["media_type"] == "series"


@pytest.mark.asyncio
async def test_uzmovi_inline_ignores_photo_click_and_fetches_via_kodi_with_video(monkeypatch):
    monkeypatch.setenv("UZMOVI_BOT_CODE_VERIFIED", "true")
    pipeline = object.__new__(TelethonModeratorPipeline)
    pipeline.client = AsyncMock()
    pipeline.handle_sponsor_lock = AsyncMock(return_value=None)

    not_found_msg = SimpleNamespace(id=11, text="**Topilmadi.**", file=None, buttons=None)
    # Inline click returns a poster photo message (no video!)
    photo_click_msg = SimpleNamespace(
        id=22,
        text="Maverik\nKodi: 2451",
        media=object(),
        video=None,
        document=None,
        file=SimpleNamespace(mime_type="image/jpeg", name="poster.jpg", size=50_000),
    )
    inline_res_right = SimpleNamespace(
        title="Maverik",
        description="Kodi: 2451",
        click=AsyncMock(return_value=photo_click_msg),
    )
    real_video_msg = SimpleNamespace(
        id=33,
        text="Maverik 1080p",
        media=object(),
        video=SimpleNamespace(duration=7800, size=1400 * 1024 * 1024),
        file=SimpleNamespace(mime_type="video/mp4", duration=7800, size=1400 * 1024 * 1024, name="Maverik.mp4"),
        buttons=None,
    )

    pipeline.client.send_message = AsyncMock(
        side_effect=[SimpleNamespace(id=10), SimpleNamespace(id=30)]
    )
    pipeline.client.inline_query = AsyncMock(return_value=[inline_res_right])

    item = QueueItem(
        id="uzmovi_9219",
        source="uzmovi",
        source_id="9219",
        title="Maverik",
        year=2022,
        media_type="movie",
        url="https://uzmovi.net/9219-maverik.html",
    )

    with patch.object(
        tmp_mod,
        "poll_new_messages",
        new=AsyncMock(side_effect=[[not_found_msg], [real_video_msg]]),
    ), patch.object(tmp_mod, "QueueManager"):
        msg = await pipeline._fetch_video(item, target_bot="UzmovieTV_Bot")

    assert msg is real_video_msg
    assert pipeline.client.send_message.await_args_list[1].args == ("UzmovieTV_Bot", "2451")


@pytest.mark.asyncio
async def test_uzmovi_inline_empty_marks_needs_review_and_logs_inline_reason(monkeypatch):
    monkeypatch.setenv("UZMOVI_BOT_CODE_VERIFIED", "true")
    pipeline = object.__new__(TelethonModeratorPipeline)
    pipeline.client = AsyncMock()
    pipeline._last_card_msg = None
    pipeline._last_unreleased_notice = None
    pipeline.dup_checker = SimpleNamespace(
        check=AsyncMock(return_value=SimpleNamespace(match_type=None, is_duplicate=False))
    )

    not_found_msg = SimpleNamespace(id=11, text="**Topilmadi.**", file=None, buttons=None)
    pipeline.client.send_message = AsyncMock(return_value=SimpleNamespace(id=10))
    pipeline.client.inline_query = AsyncMock(return_value=[])
    mock_qm = SimpleNamespace(update_status=MagicMock(), update_status_async=AsyncMock())

    item = QueueItem(
        id="uzmovi_9219",
        source="uzmovi",
        source_id="9219",
        title="Ajrashaman",
        year=2026,
        media_type="movie",
        url="https://uzmovi.net/comediy/9219-ajrashaman.html",
    )

    with patch.object(tmp_mod, "poll_new_messages", new=AsyncMock(return_value=[not_found_msg])), \
         patch.object(tmp_mod, "QueueManager", return_value=mock_qm):
        ok = await pipeline.run_single_movie(item, target_bot="UzmovieTV_Bot")

    assert ok is False
    assert item.status == "needs_review"
    assert "not_in_donor_bot" in (item.error_message or "")
    assert "inline: Hech narsa topilmadi" in (item.error_message or "")
