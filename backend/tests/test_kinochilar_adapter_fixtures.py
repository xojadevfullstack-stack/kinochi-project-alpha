import pytest
"""
TDD Tests for Kinochilar Adapter Fixtures:
1. Valid item extraction from HTML
2. Missing start hash (modern CDN embed page) handling -> needs_review
3. Episode number shift (Kaiju case) rejection via admission gate
4. Invalid file / duration missing rejection
5. Duplicate item rejection
6. Pagination end (empty page / no cards)
7. Source down (network error / HTTP 500)
"""
from unittest.mock import patch, MagicMock
from scraper.kinochilar_parser import (
    _extract_kinochilar_items_from_html,
    fetch_kinochilar_start_hash,
    parse_kinochilar_page,
)
from app.core.admission_gate import final_check

KINOCHILAR_VALID_HTML = """
<article class="movie-card">
    <a href="https://kinochilar.com/tarjima-kinolar/16662-yovuzlik-maskani-uzbek-tilida.html" title="Yovuzlik maskani (2024)">
        <img src="https://kinochilar.com/uploads/16662.jpg" alt="Yovuzlik maskani" />
        Yovuzlik maskani (2024) 1080p FHD
    </a>
    <div class="rating">IMDb: 6.9</div>
</article>
"""

KINOCHILAR_DETAIL_WITH_HASH = """
<!DOCTYPE html>
<html>
<body>
    <div class="full-media">
        <h1>Yovuzlik maskani (2024)</h1>
        <a href="https://t.me/kinochilar_fast_bot?start=abc123hashxyz" class="btn-bot">
            Telegramda tomosha qilish
        </a>
    </div>
</body>
</html>
"""

KINOCHILAR_DETAIL_WITHOUT_HASH = """
<!DOCTYPE html>
<html>
<body>
    <div class="full-media">
        <h1>Yovuzlik maskani (2024)</h1>
        <iframe src="//wreath-as.stravers.live/?token_movie=123" width="640" height="360"></iframe>
        <a href="https://t.me/+05xbaqax-zRiNWVi">Bizning Telegram kanal</a>
    </div>
</body>
</html>
"""

KINOCHILAR_EMPTY_HTML = """
<!DOCTYPE html>
<html>
<body>
    <div class="empty-catalog">Hech narsa topilmadi</div>
</body>
</html>
"""

def test_kinochilar_valid_item_extraction():
    items = _extract_kinochilar_items_from_html(KINOCHILAR_VALID_HTML)
    assert len(items) == 1
    item = items[0]
    assert item.id == "kinochilar_16662"
    assert item.source == "kinochilar"
    assert item.source_id == "16662"
    assert "Yovuzlik" in item.title
    assert item.year == 2024
    assert item.media_type == "movie"
    assert item.poster_url == "https://kinochilar.com/uploads/16662.jpg"
    assert item.payload == {"quality_tag": "1080p"}

def test_kinochilar_start_hash_extraction():
    with patch("urllib.request.urlopen") as mock_open:
        mock_resp = MagicMock()
        mock_resp.read.return_value = KINOCHILAR_DETAIL_WITH_HASH.encode("utf-8")
        mock_open.return_value.__enter__.return_value = mock_resp

        h = fetch_kinochilar_start_hash("https://kinochilar.com/tarjima-kinolar/16662-yovuzlik-maskani-uzbek-tilida.html")
        assert h == "abc123hashxyz"

def test_kinochilar_modern_page_without_hash_returns_none():
    # Modern CDN page without bot link must safely return None
    with patch("urllib.request.urlopen") as mock_open:
        mock_resp = MagicMock()
        mock_resp.read.return_value = KINOCHILAR_DETAIL_WITHOUT_HASH.encode("utf-8")
        mock_open.return_value.__enter__.return_value = mock_resp

        h = fetch_kinochilar_start_hash("https://kinochilar.com/tarjima-kinolar/16662-yovuzlik-maskani-uzbek-tilida.html")
        assert h is None

