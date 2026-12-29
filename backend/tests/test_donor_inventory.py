"""TDD tests for read-only 2026 Telegram donor channel inventory."""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest


def _make_video_msg(
    mid: int,
    dt: datetime,
    text: str,
    *,
    filename: str = "",
    size_mb: float = 350.0,
    duration_sec: int = 2700,
    w: int = 1920,
    h: int = 1080,
    topic_id: int | None = None,
):
    attrs = [
        SimpleNamespace(duration=duration_sec, w=w, h=h),
        SimpleNamespace(file_name=filename) if filename else SimpleNamespace(),
    ]
    # Add filename attr with explicit class name only when provided
    doc = SimpleNamespace(
        size=int(size_mb * 1024 * 1024),
        mime_type="video/mp4",
        attributes=attrs,
    )
    reply_to = SimpleNamespace(reply_to_top_id=topic_id, reply_to_msg_id=topic_id) if topic_id else None
    return SimpleNamespace(id=mid, date=dt, message=text, video=doc, document=doc, reply_to=reply_to)


def _make_text_msg(mid: int, dt: datetime, text: str, *, topic_id: int | None = None):
    reply_to = SimpleNamespace(reply_to_top_id=topic_id, reply_to_msg_id=topic_id) if topic_id else None
    return SimpleNamespace(id=mid, date=dt, message=text, video=None, document=None, reply_to=reply_to)


class _FakeForumClient:
    def __init__(self, topics_pages, topic_msgs_asc, search_hits, totals):
        self._topics_pages = list(topics_pages)
        self._page_idx = 0
        self._topic_msgs_asc = topic_msgs_asc
        self._search_hits = search_hits
        self._totals = totals
        self.calls = []

    async def __call__(self, req):
        self.calls.append(type(req).__name__)
        if self._page_idx >= len(self._topics_pages):
            return SimpleNamespace(topics=[])
        batch = self._topics_pages[self._page_idx]
        self._page_idx += 1
        return SimpleNamespace(topics=batch)

    async def iter_messages(self, entity, limit=None, search=None, reply_to=None, reverse=False, filter=None):
        if search is not None:
            for m in self._search_hits[: limit or len(self._search_hits)]:
                yield m
            return
        if reply_to is not None:
            seq = list(self._topic_msgs_asc.get(reply_to, []))
            if not reverse:
                seq = list(reversed(seq))
            for m in seq[: limit or len(seq)]:
                yield m
            return

    async def get_messages(self, entity, limit=0, reply_to=None, filter=None):
        return SimpleNamespace(total=self._totals.get(reply_to, 0))


@pytest.mark.asyncio
async def test_fetch_all_forum_topics_paginates():
    from scraper.donor_inventory import fetch_all_forum_topics

    page1 = [SimpleNamespace(id=i, title=f"T{i}", date=datetime(2026, 6, 1, tzinfo=timezone.utc)) for i in range(1, 101)]
    page2 = [SimpleNamespace(id=101, title="T101", date=datetime(2026, 5, 1, tzinfo=timezone.utc))]
    client = _FakeForumClient([page1, page2], {}, [], {})
    ent = SimpleNamespace(id=999, forum=True)

    topics = await fetch_all_forum_topics(client, ent, max_topics=150)
    assert len(topics) == 101
    assert topics[0]["id"] == 1
    assert topics[-1]["title"] == "T101"


@pytest.mark.asyncio
async def test_forum_inventory_reads_inside_topics_and_keeps_them_separate():
    from scraper.donor_inventory import collect_donor_2026_inventory

    # Topic titles do NOT mention "2026" — must still detect via inside messages!
    t1 = SimpleNamespace(id=10, title="Yangi Serial Alpha", date=datetime(2026, 12, 1, tzinfo=timezone.utc))
    t2 = SimpleNamespace(id=20, title="Yangi Serial Beta", date=datetime(2026, 11, 20, tzinfo=timezone.utc))
    topic_msgs = {
        10: [
            _make_text_msg(100, datetime(2026, 3, 1, tzinfo=timezone.utc), "Nomi: Alpha\nYil: 2026\nTil: O'zbek", topic_id=10),
            _make_video_msg(101, datetime(2026, 3, 2, tzinfo=timezone.utc), "Alpha 1-qism 1080p", size_mb=420, topic_id=10),
            _make_video_msg(112, datetime(2026, 12, 20, tzinfo=timezone.utc), "Alpha 12-qism 720p", size_mb=2100, w=1280, h=720, topic_id=10),
        ],
        20: [
            _make_text_msg(200, datetime(2026, 4, 1, tzinfo=timezone.utc), "Nomi: Beta\nYil: 2026\nTil: Rus", topic_id=20),
            _make_video_msg(201, datetime(2026, 4, 2, tzinfo=timezone.utc), "Beta 1-qism 1080p", size_mb=300, topic_id=20),
        ],
    }
    client = _FakeForumClient([[t1, t2]], topic_msgs, [], {10: 12, 20: 5})
    entity = SimpleNamespace(id=3964860630, title="CHOPAR TV", forum=True, noforwards=False)
    donor = SimpleNamespace(id=17, title="CHOPAR TV", channel_ref="https://t.me/+abc", media_type_hint="series")
    db_index = [{"kind": "series", "id": 1345, "title": "Beta", "title_en": "Beta", "title_ru": None, "year": 2026, "status": "published"}]

    report = await collect_donor_2026_inventory(
        client, donor, entity=entity, db_index=db_index, max_topics=50, pacing_sec=0.0
    )

    assert report["is_forum"] is True
    assert report["telegram_chat_id"] == -1003964860630
    assert report["forwards_allowed"] is True
    assert report["stats"]["topics_total"] == 2
    assert len(report["items"]) == 2

    by_topic = {it["topic_id"]: it for it in report["items"]}
    alpha = by_topic[10]
    assert alpha["topic_title"] == "Yangi Serial Alpha"
    assert alpha["year"] == 2026
    assert alpha["episodes_count"] == 12
    assert alpha["over_2gb_count"] == 1
    assert alpha["total_size_mb"] == 2520.0
    assert set(alpha["qualities"]) >= {"1080p", "720p"}
    assert alpha["in_db"] is False
    assert alpha["first_msg_id"] == 100
    assert alpha["last_msg_id"] == 112

    beta = by_topic[20]
    assert beta["episodes_count"] == 5
    assert beta["in_db"] is True
    assert "S#1345" in (beta["db_match"] or "")


