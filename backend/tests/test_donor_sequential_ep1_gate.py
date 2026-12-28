"""TDD tests for forum topic-scoped ep-1 peek and waiting_for_ep1 sequential gate."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest


def _make_topic_video_msg(mid: int, text: str, topic_id: int, duration: int = 2700, size: int = 300_000_000):
    return SimpleNamespace(
        id=mid,
        text=text,
        message=text,
        media=SimpleNamespace(document=object()),
        file=SimpleNamespace(name="ep.mp4", duration=duration, size=size),
        reply_to=SimpleNamespace(reply_to_top_id=topic_id, reply_to_msg_id=topic_id, forum_topic=True),
    )


@pytest.mark.asyncio
async def test_forum_peek_uses_reply_to_topic_and_inherits_topic_title():
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    donor = SimpleNamespace(
        id=12,
        title="MinxoTv arxiv",
        channel_ref="Minxotv_Arxiv",
        telegram_chat_id=-1002370112259,
        media_type_hint="dorama",
        min_year=None,
        forwards_allowed=True,
        newest_message_id=10575,
        oldest_message_id=10571,
        total_forwarded=0,
        last_status="ready",
        last_error=None,
        last_scanned_at=None,
    )
    # Initial backfill sees only ep 11 in topic 500
    top_msgs = [_make_topic_video_msg(10570, "O'n ikki xat 11-qism", topic_id=500)]
    # Earlier topic messages have minimal captions without series title (must inherit topic title)
    topic_earlier = [
        _make_topic_video_msg(10401, "1-qism", topic_id=500),
        _make_topic_video_msg(10402, "2-qism", topic_id=500),
    ]
    iter_calls: list[dict] = []

    class _FakeClient:
        async def get_me(self):
            return SimpleNamespace(premium=False)

        async def iter_messages(self, entity, limit=15, min_id=0, max_id=0, reverse=False, reply_to=None):
            iter_calls.append({"min_id": min_id, "max_id": max_id, "reply_to": reply_to})
            if min_id:
                return
            if max_id == 10571 and reply_to is None:
                for m in top_msgs:
                    yield m
            elif reply_to == 500 and max_id == 10570:
                for m in topic_earlier:
                    yield m

    published_eps: list[int] = []

    async def _fake_pub(client, msg, parsed, meta, source_type, progress_cb=None):
        published_eps.append(int(parsed["episode_number"]))
        return 1271, True

    fake_dup = SimpleNamespace(
        refresh_cache=AsyncMock(),
        check=AsyncMock(return_value=SimpleNamespace(is_duplicate=False, matched_id=None)),
    )

    with (
        patch("scraper.telegram_channel_parser._resolve_telethon_entity", new=AsyncMock(return_value=SimpleNamespace(id=2370112259, title="MinxoTv arxiv", noforwards=False, forum=True))),
        patch("scraper.telegram_channel_parser._fetch_forum_topic_titles", new=AsyncMock(return_value={500: "O'n ikki xat"})),
        patch("scraper.telegram_channel_parser._get_existing_season_episodes", new=AsyncMock(return_value=set())),
        patch("scraper.telegram_channel_parser.enrich_movie_smart", new=AsyncMock(return_value={"tmdb_id": 263292, "title": "O'n ikki xat", "release_year": 2025, "tmdb_content_type": "series"})),
        patch("scraper.telegram_channel_parser._publish_forwarded_series_episode", new=_fake_pub),
        patch("scraper.telegram_channel_parser.report_donor_live_activity", new=AsyncMock()),
    ):
        res = await scan_donor_channel_with_client(_FakeClient(), donor, db=None, dup_checker=fake_dup, limit=5, max_forward=2, dry_run=False)

    assert any(c["reply_to"] == 500 for c in iter_calls)
    assert res["forwarded"] == 2
    assert published_eps == [1, 2]


@pytest.mark.asyncio
async def test_blocks_ep_gt_1_for_empty_season_when_ep1_missing():
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    donor = SimpleNamespace(
        id=12,
        title="MinxoTv arxiv",
        channel_ref="Minxotv_Arxiv",
        telegram_chat_id=-1002370112259,
        media_type_hint="dorama",
        min_year=None,
        forwards_allowed=True,
        newest_message_id=10575,
        oldest_message_id=10571,
        total_forwarded=0,
        last_status="ready",
        last_error=None,
        last_scanned_at=None,
    )
    top_msgs = [_make_topic_video_msg(10570, "O'n ikki xat 11-qism", topic_id=500)]

    class _FakeClient:
        async def get_me(self):
            return SimpleNamespace(premium=False)

        async def iter_messages(self, entity, limit=15, min_id=0, max_id=0, reverse=False, reply_to=None):
            if min_id or reply_to is not None:
                return
            for m in top_msgs:
                yield m

    pub_mock = AsyncMock(return_value=(1271, True))
    fake_dup = SimpleNamespace(
        refresh_cache=AsyncMock(),
        check=AsyncMock(return_value=SimpleNamespace(is_duplicate=False, matched_id=None)),
    )

    with (
        patch("scraper.telegram_channel_parser._resolve_telethon_entity", new=AsyncMock(return_value=SimpleNamespace(id=2370112259, title="MinxoTv arxiv", noforwards=False, forum=True))),
        patch("scraper.telegram_channel_parser._fetch_forum_topic_titles", new=AsyncMock(return_value={500: "O'n ikki xat"})),
        patch("scraper.telegram_channel_parser._get_existing_season_episodes", new=AsyncMock(return_value=set())),
        patch("scraper.telegram_channel_parser.enrich_movie_smart", new=AsyncMock(return_value={"tmdb_id": 263292, "title": "O'n ikki xat", "release_year": 2025, "tmdb_content_type": "series"})),
        patch("scraper.telegram_channel_parser._publish_forwarded_series_episode", new=pub_mock),
        patch("scraper.telegram_channel_parser.report_donor_live_activity", new=AsyncMock()),
    ):
        res = await scan_donor_channel_with_client(_FakeClient(), donor, db=None, dup_checker=fake_dup, limit=5, max_forward=2, dry_run=False)

    assert res["forwarded"] == 0
    assert res["skipped"] == 1
    assert res["items"][0]["status"] == "waiting_for_ep1"
    pub_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_allows_gap_fill_when_season_already_has_episodes():
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    donor = SimpleNamespace(
        id=1,
        title="KINO BAZA SERIALLAR",
        channel_ref="kinobazabor_seriallar",
        telegram_chat_id=-1003762755665,
        media_type_hint="auto",
        min_year=None,
        forwards_allowed=True,
        newest_message_id=4840,
        oldest_message_id=4077,
        total_forwarded=103,
        last_status="ready",
        last_error=None,
        last_scanned_at=None,
    )
    msgs = [
        SimpleNamespace(
            id=4065,
            text="Vampir kundaligi (2009) 6-mavsum 11-qism",
            message="Vampir kundaligi (2009) 6-mavsum 11-qism",
            media=SimpleNamespace(document=object()),
            file=SimpleNamespace(name="tvd.mp4", duration=2580, size=872_663_075),
        )
    ]

    class _FakeClient:
        async def get_me(self):
            return SimpleNamespace(premium=False)

        async def iter_messages(self, entity, limit=15, min_id=0, max_id=0, reverse=False, reply_to=None):
            if min_id:
                return
            for m in msgs:
                yield m

    pub_mock = AsyncMock(return_value=(1004, True))
    fake_dup = SimpleNamespace(
        refresh_cache=AsyncMock(),
        check=AsyncMock(return_value=SimpleNamespace(is_duplicate=True, matched_id=1004, match_type="exact_slug", matched_title="Vampir kundaligi", matched_year=2009)),
    )

    with (
        patch("scraper.telegram_channel_parser._resolve_telethon_entity", new=AsyncMock(return_value=SimpleNamespace(id=3762755665, title="KINO BAZA SERIALLAR", noforwards=False, forum=False))),
        patch("scraper.telegram_channel_parser._get_existing_season_episodes", new=AsyncMock(return_value={1, 2, 3, 4, 5})),
        patch("scraper.telegram_channel_parser._resolve_existing_series_tmdb_and_seasons", new=AsyncMock(return_value=(18165, {6: 22}))),
        patch("scraper.telegram_channel_parser._publish_forwarded_series_episode", new=pub_mock),
        patch("scraper.telegram_channel_parser.report_donor_live_activity", new=AsyncMock()),
    ):
        res = await scan_donor_channel_with_client(_FakeClient(), donor, db=None, dup_checker=fake_dup, limit=5, max_forward=2, dry_run=False)

    assert res["forwarded"] == 1
    pub_mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_blocks_season_gt_1_ep1_when_season_1_is_empty():
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    donor = SimpleNamespace(
        id=14,
        title="Turk seriallari",
        channel_ref="turkish_seriallars",
        telegram_chat_id=-100111222333,
        media_type_hint="series",
        min_year=None,
        forwards_allowed=True,
        newest_message_id=7322,
        oldest_message_id=4300,
        total_forwarded=43,
        last_status="ready",
        last_error=None,
        last_scanned_at=None,
    )
    msgs = [
        SimpleNamespace(
            id=4290,
            text="Qog'oz uy 5-mavsum 1-qism",
            message="Qog'oz uy 5-mavsum 1-qism",
            media=SimpleNamespace(document=object()),
            file=SimpleNamespace(name="lcdp_s5e1.mp4", duration=2800, size=500_000_000),
        )
    ]

    class _FakeClient:
        async def get_me(self):
            return SimpleNamespace(premium=False)

        async def iter_messages(self, entity, limit=15, min_id=0, max_id=0, reverse=False, reply_to=None):
            if min_id:
                return
            for m in msgs:
                yield m

    pub_mock = AsyncMock(return_value=(1286, True))
    fake_dup = SimpleNamespace(
        refresh_cache=AsyncMock(),
        check=AsyncMock(return_value=SimpleNamespace(is_duplicate=False, matched_id=None)),
    )

    with (
        patch("scraper.telegram_channel_parser._resolve_telethon_entity", new=AsyncMock(return_value=SimpleNamespace(id=111222333, title="Turk seriallari", noforwards=False, forum=False))),
        patch("scraper.telegram_channel_parser._get_existing_season_episodes", new=AsyncMock(return_value=set())),
        patch("scraper.telegram_channel_parser.enrich_movie_smart", new=AsyncMock(return_value={"tmdb_id": 71446, "title": "Qog'oz uy", "release_year": 2017, "tmdb_content_type": "series", "season_counts": {1: 13, 5: 10}})),
        patch("scraper.telegram_channel_parser._publish_forwarded_series_episode", new=pub_mock),
        patch("scraper.telegram_channel_parser.report_donor_live_activity", new=AsyncMock()),
    ):
        res = await scan_donor_channel_with_client(_FakeClient(), donor, db=SimpleNamespace(commit=AsyncMock(), rollback=AsyncMock()), dup_checker=fake_dup, limit=5, max_forward=2, dry_run=False)

    assert res["forwarded"] == 0
    assert res["skipped"] == 1
    assert res["items"][0]["status"] == "waiting_for_s1e1"
    pub_mock.assert_not_awaited()


def test_parse_normalizes_math_bold_unicode_nfkc():
    from scraper.telegram_channel_parser import parse_channel_video_post

    parsed = parse_channel_video_post(
        text="𝐈𝐬𝐡𝐪 𝐬𝐨𝐡𝐢𝐥𝐥𝐚𝐫𝐢 100-𝐪𝐢𝐬𝐦 𝐨'𝐳𝐛𝐞𝐤 𝐭𝐢𝐥𝐢𝐝𝐚",
        filename="ishq.mp4",
        duration_sec=2700,
        media_type_hint="series",
    )
    assert parsed.get("skip_reason") is None
    assert parsed.get("episode_number") == 100
    assert "Ishq sohillari" in (parsed.get("title") or "")
