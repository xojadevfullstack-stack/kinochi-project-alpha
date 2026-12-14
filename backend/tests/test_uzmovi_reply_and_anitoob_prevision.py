"""TDD tests for Slice 3: Uzmovie has_uzmovie_reply + [Ko'rish] card handling and AniToob pre-topic Vision gate."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.mark.asyncio
async def test_fetch_uzmovie_video_does_not_hit_unbound_has_uzmovie_reply_on_inline_fallback(monkeypatch):
    from scraper.queue_manager import QueueItem
    from scraper.telethon_moderator_pipeline import TelethonModeratorPipeline

    monkeypatch.setenv("UZMOVI_BOT_CODE_VERIFIED", "true")
    pipeline = object.__new__(TelethonModeratorPipeline)
    pipeline.client = AsyncMock()
    pipeline.handle_sponsor_lock = AsyncMock(return_value=None)
    pipeline._last_card_msg = None

    # Inline returns nothing -> falls through to 3-bosqich text search without UnboundLocalError
    pipeline.client.inline_query = AsyncMock(return_value=[])
    sent_t = MagicMock(id=900)
    pipeline.client.send_message = AsyncMock(return_value=sent_t)
    vid_msg = MagicMock(id=901, file=MagicMock(name="Yerosti.mp4", size=500 * 1024 * 1024), video=MagicMock())

    item = QueueItem(
        id="uzmovi_inline_2026_fde733ca0c",
        source_id="uzmovi_inline_2026_fde733ca0c",
        source="uzmovi",
        title="Yerosti",
        year=2026,
        media_type="movie",
        url="tg_inline://UzmovieTV_Bot/uzmovi_inline_2026_fde733ca0c",
    )
    with patch("scraper.telethon_moderator_pipeline.poll_new_messages", new=AsyncMock(return_value=[vid_msg])):
        got = await pipeline._fetch_video(item, target_bot="UzmovieTV_Bot")

    assert got is vid_msg


@pytest.mark.asyncio
async def test_fetch_uzmovie_video_inline_card_clicks_korish_and_captures_video_or_series(monkeypatch):
    from scraper.queue_manager import QueueItem
    from scraper.telethon_moderator_pipeline import TelethonModeratorPipeline

    monkeypatch.setenv("UZMOVI_BOT_CODE_VERIFIED", "true")
    pipeline = object.__new__(TelethonModeratorPipeline)
    pipeline.client = AsyncMock()
    pipeline.handle_sponsor_lock = AsyncMock(return_value=None)
    pipeline._last_card_msg = None

    korish_btn = SimpleNamespace(text="🎬 Ko'rish", data=b"watch_365")
    card_msg = MagicMock(
        id=700,
        text="🎬 Yerosti\nFilm kodi: 365",
        file=None,
        video=None,
        buttons=[[korish_btn]],
        click=AsyncMock(),
    )
    inline_res = MagicMock(title="Yerosti", description="2026 • Drama")
    inline_res.click = AsyncMock(return_value=card_msg)
    pipeline.client.inline_query = AsyncMock(return_value=[inline_res])
    pipeline.client.send_message = AsyncMock(return_value=MagicMock(id=701))

    # Sending code 365 returns the same [Ko'rish] card; clicking [Ko'rish] yields direct video
    ep_or_vid = MagicMock(id=702, file=MagicMock(name="Yerosti 720p.mp4", size=600 * 1024 * 1024), video=MagicMock(), buttons=None)

    async def _poll_seq(client, chat, after_id, **kwargs):
        if after_id == 701:
            return [card_msg]
        return [ep_or_vid]

    item = QueueItem(
        id="uzmovi_inline_2026_fde733ca0c",
        source_id="uzmovi_inline_2026_fde733ca0c",
        source="uzmovi",
        title="Yerosti",
        year=2026,
        media_type="movie",
        url="tg_inline://UzmovieTV_Bot/uzmovi_inline_2026_fde733ca0c",
    )
    with (
        patch("scraper.telethon_moderator_pipeline.poll_new_messages", side_effect=_poll_seq),
        patch("scraper.telethon_moderator_pipeline.asyncio.sleep", new=AsyncMock()),
    ):
        got = await pipeline._fetch_video(item, target_bot="UzmovieTV_Bot")

    assert got is ep_or_vid
    card_msg.click.assert_awaited_once_with(0, 0)


@pytest.mark.asyncio
async def test_anitoob_single_movie_runs_vision_before_creating_topic(monkeypatch):
    from scraper.queue_manager import QueueItem
    from scraper.telethon_moderator_pipeline import TelethonModeratorPipeline

    pipeline = object.__new__(TelethonModeratorPipeline)
    pipeline.client = AsyncMock()
    pipeline.verifier = MagicMock()
    pipeline.dup_checker = MagicMock()
    pipeline.dup_checker.check = AsyncMock(return_value=SimpleNamespace(is_duplicate=False, is_incomplete=False, matched_type=None))
    pipeline.safe_click = AsyncMock(return_value=(True, 0))
    pipeline.handle_sponsor_lock = AsyncMock(return_value=None)
    pipeline._create_topic = AsyncMock(return_value=999)
    pipeline._upload_video_to_chat = AsyncMock()
    pipeline._notify = AsyncMock()
    pipeline.notify_user = False

    watch_btn = SimpleNamespace(text="Tez yuklash", data=b"fastload_1")
    card_msg = MagicMock(
        id=50,
        text="Nomi: Agar Saitama Jujutsu Kaisen olamida bo'lganda\nKod: 99\nQismi: 1\nYili: 2020\nJanri: Animatsiya",
        buttons=[[watch_btn]],
    )
    vid_msg = MagicMock(id=51, file=MagicMock(name="jjk0.mp4", size=583 * 1024 * 1024), video=MagicMock(duration=6300), media=MagicMock())
    pipeline.client.send_message = AsyncMock(return_value=MagicMock(id=49))

    async def _poll_anitoob(client, bot, after_id, **kwargs):
        return [card_msg] if after_id == 49 else [vid_msg]

    fake_meta = {
        "title": "Agar Saitama Jujutsu Kaisen olamida bo'lganda",
        "release_year": 2020,
        "genres": "Animatsiya",
        "tmdb_id": 810693,
        "tmdb_content_type": "movie",
        "runtime": 105,
        "poster_url": "https://example.com/p.jpg",
    }
    item = QueueItem(id="anitoob_99", source_id="99", source="anitoob", title="Agar Saitama", media_type="movie", url="https://anitoob.uz/99")

    mock_vision = AsyncMock(return_value=(False, "Video kadrida Jujutsu Kaisen 0, Saitama emas"))
    with (
        patch("scraper.telethon_moderator_pipeline.AUTO_TOPIC_CHAT_ID", -100123),
        patch("scraper.telethon_moderator_pipeline.STORAGE_CHANNEL_ID", -100456),
        patch("scraper.telethon_moderator_pipeline.poll_new_messages", side_effect=_poll_anitoob),
        patch("scraper.telethon_moderator_pipeline.enrich_movie_smart", new=AsyncMock(return_value=fake_meta)),
        patch("scraper.telethon_moderator_pipeline.verify_autopilot_media_vision", new=mock_vision),
        patch("scraper.telethon_moderator_pipeline.QueueManager") as mock_qm,
        patch("scraper.telethon_moderator_pipeline.asyncio.sleep", new=AsyncMock()),
    ):
        ok = await pipeline.run_anitoob_anime(item=item)

    assert ok is False
    mock_vision.assert_awaited_once()
    # Must abort BEFORE creating a Telegram topic or uploading wrong video
    pipeline._create_topic.assert_not_awaited()
    pipeline._upload_video_to_chat.assert_not_awaited()
    mock_qm.return_value.update_status.assert_called()
