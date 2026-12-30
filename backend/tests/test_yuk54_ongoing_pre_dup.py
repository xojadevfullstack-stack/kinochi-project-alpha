from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from scraper.duplicate_checker import DuplicateChecker, to_slug, to_stem_slug
from scraper.telegram_channel_parser import scan_donor_channel_with_client


@pytest.mark.asyncio
async def test_duplicate_checker_media_type_tv_searches_series_only():
    dc = DuplicateChecker()
    dc._last_cache_time = 10**12
    dc._movies = [
        {
            "id": 900,
            "title": "Yuk 54",
            "release_year": 2026,
            "type": "movie",
            "is_incomplete": False,
            "slug": to_slug("Yuk 54"),
            "stem_slug": to_stem_slug("Yuk 54"),
            "variants_slugs": [to_slug("Yuk 54")],
        }
    ]
    dc._series = [
        {
            "id": 1351,
            "title": "Yuk 54",
            "release_year": 2026,
            "type": "series",
            "status": "ongoing",
            "episode_count": 6,
            "translation_count": 6,
            "is_incomplete": False,
            "slug": to_slug("Yuk 54"),
            "stem_slug": to_stem_slug("Yuk 54"),
            "variants_slugs": [to_slug("Yuk 54")],
        }
    ]
    res = await dc.check(title="Yuk 54", year=2026, media_type="tv")
    assert res.matched_type == "series"
    assert res.matched_id == 1351
    assert res.is_incomplete is True


@pytest.mark.asyncio
async def test_scan_donor_matches_ongoing_incomplete_pre_dup_series():
    donor = SimpleNamespace(
        id=16,
        channel_ref="-1003964860630",
        telegram_chat_id=-1003964860630,
        title="NoverixTv | Movie Base",
        media_type_hint="series",
        min_year=None,
        newest_message_id=100,
        oldest_message_id=50,
        total_forwarded=0,
        last_status="ready",
        last_error=None,
    )
    msg = SimpleNamespace(
        id=101,
        text="Yuk 54 (2026) 1-mavsum 7-qism",
        message="Yuk 54 (2026) 1-mavsum 7-qism",
        video=True,
        media=True,
        file=SimpleNamespace(name="yuk54_7.mp4", size=1_500_000_000, duration=2600, mime_type="video/mp4"),
    )

    class _FakeClient:
        async def get_entity(self, *_a, **_kw):
            return SimpleNamespace(id=3964860630, title="NoverixTv | Movie Base", noforwards=False, forum=False)

        async def iter_messages(self, *_a, **_kw):
            yield msg

    class _FakeDup:
        async def refresh_cache(self):
            return None

        async def check(self, title="", year=None, original_title=None, media_type="tv", tmdb_id=None):
            if media_type == "tv" and not tmdb_id:
                return SimpleNamespace(
                    is_duplicate=False,
                    is_incomplete=True,
                    matched_type="series",
                    matched_id=1351,
                    match_type="exact_slug",
                    matched_title="Yuk 54",
                    matched_year=2026,
                )
            return SimpleNamespace(is_duplicate=False, is_incomplete=False, matched_type=None, matched_id=None, match_type=None)

    enrich_mock = AsyncMock(return_value={"tmdb_id": 347390, "title": "Yuk 54", "release_year": 2026, "tmdb_content_type": "series"})
    pub_mock = AsyncMock(return_value=(1351, True))

    with (
        patch("scraper.telegram_channel_parser._resolve_existing_series_tmdb_and_seasons", new=AsyncMock(return_value=(None, {}))),
        patch("scraper.telegram_channel_parser.enrich_movie_smart", new=enrich_mock),
        patch("scraper.telegram_channel_parser._publish_forwarded_series_episode", new=pub_mock),
        patch("scraper.telegram_channel_parser.report_donor_live_activity", new=AsyncMock()),
    ):
        res = await scan_donor_channel_with_client(_FakeClient(), donor, db=None, dup_checker=_FakeDup(), limit=10, dry_run=False)

    assert enrich_mock.await_count == 0
    assert res["forwarded"] == 1
    assert pub_mock.await_args.args[3]["existing_series_id"] == 1351


