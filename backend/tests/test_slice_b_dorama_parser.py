"""RED/GREEN tests for Slice B: Dorama & donor channel parser fixes."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from scraper.telegram_channel_parser import (
    parse_channel_video_post,
    scan_donor_channel_with_client,
)


def test_dorama_prefix_season_episode_and_newline_isolation():
    res = parse_channel_video_post(
        text="🎬 Goblin (2016)\nQism: 4\nMavsum: 1",
        filename="goblin.mp4",
        duration_sec=3900,
        media_type_hint="dorama",
    )
    assert res["skip_reason"] is None
    assert res["media_type"] == "series"
    assert res["season_number"] == 1
    assert res["season_explicit"] is True
    assert res["episode_number"] == 4
    assert res["title"] == "Goblin"


def test_dorama_ep_prefix_and_1x04_formats():
    weak = parse_channel_video_post(
        text="Weak Hero Class 1 Ep. 4 (2022)",
        duration_sec=2400,
        media_type_hint="dorama",
    )
    assert weak["skip_reason"] is None
    assert weak["media_type"] == "series"
    assert weak["episode_number"] == 4
    assert "Weak Hero Class 1" in weak["title"]

    aouad = parse_channel_video_post(
        text="All of Us Are Dead 1x04 (2022)",
        filename="aouad_1x04.mp4",
        duration_sec=3600,
        media_type_hint="dorama",
    )
    assert aouad["skip_reason"] is None
    assert aouad["media_type"] == "series"
    assert aouad["season_number"] == 1
    assert aouad["season_explicit"] is True
    assert aouad["episode_number"] == 4
    assert aouad["title"] == "All of Us Are Dead"


def test_dorama_title_cleanup_qismi_dot_and_promo_prefix():
    qismi = parse_channel_video_post(
        text="Ko'rkam yigitlar 3-qismi",
        duration_sec=3500,
        media_type_hint="dorama",
    )
    assert qismi["title"] == "Ko'rkam yigitlar"
    assert qismi["episode_number"] == 3

    dot_ep = parse_channel_video_post(
        text="Alximiya ruhlari 1-qism. 2022",
        duration_sec=4500,
        media_type_hint="dorama",
    )
    assert dot_ep["title"] == "Alximiya ruhlari"
    assert dot_ep["episode_number"] == 1

    promo = parse_channel_video_post(
        text="Eng yaxshi koreys dorama! Kalmar o'yini 2-qism",
        duration_sec=3300,
        media_type_hint="dorama",
    )
    assert promo["title"] == "Kalmar o'yini"
    assert promo["episode_number"] == 2


def test_dorama_hint_bare_filename_no_ep_short_and_koreys_tag():
    bare_num = parse_channel_video_post(
        text="Koreys dorama: Goblin (2016)",
        filename="01.mp4",
        duration_sec=3900,
        media_type_hint="dorama",
    )
    assert bare_num["media_type"] == "series"
    assert bare_num["episode_number"] == 1

    dash_num = parse_channel_video_post(
        text="",
        filename="Goblin - 04 [720p].mp4",
        duration_sec=3900,
        media_type_hint="dorama",
    )
    assert dash_num["media_type"] == "series"
    assert dash_num["episode_number"] == 4

    short_no_ep = parse_channel_video_post(
        text="🎬 Qisqa dorama (2025)\n#dorama",
        duration_sec=2280,
        media_type_hint="dorama",
    )
    assert short_no_ep["skip_reason"] is None
    assert short_no_ep["media_type"] == "series"

    koreys_auto = parse_channel_video_post(
        text="🎬 Oila qadri (2024)\n2-qism\n#koreys",
        duration_sec=3600,
        media_type_hint="auto",
    )
    assert koreys_auto["category_hint"] == "dorama"


@pytest.mark.asyncio
async def test_scan_pre_dup_does_not_overwrite_tmdb_id_with_local_series_id():
    donor = SimpleNamespace(
        id=100,
        channel_ref="test_dorama_predup",
        title="Test Dorama",
        media_type_hint="dorama",
        min_year=None,
        newest_message_id=0,
        oldest_message_id=0,
        total_forwarded=0,
        forwards_allowed=True,
        last_status="ready",
        last_error=None,
        last_scanned_at=None,
        telegram_chat_id=None,
    )
    msg = SimpleNamespace(
        id=20,
        text="Boshqa dorama (2024)\n2-qism",
        message="Boshqa dorama (2024)\n2-qism",
        video=True,
        file=SimpleNamespace(name="b2.mp4", duration=3600, size=300_000_000, mime_type="video/mp4"),
        media=object(),
        reply_to=None,
    )
    client = MagicMock()
    client.get_me = AsyncMock(return_value=SimpleNamespace(premium=False))

    async def _iter(*a, **kw):
        yield msg

    client.iter_messages = _iter
    fake_dup = MagicMock()
    fake_dup.refresh_cache = AsyncMock()
    fake_dup.check = AsyncMock(
        return_value=SimpleNamespace(is_duplicate=True, match_type="exact_slug", matched_id=123, matched_title="Boshqa", matched_year=2024)
    )
    captured = {}

    async def _fake_pub(c, m, parsed, meta, src, progress_cb=None):
        captured.update(meta)
        return 123, True

    with patch("scraper.telegram_channel_parser._resolve_telethon_entity", new=AsyncMock(return_value=SimpleNamespace(id=1, title="TD", noforwards=False, forum=False))), \
         patch("scraper.telegram_channel_parser._resolve_existing_series_tmdb_and_seasons", new=AsyncMock(return_value=(None, {1: 16}))), \
         patch("scraper.telegram_channel_parser._publish_forwarded_series_episode", new=_fake_pub), \
         patch("scraper.telegram_channel_parser.report_donor_live_activity", new=AsyncMock()):
        res = await scan_donor_channel_with_client(client, donor, db=None, dup_checker=fake_dup, limit=10, dry_run=False)

    assert res["forwarded"] == 1
    assert captured["existing_series_id"] == 123
    assert captured["tmdb_id"] is None
