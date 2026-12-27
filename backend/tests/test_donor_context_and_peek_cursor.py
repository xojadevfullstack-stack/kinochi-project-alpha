"""TDD tests for donor channel context enrichment, Turkish/Korean Gemini prompt, and peeked backfill cursor stall."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def _make_video_msg(mid: int, text: str, filename: str = "ep.mp4", duration: int = 2700, size: int = 300_000_000):
    return SimpleNamespace(
        id=mid,
        text=text,
        message=text,
        media=SimpleNamespace(document=object()),
        file=SimpleNamespace(name=filename, duration=duration, size=size),
    )


@pytest.mark.asyncio
async def test_enrich_receives_donor_channel_title_context_when_valid():
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    donor = SimpleNamespace(
        id=14,
        title="Turk seriallari",
        channel_ref="turkish_seriallars",
        telegram_chat_id=-100999,
        media_type_hint="series",
        min_year=None,
        forwards_allowed=True,
        newest_message_id=7322,
        oldest_message_id=7317,
        total_forwarded=0,
        last_status="ready",
        last_error=None,
        last_scanned_at=None,
    )
    msgs = [_make_video_msg(7316, "Ishqning ta'rifi\n1-qism")]

    class _FakeClient:
        async def get_me(self):
            return SimpleNamespace(premium=False)

        async def iter_messages(self, entity, limit=15, min_id=0, max_id=0, reverse=False):
            if min_id:
                return
            for m in msgs:
                yield m

    captured: list[dict] = []

    async def _fake_enrich(title, year=None, caption=None, **kwargs):
        captured.append({"title": title, "caption": caption, "media_type": kwargs.get("media_type")})
        return {"tmdb_id": None, "title": title}

    fake_dup = SimpleNamespace(
        refresh_cache=AsyncMock(),
        check=AsyncMock(return_value=SimpleNamespace(is_duplicate=False, matched_id=None)),
    )

    with (
        patch("scraper.telegram_channel_parser._resolve_telethon_entity", new=AsyncMock(return_value=SimpleNamespace(id=999, title="Turk seriallari", noforwards=False, forum=False))),
        patch("scraper.telegram_channel_parser.enrich_movie_smart", new=_fake_enrich),
        patch("scraper.telegram_channel_parser.report_donor_live_activity", new=AsyncMock()),
    ):
        await scan_donor_channel_with_client(_FakeClient(), donor, db=None, dup_checker=fake_dup, limit=5, dry_run=True)

    assert len(captured) == 1
    assert "Turk seriallari" in (captured[0]["caption"] or "")


@pytest.mark.asyncio
async def test_backfill_peeked_all_skipped_advances_oldest_message_id():
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    donor = SimpleNamespace(
        id=14,
        title="Turk seriallari",
        channel_ref="turkish_seriallars",
        telegram_chat_id=-100999,
        media_type_hint="series",
        min_year=None,
        forwards_allowed=True,
        newest_message_id=7322,
        oldest_message_id=7317,
        total_forwarded=0,
        last_status="ready",
        last_error=None,
        last_scanned_at=None,
    )
    # Initial backfill batch starts at ep 5 (triggers peek deeper)
    top_batch = [
        _make_video_msg(7316, "Ishqning ta'rifi\n5-qism"),
        _make_video_msg(7315, "Ishqning ta'rifi\n4-qism"),
    ]
    deeper_batch = [
        _make_video_msg(7314, "Ishqning ta'rifi\n3-qism"),
        _make_video_msg(7313, "Ishqning ta'rifi\n2-qism"),
        _make_video_msg(7312, "Ishqning ta'rifi\n1-qism"),
    ]

    class _FakeClient:
        async def get_me(self):
            return SimpleNamespace(premium=False)

        async def iter_messages(self, entity, limit=15, min_id=0, max_id=0, reverse=False):
            if min_id:
                return
            if max_id == 7317:
                for m in top_batch:
                    yield m
            elif max_id == 7315:
                for m in deeper_batch:
                    yield m

    fake_dup = SimpleNamespace(
        refresh_cache=AsyncMock(),
        check=AsyncMock(return_value=SimpleNamespace(is_duplicate=False, matched_id=None)),
    )

    with (
        patch("scraper.telegram_channel_parser._resolve_telethon_entity", new=AsyncMock(return_value=SimpleNamespace(id=999, title="Turk seriallari", noforwards=False, forum=False))),
        patch("scraper.telegram_channel_parser.enrich_movie_smart", new=AsyncMock(return_value={"tmdb_id": None, "title": "Ishqning ta'rifi"})),
        patch("scraper.telegram_channel_parser._get_existing_season_episodes", new=AsyncMock(return_value=set())),
        patch("scraper.telegram_channel_parser.report_donor_live_activity", new=AsyncMock()),
    ):
        res = await scan_donor_channel_with_client(_FakeClient(), donor, db=None, dup_checker=fake_dup, limit=5, max_forward=2, dry_run=False)

    assert res["forwarded"] == 0
    assert res["errors"] == 0
    assert res["skipped"] == 3
    # Must advance past the permanently unmatchable peeked batch so next tick does not loop forever!
    assert donor.oldest_message_id == 7312


@pytest.mark.asyncio
async def test_gemini_identify_prompt_includes_turkish_and_korean_series_rule():
    from scraper.smart_enricher import gemini_identify_movie

    captured_prompts: list[str] = []

    async def _fake_post(self, url, json=None, **kwargs):
        captured_prompts.append(json["contents"][0]["parts"][0]["text"])
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {"candidates": [{"content": {"parts": [{"text": '{"clean_uz_title":"Ishqning ta\'rifi","original_title":"Aşkın Tarifi","search_title_en":"Recipe of Love","search_title_ru":"Рецепт любви","release_year":2021}'}]}}]}
        return resp

    with (
        patch("app.core.gemini_keys.resolve_gemini_keys", return_value=["fake-key"]),
        patch("app.core.gemini_keys.is_key_model_cooled_down", return_value=False),
        patch("httpx.AsyncClient.post", new=_fake_post),
    ):
        out = await gemini_identify_movie("Ishqning ta'rifi", media_type="series", caption="Kanal: Turk seriallari")

    assert out is not None
    assert len(captured_prompts) == 1
    prompt = captured_prompts[0].lower()
    assert "turk" in prompt and "koreys" in prompt
    assert "aşkın tarifi" in prompt