def test_kinochilar_kaiju_episode_shift_rejection():
    # Episode shift: requested Ep 1, but video file is S01E02 -> final_check fails
    media = {
        "telegram_file_id": "file_kc_ep1",
        "storage_channel_message_id": 301,
        "duration": 50 * 60,
        "language": "O'zbekcha",
        "season_number": 1,
        "episode_number": 1,
        "filename": "Kinochilar.Series.S01E02.1080p.mkv",
        "caption": "Kinochilar serial 1-mavsum 1-qism",
    }
    ok, defects = final_check("episode", media)
    assert not ok
    codes = [d["code"] for d in defects]
    assert "season_episode_conflict" in codes

def test_kinochilar_invalid_file_missing_duration_rejection():
    # Missing duration
    media = {
        "telegram_file_id": "file_kc_corrupt",
        "storage_channel_message_id": 302,
        "duration": None,
        "language": "O'zbekcha",
    }
    ok, defects = final_check("movie", media)
    assert not ok
    codes = [d["code"] for d in defects]
    assert "duration_missing" in codes

def test_kinochilar_duplicate_rejection():
    # Duplicate file_unique_id
    media = {
        "telegram_file_id": "file_kc_dup",
        "file_unique_id": "kinochilar_unique_16662",
        "duplicate_file_unique_id": True,
        "storage_channel_message_id": 303,
        "duration": 110 * 60,
        "language": "O'zbekcha",
    }
    ok, defects = final_check("movie", media)
    assert not ok
    codes = [d["code"] for d in defects]
    assert "duplicate_file_unique_id" in codes

def test_kinochilar_pagination_end():
    # Empty catalog HTML returns empty list
    items = _extract_kinochilar_items_from_html(KINOCHILAR_EMPTY_HTML)
    assert items == []

def test_kinochilar_source_down_graceful_handling():
    # When site is down, returns []
    with patch("urllib.request.urlopen", side_effect=Exception("503 Service Unavailable")):
        items = parse_kinochilar_page("https://kinochilar.com/page/9999/")
        assert items == []


@pytest.mark.asyncio
async def test_kinochilar_missing_hash_returns_none_not_tuple():
    from scraper.telethon_moderator_pipeline import TelethonModeratorPipeline
    from scraper.queue_manager import QueueItem
    pipeline = TelethonModeratorPipeline.__new__(TelethonModeratorPipeline)
    item = QueueItem(
        id="kinochilar_16577",
        source="kinochilar",
        source_id="16577",
        title="Sevgi uchburchagi",
        original_title=None,
        year=2024,
        media_type="movie",
        url="https://kinochilar.com/tarjima-kinolar/16577-sevgi-uchburchagi.html",
        payload=None
    )
    with patch("scraper.kinochilar_parser.fetch_kinochilar_start_hash", return_value=None):
        with patch("scraper.queue_manager.QueueManager.update_status") as mock_st:
            res = await pipeline._fetch_kinochilar_video(item=item, query="16577")
            assert res is None
            assert not isinstance(res, tuple)
            assert item.status == "needs_review"
            assert item.error_message == "missing_start_hash"


@pytest.mark.asyncio
async def test_search_sites_supports_kinochilar():
    """Verify search_sites dispatches to _search_kinochilar when source='kinochilar' or 'all'."""
    from scraper.site_search import search_sites
    from scraper.duplicate_checker import DuplicateCheckResult
    from scraper.queue_manager import QueueItem
    from unittest.mock import AsyncMock

    fake_item = QueueItem(
        id="kinochilar_6882",
        source="kinochilar",
        source_id="6882",
        title="Venom",
        original_title=None,
        year=2018,
        media_type="movie",
        url="https://kinochilar.com/tarjima-kinolar/6882-venom-uzbek-tilida.html",
        poster_url="https://kinochilar.com/uploads/6882.jpg",
        payload={"quality_tag": "1080p"},
    )
    mock_checker = MagicMock()
    mock_checker.check = AsyncMock(return_value=DuplicateCheckResult(is_duplicate=False))
    mock_qm = MagicMock()
    mock_qm.get_item_async = AsyncMock(return_value=None)

    with patch("scraper.site_search._search_kinochilar", new=AsyncMock(return_value=[fake_item]), create=True):
        results = await search_sites("venom", source="kinochilar", checker=mock_checker, qm=mock_qm)
        assert len(results) == 1
        assert results[0]["id"] == "kinochilar_6882"
        assert results[0]["source"] == "kinochilar"
        assert results[0]["title"] == "Venom"
        assert results[0]["code"] == "6882"


