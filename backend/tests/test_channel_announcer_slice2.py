"""TDD tests for Slice 2: Premiere/Ongoing filter, type badges, episode batching & channel send."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from app.infrastructure.db.models.category import CategoryModel
from app.infrastructure.db.models.channel_announcement import ChannelAnnouncementModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.page import PageModel
from app.infrastructure.db.models.series import EpisodeModel, SeasonModel, SeriesModel
from app.infrastructure.db.models.smm import SmmSettingsModel


def test_premiere_and_ongoing_gate_rules():
    from app.core.channel_announcer import is_premiere_or_ongoing

    now = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)

    # Recent movies pass; old movies rejected
    assert is_premiere_or_ongoing(2026, now_utc=now)[0] is True
    assert is_premiere_or_ongoing(2025, now_utc=now)[0] is True
    assert is_premiere_or_ongoing(2019, now_utc=now)[0] is False
    assert is_premiere_or_ongoing(2026, is_18_plus=True, now_utc=now)[0] is False
    assert is_premiere_or_ongoing(2026, publish_status="pending", now_utc=now)[0] is False

    # Series: 2019 series that ended in 2023 is rejected even if DB status says ongoing
    assert is_premiere_or_ongoing(
        2019,
        is_series=True,
        series_status="ongoing",
        tmdb_status="Ended",
        in_production=False,
        last_air_date="2023-11-05",
        now_utc=now,
    )[0] is False

    # Series: 2019 series still airing in 2026 passes!
    assert is_premiere_or_ongoing(
        2019,
        is_series=True,
        series_status="ongoing",
        tmdb_status="Returning Series",
        in_production=True,
        last_air_date="2026-10-15",
        now_utc=now,
    )[0] is True


def test_detect_content_kind_and_format_episode_ranges():
    from app.core.channel_announcer import detect_content_kind, format_episode_ranges

    assert detect_content_kind(page_ids=[1], category_ids=[], is_series=True) == "anime"
    assert detect_content_kind(page_ids=[5], category_ids=[], is_series=True) == "dorama"
    assert detect_content_kind(page_ids=[8], category_ids=[], is_series=False) == "cartoon"
    assert detect_content_kind(page_ids=[], category_ids=[2], is_series=False) == "anime"
    assert detect_content_kind(page_ids=[], category_ids=[40], is_series=True) == "dorama"
    assert detect_content_kind(page_ids=[], category_ids=[22], is_series=False) == "cartoon"
    assert detect_content_kind(page_ids=[], category_ids=[], is_series=True) == "series"
    assert detect_content_kind(page_ids=[], category_ids=[], is_series=False) == "movie"

    assert format_episode_ranges([8]) == "8-qism"
    assert format_episode_ranges([1, 2, 3, 4]) == "1–4-qismlar"
    assert format_episode_ranges([1, 2, 5, 7, 8]) == "1–2, 5, 7–8-qismlar"


@pytest.mark.asyncio
async def test_enqueue_batches_episodes_skips_gap_fill_and_flushes_with_inline_btn(db_session):
    from app.core.channel_announcer import (
        enqueue_channel_announcement,
        flush_due_channel_announcements,
    )

    now = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
    cfg = SmmSettingsModel(
        id=1,
        telegram_channel_id="@mediaplus_test_ch",
        bot_username="@MediaPlusOfficialBot",
    )
    anime_page = PageModel(id=1, title="Anime", slug="anime")
    cat_action = CategoryModel(id=10, name="Jangari", slug="jangari")
    series = SeriesModel(
        id=701,
        title="Solo Leveling",
        release_year=2026,
        imdb_rating=8.6,
        status="ongoing",
        publish_status="published",
        poster_url="https://image.tmdb.org/t/p/w500/solo.jpg",
    )
    series.pages = [anime_page]
    series.categories = [cat_action]
    season = SeasonModel(id=801, series_id=701, season_number=2, title="2-fasl")
    ep1 = EpisodeModel(id=901, season_id=801, episode_number=1, code="EP901", short_code="5001", display_code="S2-CH1")
    ep2 = EpisodeModel(id=902, season_id=801, episode_number=2, code="EP902", short_code="5002", display_code="S2-CH2")
    ep3 = EpisodeModel(id=903, season_id=801, episode_number=3, code="EP903", short_code="5003", display_code="S2-CH3")
    old_movie = MovieModel(
        id=601,
        title="Old Classic",
        code="OLD601",
        short_code="4001",
        release_year=2014,
        publish_status="published",
    )
    db_session.add_all([cfg, anime_page, cat_action, series, season, ep1, ep2, ep3, old_movie])
    await db_session.commit()

    # Old movie is skipped
    assert await enqueue_channel_announcement(db_session, media_type="movie", media_id=601, now_utc=now) is None

    # Gap-fill episode (episode 2 when max_existing_episode is 5) is skipped
    assert (
        await enqueue_channel_announcement(
            db_session,
            media_type="series",
            media_id=701,
            season_number=2,
            episode_number=2,
            episode_code="5002",
            max_existing_episode=5,
            now_utc=now,
        )
        is None
    )

    # Burst of episodes 1, 2, 3 batches into ONE pending announcement
    a1 = await enqueue_channel_announcement(
        db_session, media_type="series", media_id=701, season_number=2, episode_number=1, episode_code="5001", now_utc=now
    )
    a2 = await enqueue_channel_announcement(
        db_session,
        media_type="series",
        media_id=701,
        season_number=2,
        episode_number=2,
        episode_code="5002",
        now_utc=now + timedelta(minutes=2),
    )
    a3 = await enqueue_channel_announcement(
        db_session,
        media_type="series",
        media_id=701,
        season_number=2,
        episode_number=3,
        episode_code="5003",
        now_utc=now + timedelta(minutes=4),
    )
    await db_session.commit()

    assert a1 is not None and a2 is not None and a3 is not None
    assert a1.id == a2.id == a3.id
    assert a3.episode_numbers == [1, 2, 3]

    # Not due yet at +5 min
    early = await flush_due_channel_announcements(db_session, bot_token="tok", now_utc=now + timedelta(minutes=5))
    assert early == 0

    # Due after batching window (+20 min) -> sends 1 message with inline URL button
    captured: list[dict] = []

    async def fake_send(**kwargs):
        captured.append(kwargs)
        return True, 888, None

    with patch("app.core.channel_announcer._send_telegram_announcement", side_effect=fake_send):
        sent = await flush_due_channel_announcements(db_session, bot_token="tok", now_utc=now + timedelta(minutes=25))
    await db_session.commit()

    assert sent == 1
    assert len(captured) == 1
    post = captured[0]
    assert post["chat_id"] == "@mediaplus_test_ch"
    assert "Anime" in post["caption"]
    assert "Solo Leveling" in post["caption"]
    assert "1–3-qismlar" in post["caption"]
    btn = post["reply_markup"]["inline_keyboard"][0][0]
    assert btn["text"] == "▶️ Tomosha qilish"
    assert btn["url"] == "https://t.me/MediaPlusOfficialBot?start=s_701"

    refreshed = await db_session.get(ChannelAnnouncementModel, a1.id)
    assert refreshed.status == "sent"
    assert refreshed.telegram_message_id == 888


def test_build_post_includes_description_runtime_and_series_counts():
    from app.core.channel_announcer import build_channel_announcement_post

    cap_m, _ = build_channel_announcement_post(
        kind="movie",
        title="Chayon",
        release_year=2026,
        rating=6.0,
        genres="Triller",
        runtime=90,
        description="O'smir qizning xatosi otasining sirini fosh qiladi va xavfli voqealar boshlanadi.",
        code="4317",
        bot_username="MediaPlusOfficialBot",
        start_payload="4317",
    )
    assert "⏱ Davomiyligi: 90 daqiqa" in cap_m
    assert "📝 <i>" in cap_m
    assert "Chayon" in cap_m
    assert len(cap_m) <= 1024

    cap_s, _ = build_channel_announcement_post(
        kind="anime",
        title="Witch Watch",
        release_year=2025,
        rating=7.8,
        genres="Anime, Komediya",
        total_seasons=1,
        total_episodes=12,
        description="Yosh sehrgar qiz Niko va uning do'sti Morixoning sarguzashtlari.",
        code="s_1096",
        bot_username="MediaPlusOfficialBot",
        start_payload="s_1096",
    )
    assert "📺 Mavjud: 1-mavsum • 12 ta qism" in cap_s
    assert "📝 <i>" in cap_s
    assert len(cap_s) <= 1024


@pytest.mark.asyncio
async def test_send_telegram_announcement_retries_multipart_when_file_id_returns_400():
    from app.core.channel_announcer import _send_telegram_announcement

    calls: list[tuple[str, dict]] = []

    class _Resp:
        def __init__(self, status_code: int, payload: dict | None = None, content: bytes = b"", ctype: str = "application/json"):
            self.status_code = status_code
            self._payload = payload or {}
            self.content = content
            self.headers = {"content-type": ctype}
            self.text = str(self._payload)

        def json(self):
            return self._payload

    class _FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, **kwargs):
            calls.append(("POST:" + url.rsplit("/", 1)[-1], kwargs))
            if "json" in kwargs and url.endswith("/sendPhoto"):
                return _Resp(400, {"ok": False, "description": "wrong file identifier"})
            if "files" in kwargs and url.endswith("/sendPhoto"):
                return _Resp(200, {"ok": True, "result": {"message_id": 991}})
            return _Resp(500, {})

        async def get(self, url, **kwargs):
            calls.append(("GET", {"url": url}))
            return _Resp(200, content=b"\xff\xd8\xff\xe0jpeg", ctype="image/jpeg")

    with patch("app.core.channel_announcer.httpx.AsyncClient", return_value=_FakeClient()):
        ok, msg_id, err = await _send_telegram_announcement(
            bot_token="tok",
            chat_id="123",
            caption="<b>Test</b>",
            reply_markup={"inline_keyboard": []},
            poster_url="https://kinochi-project-alpha-9g6j.onrender.com/api/v1/posters/tg/BAD_FILE_ID",
        )

    assert ok is True
    assert msg_id == 991
    assert err is None
    assert [c[0] for c in calls] == ["POST:sendPhoto", "GET", "POST:sendPhoto"]
