"""TDD tests for donor caption parsing: Uz (Original) split, Janr extraction, and dry-run summary persistence."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest


def test_parse_channel_video_post_splits_parenthesized_original_title_and_extracts_genres():
    from scraper.telegram_channel_parser import parse_channel_video_post

    cap = (
        "Nomi: Doktor Kim (Doctor Who) (2005)\n"
        "O'zbek tilida: (HD / Professional)\n"
        "Janr: Fantastika, Sarguzasht, Komediya\n"
        "2-qism\n"
        "Davlat: Buyuk Britaniya"
    )
    parsed = parse_channel_video_post(text=cap, filename="", duration_sec=2700, media_type_hint="auto")
    assert parsed["title"] == "Doktor Kim"
    assert parsed.get("original_title") == "Doctor Who"
    assert parsed["year"] == 2005
    assert parsed["source_genres"] == "Fantastika, Sarguzasht, Komediya"


def test_parse_channel_video_post_ignores_metadata_parentheticals_as_original_title():
    from scraper.telegram_channel_parser import parse_channel_video_post

    for cap in (
        "Nomi: Super Film (O'zbek tilida) (2024)\nJanr: Jangari",
        "Nomi: Katta Serial (1-fasl) (2024)\n2-qism",
        "Nomi: Yangi Kino (1080p) (2025)",
        "Nomi: Qishki Qissa (HD) (2023)",
    ):
        parsed = parse_channel_video_post(text=cap, filename="", duration_sec=5400, media_type_hint="auto")
        assert parsed.get("original_title") is None, f"False original_title for {cap!r}: {parsed}"


@pytest.mark.asyncio
async def test_scan_donor_dry_run_persists_summary_to_live_activity():
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    donor = SimpleNamespace(
        id=12,
        channel_ref="Minxotv_Arxiv",
        title="MinxoTv arxiv",
        telegram_chat_id=-1002370112259,
        media_type_hint="dorama",
        min_year=None,
        forwards_allowed=True,
        newest_message_id=0,
        oldest_message_id=0,
        total_forwarded=0,
        last_status="dry_run_requested",
        last_error=None,
        last_scanned_at=None,
    )
    ent = SimpleNamespace(id=2370112259, title="MinxoTv arxiv", noforwards=False, forum=False)
    fake_msg = SimpleNamespace(
        id=100,
        text="Nomi: G'alati Hisoblagich (The Uncanny Counter) (2020)\n1-qism",
        message="",
        media=SimpleNamespace(document=object()),
        file=SimpleNamespace(name="ep1.mp4", size=500 * 1024 * 1024, duration=3600),
    )

    async def _fake_iter(*args, **kwargs):
        yield fake_msg

    client = SimpleNamespace(iter_messages=_fake_iter)
    mock_report = AsyncMock()
    with (
        patch("scraper.telegram_channel_parser._resolve_telethon_entity", AsyncMock(return_value=ent)),
        patch("scraper.telegram_channel_parser.enrich_movie_smart", AsyncMock(return_value={"tmdb_id": 110642, "title": "G'alati Hisoblagich", "tmdb_content_type": "series"})),
        patch("scraper.telegram_channel_parser.report_donor_live_activity", mock_report),
    ):
        res = await scan_donor_channel_with_client(client, donor, db=None, limit=3, dry_run=True)

    assert res["scanned"] == 1
    assert any(c.kwargs.get("last_summary") for c in mock_report.await_args_list), "dry_run must save last_summary"