@pytest.mark.asyncio
async def test_non_forum_inventory_stops_before_2026_and_uses_resolution_fallback():
    from scraper.donor_inventory import collect_donor_2026_inventory

    class _NonForumClient:
        async def iter_messages(self, entity, limit=None, search=None, filter=None):
            if search == "2026":
                yield _make_video_msg(500, datetime(2026, 12, 10, tzinfo=timezone.utc), "Nomi: Godzilla Minus Zero\nYil: 2026\nTil: O'zbek", size_mb=1500, duration_sec=6900, w=1920, h=1080)
                return
            # Reverse video stream: 2026 video, then 2025 video (must stop at 2025!)
            yield _make_video_msg(501, datetime(2026, 11, 5, tzinfo=timezone.utc), "Digger 2026", size_mb=1200, duration_sec=6000, w=1280, h=720)
            yield _make_video_msg(400, datetime(2025, 12, 31, tzinfo=timezone.utc), "Old 2025 Movie", size_mb=1000, duration_sec=5400, w=1920, h=1080)

    entity = SimpleNamespace(id=123456, title="HD FILM UZ", forum=False, noforwards=False)
    donor = SimpleNamespace(id=18, title="HD FILM UZ", channel_ref="HD_FILMUZ", media_type_hint="auto")
    report = await collect_donor_2026_inventory(
        _NonForumClient(), donor, entity=entity, db_index=[], max_video_scan=50, pacing_sec=0.0
    )

    assert report["is_forum"] is False
    titles = [it["title"] for it in report["items"]]
    assert any("Godzilla" in t for t in titles)
    assert any("Digger" in t for t in titles)
    assert not any("Old 2025" in t for t in titles)

    digger = next(it for it in report["items"] if "Digger" in it["title"])
    assert "720p" in digger["qualities"]
    assert digger["telegram_chat_id"] == -100123456


@pytest.mark.asyncio
async def test_format_inventory_summary_includes_counts():
    from scraper.donor_inventory import format_inventory_summary

    rep = {
        "donor_id": 17,
        "channel_title": "CHOPAR TV",
        "telegram_chat_id": -1003964860630,
        "is_forum": True,
        "forwards_allowed": True,
        "stats": {
            "topics_total": 120,
            "search_2026_hits": 40,
            "items_found": 15,
            "missing_in_db": 9,
            "flood_wait": False,
        },
        "items": [],
    }
    msg = format_inventory_summary(rep)
    assert "CHOPAR TV" in msg
    assert "120" in msg
    assert "9" in msg
    assert "-1003964860630" in msg


@pytest.mark.asyncio
async def test_inventory_handles_flood_wait_gracefully():
    from telethon.errors import FloodWaitError
    from scraper.donor_inventory import collect_donor_2026_inventory

    class _FloodClient:
        async def iter_messages(self, entity, limit=None, search=None, filter=None):
            if search == "2026":
                yield _make_video_msg(900, datetime(2026, 10, 1, tzinfo=timezone.utc), "Nomi: SafeHit\nYil: 2026", duration_sec=6000)
                raise FloodWaitError(request=None, capture=120)
            return

    entity = SimpleNamespace(id=777, title="Flood Test", forum=False, noforwards=False)
    donor = SimpleNamespace(id=99, title="Flood Test", channel_ref="floodtest", media_type_hint="auto")
    report = await collect_donor_2026_inventory(_FloodClient(), donor, entity=entity, db_index=[], pacing_sec=0.0)
    assert report["stats"]["flood_wait"] is True
    assert len(report["items"]) == 1
    assert "SafeHit" in report["items"][0]["title"]
