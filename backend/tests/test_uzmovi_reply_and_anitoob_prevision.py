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


def _make_uz_pipeline(monkeypatch):
    from scraper.telethon_moderator_pipeline import TelethonModeratorPipeline

    monkeypatch.setenv("UZMOVI_BOT_CODE_VERIFIED", "true")
    p = object.__new__(TelethonModeratorPipeline)
    p.client = AsyncMock()
    p.handle_sponsor_lock = AsyncMock(return_value=None)
    p._last_card_msg = None
    return p


def _uz_item(item_id: str, title: str, year: int = 2023):
    from scraper.queue_manager import QueueItem

    return QueueItem(
        id=item_id, source_id=item_id, source="uzmovi", title=title, year=year,
        media_type="movie", url=f"tg_inline://UzmovieTV_Bot/{item_id}",
    )


@pytest.mark.asyncio
async def test_fetch_uzmovie_video_parses_markdown_backtick_code_and_apostrophe_title(monkeypatch):
    """Ongosti kuchlar / Pok Sunni case: Markdown `460` in caption + Uzbek ’ apostrophe."""
    pipeline = _make_uz_pipeline(monkeypatch)
    inline_res = MagicMock(title="O’g’rining tavbasi", description="📅 2023 • ⭐ 5.4")
    card_msg = MagicMock(
        id=810, text="🎬 **O’g’rining tavbasi**\n▶️ **Film kodi:** `460`",
        file=None, video=None, buttons=[[SimpleNamespace(text="🎛 Ma'lumot", data=b"info_460")]],
    )
    inline_res.click = AsyncMock(return_value=card_msg)
    pipeline.client.inline_query = AsyncMock(return_value=[inline_res])
    pipeline.client.send_message = AsyncMock(return_value=MagicMock(id=811))
    vid_msg = MagicMock(id=812, file=MagicMock(name="tavba.mp4", size=900 * 1024 * 1024), video=MagicMock(), buttons=None)

    with patch("scraper.telethon_moderator_pipeline.poll_new_messages", new=AsyncMock(return_value=[vid_msg])):
        got = await pipeline._fetch_video(_uz_item("uzmovi_inline_2023_e0cae30c92", "O'g'rining tavbasi"), target_bot="UzmovieTV_Bot")

    assert got is vid_msg
    pipeline.client.send_message.assert_awaited_with("UzmovieTV_Bot", "460")


@pytest.mark.asyncio
async def test_fetch_uzmovie_video_detects_in_place_edited_episodes_and_saves_bot_code(monkeypatch):
    """Xalqaro Chondam maktabi case: [Ko'rish] edits card in-place into [1-qism..10-qism] and stores bot_code."""
    pipeline = _make_uz_pipeline(monkeypatch)
    card_msg = MagicMock(
        id=820, text="🎬 Xalqaro  Chondam maktabi\n▶️ Film kodi: `434`",
        file=None, video=None, buttons=[[SimpleNamespace(text="🎬 Ko'rish", data=b"watch_434")]], click=AsyncMock(),
    )
    edited_ep_card = MagicMock(
        id=820, text="🎬 Xalqaro  Chondam maktabi\nJami qismlar: 10 ta", file=None, video=None,
        buttons=[[SimpleNamespace(text="1-qism", data=b"ep_1"), SimpleNamespace(text="2-qism", data=b"ep_2")]],
    )
    inline_res = MagicMock(title="Xalqaro Chondam maktabi", description="📅 2023 • Drama")
    inline_res.click = AsyncMock(return_value=card_msg)
    pipeline.client.inline_query = AsyncMock(return_value=[inline_res])
    pipeline.client.send_message = AsyncMock(return_value=MagicMock(id=821))
    pipeline.client.get_messages = AsyncMock(return_value=edited_ep_card)
    item = _uz_item("uzmovi_inline_2023_2f46557f7e", "Xalqaro  Chondam maktabi")

    async def _poll(client, bot, after_id, **kwargs):
        return [card_msg] if after_id == 821 else []

    with (
        patch("scraper.telethon_moderator_pipeline.poll_new_messages", side_effect=_poll),
        patch("scraper.telethon_moderator_pipeline.asyncio.sleep", new=AsyncMock()),
    ):
        got = await pipeline._fetch_video(item, target_bot="UzmovieTV_Bot")

    assert got is None and pipeline._last_card_msg is edited_ep_card
    assert (item.payload or {}).get("bot_code") == "434"


@pytest.mark.asyncio
async def test_fetch_uzmovie_video_recovers_video_from_cand_msgs_when_click_returns_none(monkeypatch):
    """If inline click() returns None but poll_new_messages receives the inline video, return it directly."""
    pipeline = _make_uz_pipeline(monkeypatch)
    inline_res = MagicMock(title="Ongosti kuchlar", description="2023 • Triller")
    inline_res.click = AsyncMock(return_value=None)
    pipeline.client.inline_query = AsyncMock(return_value=[inline_res])
    pipeline.client.send_message = AsyncMock(return_value=MagicMock(id=835))
    vid_msg = MagicMock(id=830, text="🎬 Ongosti kuchlar\nFilm kodi: `460`", file=MagicMock(name="ongosti.mp4"), video=MagicMock())

    async def _poll_inline_only(client, bot, after_id, **kwargs):
        return [vid_msg] if after_id != 835 else []

    with patch("scraper.telethon_moderator_pipeline.poll_new_messages", side_effect=_poll_inline_only):
        got = await pipeline._fetch_video(_uz_item("uzmovi_inline_2023_897a19e634", "Ongosti kuchlar"), target_bot="UzmovieTV_Bot")

    assert got is vid_msg
    pipeline.client.send_message.assert_not_awaited()


@pytest.mark.asyncio
async def test_fetch_uzmovie_video_clicks_inline_card_buttons_when_no_code_and_series_handoff_allows_bot_code(monkeypatch):
    """If inline card has [Ko'rish] without code, click it; also extract ?start=434 URLs."""
    from scraper.telethon_moderator_pipeline import _extract_uzmovie_bot_code

    assert _extract_uzmovie_bot_code([SimpleNamespace(raw_text=None, text="🎬 Poster only", buttons=[[SimpleNamespace(url="https://t.me/UzmovieTV_Bot?start=434")]])]) == "434"
    pipeline = _make_uz_pipeline(monkeypatch)
    card_msg = MagicMock(
        id=840, text="🎬 Kompanyon", file=None, video=None,
        buttons=[[SimpleNamespace(text="🎬 Ko'rish", data=b"watch_movie")]], click=AsyncMock(),
    )
    vid_msg = MagicMock(id=842, file=MagicMock(name="kompanyon.mp4", size=700 * 1024 * 1024), video=MagicMock(), buttons=None)
    inline_res = MagicMock(title="Kompanyon", description="2025 • Triller")
    inline_res.click = AsyncMock(return_value=card_msg)
    pipeline.client.inline_query = AsyncMock(return_value=[inline_res])
    pipeline.client.send_message = AsyncMock(return_value=MagicMock(id=845))

    async def _poll_btn_click(client, bot, after_id, **kwargs):
        return [vid_msg] if after_id == 840 else []

    with (
        patch("scraper.telethon_moderator_pipeline.poll_new_messages", side_effect=_poll_btn_click),
        patch("scraper.telethon_moderator_pipeline.asyncio.sleep", new=AsyncMock()),
    ):
        got = await pipeline._fetch_video(_uz_item("uzmovi_inline_2025_comp", "Kompanyon", year=2025), target_bot="UzmovieTV_Bot")

    assert got is vid_msg
    card_msg.click.assert_awaited_once_with(0, 0)
