"""TDD tests for Slice 3: Safe savepoint enqueue, publish hook wiring, and worker flush."""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest

from app.infrastructure.db.models.channel_announcement import ChannelAnnouncementModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.smm import SmmSettingsModel


@pytest.mark.asyncio
async def test_maybe_enqueue_channel_announcement_respects_flag_and_savepoint(db_session, monkeypatch):
    from app.core.channel_announcer import maybe_enqueue_channel_announcement

    movie = MovieModel(
        id=951,
        title="Premiere Test Film",
        code="PRM951",
        short_code="7001",
        release_year=2026,
        publish_status="published",
    )
    db_session.add(movie)
    await db_session.commit()

    monkeypatch.setenv("CHANNEL_ANNOUNCE_ENABLED", "0")
    assert await maybe_enqueue_channel_announcement(db_session, media_type="movie", media_id=951) is None

    monkeypatch.setenv("CHANNEL_ANNOUNCE_ENABLED", "1")
    ann = await maybe_enqueue_channel_announcement(db_session, media_type="movie", media_id=951)
    assert ann is not None
    assert ann.media_id == 951


@pytest.mark.asyncio
async def test_smm_worker_tick_and_cycle_flush_due_channel_announcements(db_session, monkeypatch):
    from scraper.smm_worker import run_channel_announcer_cycle, run_smm_worker_tick

    cfg = await db_session.merge(
        SmmSettingsModel(
            id=1,
            mode="SEMI_AUTO",
            auto_pick_from_catalog=False,
            telegram_channel_id="@mediaplus_test_ch",
            bot_username="@MediaPlusOfficialBot",
        )
    )
    movie = MovieModel(
        id=952,
        title="Yangi Premyera 2026",
        code="PRM952",
        short_code="7002",
        release_year=2026,
        imdb_rating=8.1,
        genres="Jangari, Triller",
        publish_status="published",
        poster_url="https://image.tmdb.org/t/p/w500/p.jpg",
    )
    due = ChannelAnnouncementModel(
        media_type="movie",
        media_id=952,
        episode_numbers=[],
        status="pending",
        scheduled_at=datetime.now(timezone.utc) - timedelta(minutes=5),
    )
    db_session.add_all([movie, due])
    await db_session.commit()

    monkeypatch.setenv("POSTER_BACKFILL_ENABLED", "0")
    monkeypatch.setenv("CHANNEL_ANNOUNCE_ENABLED", "1")

    sent_calls: list[dict] = []

    async def fake_send(**kwargs):
        sent_calls.append(kwargs)
        return True, 777, None

    with patch("app.core.channel_announcer._send_telegram_announcement", side_effect=fake_send):
        res = await run_smm_worker_tick(db_session)
    await db_session.commit()

    assert res == {"generated": 0, "published": 0}
    assert len(sent_calls) == 1
    assert "Yangi Kino Premyerasi" in sent_calls[0]["caption"]
    assert sent_calls[0]["reply_markup"]["inline_keyboard"][0][0]["url"] == "https://t.me/MediaPlusOfficialBot?start=7002"

    # Also verify standalone run_channel_announcer_cycle flushes even when SMM_AUTOPILOT_ENABLED=0
    due2 = ChannelAnnouncementModel(
        media_type="movie",
        media_id=952,
        episode_numbers=[],
        status="pending",
        scheduled_at=datetime.now(timezone.utc) - timedelta(minutes=1),
    )
    db_session.add(due2)
    await db_session.commit()
    monkeypatch.setenv("SMM_AUTOPILOT_ENABLED", "0")

    class _Ctx:
        async def __aenter__(self):
            return db_session

        async def __aexit__(self, *args):
            return False

    with patch("app.core.channel_announcer._send_telegram_announcement", new=AsyncMock(return_value=(True, 778, None))):
        sent_count = await run_channel_announcer_cycle(session_factory=lambda: _Ctx())

    assert sent_count == 1
    assert cfg.id == 1