def test_matches_series_video_accepts_item_title_keywords():
    """Verify matches_series_video matches donor video caption 'Jek Richer 2-qism' even when TMDb enriched title is 'Reacher'."""
    from scraper.telethon_moderator_pipeline import matches_series_video
    from scraper.queue_manager import QueueItem

    item = QueueItem(
        id="kinochilar_11395",
        source="kinochilar",
        source_id="11395",
        title="Jek Richer",
        original_title="Reacher",
        year=2022,
        media_type="series",
        url="https://kinochilar.com/tarjima-seriallar/11395-jek-richer-barcha-qismlar-uzbek-tilida.html",
    )

    msg = MagicMock()
    msg.id = 306700
    msg.video = MagicMock()
    msg.file.name = "video_11395_720_ep2.mp4"
    msg.text = "🎬 Jek Richer barcha qismlar Uzbek tilida\n🔢 1-Mavsum, 2-qism"

    assert matches_series_video(msg, "Reacher", 2, 15, item=item) is True
    assert item.status != "needs_review"


def test_clean_translated_title_output_strips_gemini_chatter():
    """Verify clean_translated_title_output strips explanatory preamble and extracts the actual title."""
    from app.infrastructure.external.translator import clean_translated_title_output

    raw = 'Xalqaro bozor uchun inglizcha nomi "Ode to My Father" bo\'lgan ushbu film O\'zbekistonda ko\'pincha asl ma\'nosiga yaqin tarjima qilinadi.\n\nOtamga qasida'
    assert clean_translated_title_output(raw, fallback="Otamga qasida") == "Otamga qasida"

    raw_single = 'Xalqaro bozor uchun inglizcha nomi "Ode to My Father" bo\'lgan ushbu film O\'zbekistonda ko\'pincha asl ma\'nosiga yaqin tarjima qilinadi. Otamga qasida'
    assert clean_translated_title_output(raw_single, fallback="Otamga qasida") == "Otamga qasida"


@pytest.mark.asyncio
async def test_reopen_series_episodes_card_resends_start_hash_when_card_turns_to_quality_buttons():
    """Verify _reopen_series_episodes_card re-opens the episodes grid when @kinochilar_fast_bot overwrites the card with quality buttons."""
    from scraper.telethon_moderator_pipeline import TelethonModeratorPipeline
    from scraper.queue_manager import QueueItem
    from unittest.mock import AsyncMock

    pipeline = TelethonModeratorPipeline.__new__(TelethonModeratorPipeline)
    pipeline.client = MagicMock()

    # Initial card was overwritten in-place into quality buttons [['1080p']]
    overwritten_card = MagicMock()
    overwritten_card.id = 307018
    b_q = MagicMock()
    b_q.text = "1080p"
    overwritten_card.buttons = [[b_q]]

    # After re-sending /start <hash>, bot returns a card with ["Qismlar ro'yxati"]
    sent_msg = MagicMock()
    sent_msg.id = 307050

    b_list = MagicMock()
    b_list.text = "Qismlar ro'yxati"
    list_card = MagicMock()
    list_card.id = 307051
    list_card.buttons = [[b_list]]
    list_card.click = AsyncMock()

    # After clicking ["Qismlar ro'yxati"], card edits into ['1-qism', '2-qism', ...]
    b_ep1 = MagicMock()
    b_ep1.text = "1-qism"
    b_ep2 = MagicMock()
    b_ep2.text = "2-qism"
    grid_card = MagicMock()
    grid_card.id = 307051
    grid_card.buttons = [[b_ep1, b_ep2]]

    pipeline.client.get_messages = AsyncMock(side_effect=[overwritten_card, grid_card])
    pipeline.client.send_message = AsyncMock(return_value=sent_msg)

    with patch("scraper.telethon_moderator_pipeline.poll_new_messages", new=AsyncMock(return_value=[list_card])):
        new_card, new_grid_id = await pipeline._reopen_series_episodes_card(
            target_bot="kinochilar_fast_bot",
            episodes_grid_msg_id=307018,
            queries_to_try=["/start o3wdydVgDp4"],
            s_num=1,
            season_entries=[(1, None, None, "1-Mavsum")],
        )
        assert new_card is grid_card
        assert new_grid_id == 307051
        pipeline.client.send_message.assert_called_once_with("kinochilar_fast_bot", "/start o3wdydVgDp4")



