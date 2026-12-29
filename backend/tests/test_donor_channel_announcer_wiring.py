"""TDD tests: donor channel parser enqueues premiere announcements and /health exposes flags."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.infrastructure.db.models.channel_announcement import ChannelAnnouncementModel
from app.infrastructure.db.models.channel_digest import ChannelDigestEntryModel
from app.infrastructure.db.models.series import SeriesModel
from app.infrastructure.db.session import Base


@pytest.mark.asyncio
async def test_donor_publish_movie_enqueues_both_announcement_and_digest(monkeypatch):
    from scraper import telegram_channel_parser as parser

    monkeypatch.setenv("STORAGE_CHANNEL_ID", "-100999")
    monkeypatch.setenv("CHANNEL_ANNOUNCE_ENABLED", "1")
    monkeypatch.setenv("CHANNEL_DIGEST_ENABLED", "1")

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sm = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        fake_sent = SimpleNamespace(id=501, media=object())
        fake_client = AsyncMock()
        fake_client.get_input_entity = AsyncMock(return_value="peer")
        fake_client.send_file = AsyncMock(return_value=fake_sent)
        fake_msg = SimpleNamespace(id=9001, media=object())

        with patch("app.infrastructure.db.session.async_session_factory", sm), \
             patch("telethon.utils.pack_bot_file_id", return_value="fid_501"), \
             patch.object(parser, "_extract_video_duration_sec", new=AsyncMock(return_value=6600)), \
             patch.object(parser, "_run_post_upload_gates", new=AsyncMock()), \
             patch.object(parser, "_verify_vision_match", new=AsyncMock()), \
             patch.object(parser, "_send_topic_indexed_via_bot", new=AsyncMock()), \
             patch("app.core.cache.invalidate_media_cache", new=AsyncMock()), \
             patch.object(parser, "_notify_backend_cache_invalidate", new=AsyncMock()):
            movie_id = await parser._publish_forwarded_movie(
                fake_client,
                fake_msg,
                {
                    "title": "Yangi Premyera Kino",
                    "year": 2026,
                    "language": "O'zbekcha",
                    "quality": "1080p",
                    "file_size_bytes": 1_200_000_000,
                },
                {"title": "Yangi Premyera Kino", "release_year": 2026, "runtime": 110},
                "tg:test_donor",
            )

        async with sm() as db:
            anns = (
                await db.execute(
                    select(ChannelAnnouncementModel).where(
                        ChannelAnnouncementModel.media_type == "movie",
                        ChannelAnnouncementModel.media_id == movie_id,
                    )
                )
            ).scalars().all()
            digs = (
                await db.execute(
                    select(ChannelDigestEntryModel).where(
                        ChannelDigestEntryModel.media_type == "movie",
                        ChannelDigestEntryModel.media_id == movie_id,
                    )
                )
            ).scalars().all()

        assert len(anns) == 1
        assert anns[0].status == "pending"
        assert len(digs) == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_donor_publish_series_episode_enqueues_both_announcement_and_digest(monkeypatch):
    from scraper import telegram_channel_parser as parser

    monkeypatch.setenv("STORAGE_CHANNEL_ID", "-100999")
    monkeypatch.setenv("CHANNEL_ANNOUNCE_ENABLED", "1")
    monkeypatch.setenv("CHANNEL_DIGEST_ENABLED", "1")

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sm = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with sm() as db:
            ser = SeriesModel(title="Yangi Serial 2026", tmdb_id=998877, release_year=2026, publish_status="published")
            db.add(ser)
            await db.commit()
            ser_id = ser.id

        fake_sent = SimpleNamespace(id=601, media=object())
        fake_client = AsyncMock()
        fake_client.get_input_entity = AsyncMock(return_value="peer")
        fake_client.send_file = AsyncMock(return_value=fake_sent)
        fake_msg = SimpleNamespace(id=9002, media=object())

        with patch("app.infrastructure.db.session.async_session_factory", sm), \
             patch("telethon.utils.pack_bot_file_id", return_value="fid_601"), \
             patch.object(parser, "_extract_video_duration_sec", new=AsyncMock(return_value=2700)), \
             patch.object(parser, "_run_post_upload_gates", new=AsyncMock()), \
             patch.object(parser, "_verify_vision_match", new=AsyncMock()), \
             patch.object(parser, "_send_topic_indexed_via_bot", new=AsyncMock()), \
             patch("app.core.cache.invalidate_media_cache", new=AsyncMock()), \
             patch.object(parser, "_notify_backend_cache_invalidate", new=AsyncMock()):
            out_sid, created = await parser._publish_forwarded_series_episode(
                fake_client,
                fake_msg,
                {
                    "title": "Yangi Serial 2026",
                    "season_number": 1,
                    "episode_number": 1,
                    "language": "O'zbekcha",
                    "quality": "1080p",
                    "file_size_bytes": 550_000_000,
                },
                {
                    "title": "Yangi Serial 2026",
                    "tmdb_id": 998877,
                    "release_year": 2026,
                    "tmdb_status": "Returning Series",
                    "in_production": True,
                },
                "tg:test_donor",
            )

        assert out_sid == ser_id
        assert created is True
        async with sm() as db:
            anns = (
                await db.execute(
                    select(ChannelAnnouncementModel).where(
                        ChannelAnnouncementModel.media_type == "series",
                        ChannelAnnouncementModel.media_id == ser_id,
                    )
                )
            ).scalars().all()
            digs = (
                await db.execute(
                    select(ChannelDigestEntryModel).where(
                        ChannelDigestEntryModel.media_type == "series",
                        ChannelDigestEntryModel.media_id == ser_id,
                    )
                )
            ).scalars().all()

        assert len(anns) == 1
        assert anns[0].season_number == 1
        assert anns[0].episode_numbers == [1]
        assert anns[0].last_episode_code is not None
        assert len(digs) == 1
    finally:
        await engine.dispose()