@pytest.mark.asyncio
async def test_resolve_existing_series_skips_db_count_cap_for_ongoing():
    from scraper.telegram_channel_parser import _resolve_existing_series_tmdb_and_seasons

    class _FakeSess:
        async def get(self, *_a, **_kw):
            return SimpleNamespace(id=1351, tmdb_id=None, status="ongoing")

        async def execute(self, *_a, **_kw):
            return SimpleNamespace(all=lambda: [(1, 6)])

    tid, counts = await _resolve_existing_series_tmdb_and_seasons(_FakeSess(), 1351)
    assert tid is None
    assert counts == {}

    class _FakeCompletedSess:
        async def get(self, *_a, **_kw):
            return SimpleNamespace(id=1351, tmdb_id=None, status="completed")

        async def execute(self, *_a, **_kw):
            return SimpleNamespace(all=lambda: [(1, 6)])

    tid2, counts2 = await _resolve_existing_series_tmdb_and_seasons(_FakeCompletedSess(), 1351)
    assert tid2 is None
    assert counts2 == {1: 6}


@pytest.mark.asyncio
async def test_scan_donor_ignores_incomplete_pre_dup_if_matched_type_is_movie():
    donor = SimpleNamespace(
        id=16,
        channel_ref="-1003964860630",
        telegram_chat_id=-1003964860630,
        title="NoverixTv | Movie Base",
        media_type_hint="series",
        min_year=None,
        newest_message_id=100,
        oldest_message_id=50,
        total_forwarded=0,
        last_status="ready",
        last_error=None,
    )
    msg = SimpleNamespace(
        id=102,
        text="Yuk 54 (2026) 1-mavsum 1-qism",
        message="Yuk 54 (2026) 1-mavsum 1-qism",
        video=True,
        media=True,
        file=SimpleNamespace(name="yuk54_1.mp4", size=900_000_000, duration=2600, mime_type="video/mp4"),
    )

    class _FakeClient:
        async def get_entity(self, *_a, **_kw):
            return SimpleNamespace(id=3964860630, title="NoverixTv | Movie Base", noforwards=False, forum=False)

        async def iter_messages(self, *_a, **_kw):
            yield msg

    class _FakeDup:
        async def refresh_cache(self):
            return None

        async def check(self, title="", year=None, original_title=None, media_type="tv", tmdb_id=None):
            if media_type == "tv" and not tmdb_id:
                return SimpleNamespace(
                    is_duplicate=True,
                    is_incomplete=False,
                    matched_type="movie",
                    matched_id=900,
                    match_type="exact_slug",
                    matched_title="Yuk 54",
                    matched_year=2026,
                )
            return SimpleNamespace(is_duplicate=False, is_incomplete=False, matched_type=None, matched_id=None, match_type=None)

    enrich_mock = AsyncMock(return_value={"tmdb_id": 347390, "title": "Yuk 54", "release_year": 2026, "tmdb_content_type": "series"})
    pub_mock = AsyncMock(return_value=(1381, True))

    with (
        patch("scraper.telegram_channel_parser.enrich_movie_smart", new=enrich_mock),
        patch("scraper.telegram_channel_parser._publish_forwarded_series_episode", new=pub_mock),
        patch("scraper.telegram_channel_parser.report_donor_live_activity", new=AsyncMock()),
    ):
        res = await scan_donor_channel_with_client(_FakeClient(), donor, db=None, dup_checker=_FakeDup(), limit=10, dry_run=False)

    assert enrich_mock.await_count == 1
    assert res["forwarded"] == 1
    assert pub_mock.await_args.args[3].get("existing_series_id") is None
