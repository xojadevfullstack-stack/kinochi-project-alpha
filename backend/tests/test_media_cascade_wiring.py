"""TDD tests for wiring media_cascade.decide_translation_action into donor channel parser."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import EpisodeModel, SeasonModel, SeriesModel
from app.infrastructure.db.models.translation import EpisodeTranslationModel, MovieTranslationModel
from app.infrastructure.db.session import Base


def test_unlabeled_legacy_quality_only_upgrades_with_720p_or_higher():
    from scraper.media_cascade import decide_translation_action

    legacy_unknown = [{"language": "O'zbekcha", "quality": None, "file_size_bytes": None}]
    assert decide_translation_action(legacy_unknown, "O'zbekcha", "1080p", 400_000_000) == "upgrade_quality"
    assert decide_translation_action(legacy_unknown, "O'zbekcha", "720p", 250_000_000) == "upgrade_quality"
    assert decide_translation_action(legacy_unknown, "O'zbekcha", "480p", 150_000_000) == "skip_lower_quality"
    assert decide_translation_action(legacy_unknown, "O'zbekcha", "360p", 100_000_000) == "skip_lower_quality"
    assert decide_translation_action(legacy_unknown, "O'zbekcha", None, 200_000_000) == "skip_duplicate"


@pytest.mark.asyncio
async def test_series_episode_upgrades_legacy_none_to_1080p_and_deletes_old_storage(monkeypatch):
    from scraper import telegram_channel_parser as parser

    monkeypatch.setenv("STORAGE_CHANNEL_ID", "-100999")
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sm = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with sm() as db:
            ser = SeriesModel(title="Po'lat alximik: Birodarlik", tmdb_id=31911, release_year=2009, publish_status="published")
            db.add(ser)
            await db.flush()
            sea = SeasonModel(series_id=ser.id, season_number=1, title="1-mavsum")
            db.add(sea)
            await db.flush()
            ep = EpisodeModel(season_id=sea.id, episode_number=1, title="1-qism", code="EP101", display_code="EP101")
            db.add(ep)
            await db.flush()
            tr = EpisodeTranslationModel(
                episode_id=ep.id,
                language="O'zbekcha",
                telegram_file_id="old_fid",
                storage_channel_message_id=101,
                quality=None,
                file_size_bytes=None,
            )
            db.add(tr)
            await db.commit()
            ser_id, ep_id = ser.id, ep.id

        fake_sent = SimpleNamespace(id=999, media=object())
        fake_client = AsyncMock()
        fake_client.get_input_entity = AsyncMock(return_value="peer")
        fake_client.send_file = AsyncMock(return_value=fake_sent)
        fake_msg = SimpleNamespace(id=5001, media=object())
        deleted: list[tuple[int, int]] = []

        async def _fake_del(_c, chat_id, msg_id):
            deleted.append((chat_id, msg_id))

        with patch("app.infrastructure.db.session.async_session_factory", sm), \
             patch("telethon.utils.pack_bot_file_id", return_value="new_fid_1080"), \
             patch.object(parser, "_extract_video_duration_sec", new=AsyncMock(return_value=1440)), \
             patch.object(parser, "_run_post_upload_gates", new=AsyncMock()), \
             patch.object(parser, "_verify_vision_match", new=AsyncMock()), \
             patch.object(parser, "_safe_delete_storage", new=AsyncMock(side_effect=_fake_del)), \
             patch.object(parser, "_send_topic_indexed_via_bot", new=AsyncMock()), \
             patch("app.core.cache.invalidate_media_cache", new=AsyncMock()), \
             patch.object(parser, "_notify_backend_cache_invalidate", new=AsyncMock()):
            out_sid, created = await parser._publish_forwarded_series_episode(
                fake_client,
                fake_msg,
                {
                    "title": "Po'lat alximik: Birodarlik",
                    "season_number": 1,
                    "episode_number": 1,
                    "language": "O'zbekcha",
                    "quality": "1080p",
                    "file_size_bytes": 390_000_000,
                },
                {"title": "Po'lat alximik: Birodarlik", "tmdb_id": 31911, "release_year": 2009},
                "tg:test",
            )

        assert out_sid == ser_id
        assert created is True
        async with sm() as db:
            trs = (await db.execute(select(EpisodeTranslationModel).where(EpisodeTranslationModel.episode_id == ep_id))).scalars().all()
            assert len(trs) == 1
            assert trs[0].telegram_file_id == "new_fid_1080"
            assert trs[0].storage_channel_message_id == 999
            assert trs[0].quality == "1080p"
            assert trs[0].file_size_bytes == 390_000_000
        assert deleted == [(-100999, 101)]
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_series_episode_upgrade_failure_keeps_old_translation_and_deletes_new(monkeypatch):
    from scraper import telegram_channel_parser as parser

    monkeypatch.setenv("STORAGE_CHANNEL_ID", "-100999")
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sm = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with sm() as db:
            ser = SeriesModel(title="Jahannam jannati", tmdb_id=117465, release_year=2023, publish_status="published")
            db.add(ser)
            await db.flush()
            sea = SeasonModel(series_id=ser.id, season_number=1, title="1-mavsum")
            db.add(sea)
            await db.flush()
            ep = EpisodeModel(season_id=sea.id, episode_number=1, title="1-qism", code="EP201", display_code="EP201")
            db.add(ep)
            await db.flush()
            db.add(
                EpisodeTranslationModel(
                    episode_id=ep.id,
                    language="O'zbekcha",
                    telegram_file_id="old_fid_safe",
                    storage_channel_message_id=202,
                    quality=None,
                    file_size_bytes=None,
                )
            )
            await db.commit()
            ep_id = ep.id

        fake_client = AsyncMock()
        fake_client.get_input_entity = AsyncMock(return_value="peer")
        fake_client.send_file = AsyncMock(return_value=SimpleNamespace(id=888, media=object()))
        deleted: list[tuple[int, int]] = []

        async def _fake_del(_c, chat_id, msg_id):
            deleted.append((chat_id, msg_id))

        with patch("app.infrastructure.db.session.async_session_factory", sm), \
             patch("telethon.utils.pack_bot_file_id", return_value="bad_new_fid"), \
             patch.object(parser, "_extract_video_duration_sec", new=AsyncMock(return_value=1440)), \
             patch.object(parser, "_run_post_upload_gates", new=AsyncMock()), \
             patch.object(parser, "_verify_vision_match", new=AsyncMock(side_effect=ValueError("vision_mismatch"))), \
             patch.object(parser, "_safe_delete_storage", new=AsyncMock(side_effect=_fake_del)):
            with pytest.raises(ValueError, match="vision_mismatch"):
                await parser._publish_forwarded_series_episode(
                    fake_client,
                    SimpleNamespace(id=5002, media=object()),
                    {
                        "title": "Jahannam jannati",
                        "season_number": 1,
                        "episode_number": 1,
                        "language": "O'zbekcha",
                        "quality": "1080p",
                        "file_size_bytes": 400_000_000,
                    },
                    {"title": "Jahannam jannati", "tmdb_id": 117465, "release_year": 2023},
                    "tg:test",
                )

        assert deleted == [(-100999, 888)]
        async with sm() as db:
            tr = (await db.execute(select(EpisodeTranslationModel).where(EpisodeTranslationModel.episode_id == ep_id))).scalar_one()
            assert tr.telegram_file_id == "old_fid_safe"
            assert tr.storage_channel_message_id == 202
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_series_episode_skips_lower_quality_without_uploading(monkeypatch):
    from scraper import telegram_channel_parser as parser

    monkeypatch.setenv("STORAGE_CHANNEL_ID", "-100999")
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sm = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with sm() as db:
            ser = SeriesModel(title="Po'lat alximik: Birodarlik", tmdb_id=31911, release_year=2009, publish_status="published")
            db.add(ser)
            await db.flush()
            sea = SeasonModel(series_id=ser.id, season_number=1, title="1-mavsum")
            db.add(sea)
            await db.flush()
            ep = EpisodeModel(season_id=sea.id, episode_number=7, title="7-qism", code="EP307", display_code="EP307")
            db.add(ep)
            await db.flush()
            db.add(
                EpisodeTranslationModel(
                    episode_id=ep.id,
                    language="O'zbekcha",
                    telegram_file_id="fid_1080",
                    storage_channel_message_id=307,
                    quality="1080p",
                    file_size_bytes=390_000_000,
                )
            )
            await db.commit()
            ser_id = ser.id

        fake_client = AsyncMock()
        fake_client.send_file = AsyncMock()
        with patch("app.infrastructure.db.session.async_session_factory", sm):
            out_sid, created = await parser._publish_forwarded_series_episode(
                fake_client,
                SimpleNamespace(id=5003, media=object()),
                {
                    "title": "Po'lat alximik: Birodarlik",
                    "season_number": 1,
                    "episode_number": 7,
                    "language": "O'zbekcha",
                    "quality": "720p",
                    "file_size_bytes": 220_000_000,
                },
                {"title": "Po'lat alximik: Birodarlik", "tmdb_id": 31911, "release_year": 2009},
                "tg:test",
            )
        assert out_sid == ser_id
        assert created is False
        fake_client.send_file.assert_not_called()
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_movie_upgrades_existing_translation_in_place(monkeypatch):
    from scraper import telegram_channel_parser as parser

    monkeypatch.setenv("STORAGE_CHANNEL_ID", "-100999")
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sm = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with sm() as db:
            mov = MovieModel(title="Test Film", code="TF1", short_code="9101", tmdb_id=777001, release_year=2025, publish_status="published")
            db.add(mov)
            await db.flush()
            db.add(
                MovieTranslationModel(
                    movie_id=mov.id,
                    language="O'zbekcha",
                    telegram_file_id="old_mov_fid",
                    storage_channel_message_id=404,
                    quality="720p",
                    file_size_bytes=800_000_000,
                )
            )
            await db.commit()
            mov_id = mov.id

        fake_client = AsyncMock()
        fake_client.get_input_entity = AsyncMock(return_value="peer")
        fake_client.send_file = AsyncMock(return_value=SimpleNamespace(id=777, media=object()))
        deleted: list[tuple[int, int]] = []

        async def _fake_del(_c, chat_id, msg_id):
            deleted.append((chat_id, msg_id))

        with patch("app.infrastructure.db.session.async_session_factory", sm), \
             patch("telethon.utils.pack_bot_file_id", return_value="new_mov_1080"), \
             patch.object(parser, "_extract_video_duration_sec", new=AsyncMock(return_value=6000)), \
             patch.object(parser, "_run_post_upload_gates", new=AsyncMock()), \
             patch.object(parser, "_verify_vision_match", new=AsyncMock()), \
             patch.object(parser, "_safe_delete_storage", new=AsyncMock(side_effect=_fake_del)), \
             patch("app.core.cache.invalidate_media_cache", new=AsyncMock()), \
             patch.object(parser, "_notify_backend_cache_invalidate", new=AsyncMock()):
            out_id = await parser._publish_forwarded_movie(
                fake_client,
                SimpleNamespace(id=6001, media=object()),
                {
                    "title": "Test Film",
                    "language": "O'zbekcha",
                    "quality": "1080p",
                    "file_size_bytes": 1_500_000_000,
                    "duration_minutes": 100,
                    "duration_seconds": 6000,
                },
                {
                    "title": "Test Film",
                    "tmdb_id": 777001,
                    "release_year": 2025,
                    "runtime": 100,
                    "existing_movie_id": mov_id,
                    "cascade_action": "upgrade_quality",
                },
                "tg:test",
            )
        assert out_id == mov_id
        async with sm() as db:
            trs = (await db.execute(select(MovieTranslationModel).where(MovieTranslationModel.movie_id == mov_id))).scalars().all()
            assert len(trs) == 1
            assert trs[0].telegram_file_id == "new_mov_1080"
            assert trs[0].storage_channel_message_id == 777
            assert trs[0].quality == "1080p"
            assert len((await db.execute(select(MovieModel))).scalars().all()) == 1
        assert deleted == [(-100999, 404)]
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_autonomous_scan_upgrades_episode_skips_lower_upgrades_movie_and_adds_language_in_same_batch(monkeypatch):
    from scraper import telegram_channel_parser as parser

    monkeypatch.setenv("STORAGE_CHANNEL_ID", "-100999")
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sm = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with sm() as db:
            ser = SeriesModel(title="Po'lat alximik: Birodarlik", tmdb_id=31911, release_year=2009, publish_status="published")
            db.add(ser)
            await db.flush()
            sea = SeasonModel(series_id=ser.id, season_number=1, title="1-mavsum")
            db.add(sea)
            await db.flush()
            ep1 = EpisodeModel(season_id=sea.id, episode_number=1, title="1-qism", code="FMA1", display_code="FMA1")
            ep7 = EpisodeModel(season_id=sea.id, episode_number=7, title="7-qism", code="FMA7", display_code="FMA7")
            db.add_all([ep1, ep7])
            await db.flush()
            db.add(EpisodeTranslationModel(episode_id=ep1.id, language="O'zbekcha", telegram_file_id="old_ep1", storage_channel_message_id=101, quality=None, file_size_bytes=None))
            db.add(EpisodeTranslationModel(episode_id=ep7.id, language="O'zbekcha", telegram_file_id="ep7_1080", storage_channel_message_id=107, quality="1080p", file_size_bytes=390_000_000))

            mov = MovieModel(title="Test Film", code="TF1", short_code="9101", tmdb_id=777001, release_year=2025, runtime=100, publish_status="published")
            db.add(mov)
            await db.flush()
            db.add(MovieTranslationModel(movie_id=mov.id, language="O'zbekcha", telegram_file_id="old_mov_720", storage_channel_message_id=201, quality="720p", file_size_bytes=800_000_000))
            await db.commit()
            ep1_id, ep7_id, mov_id = ep1.id, ep7.id, mov.id

        def _vid(mid, text, fname, dur, size):
            return SimpleNamespace(
                id=mid, text=text, message=text, video=object(), media=SimpleNamespace(document=object()),
                file=SimpleNamespace(name=fname, mime_type="video/mp4", duration=dur, size=size),
                peer_id=None, reply_to=None,
            )

        msgs = [
            _vid(10, "Po'lat alximik: Birodarlik 1-qism 1080p (2009) O'zbekcha", "fma_s1e1_1080p.mp4", 1440, 390_000_000),
            _vid(11, "Po'lat alximik: Birodarlik 7-qism 720p (2009) O'zbekcha", "fma_s1e7_720p.mp4", 1440, 220_000_000),
            _vid(12, "Test Film (2025) 1080p O'zbekcha", "test_film_2025_1080p_uz.mp4", 6000, 1_500_000_000),
            _vid(13, "Test Film (2025) 1080p Ruscha", "test_film_2025_1080p_ru.mp4", 6000, 1_650_000_000),
        ]
        seq_id = [900]
        deleted: list[tuple[int, int]] = []

        async def _send(_peer, **_kw):
            seq_id[0] += 1
            return SimpleNamespace(id=seq_id[0], media=object())

        async def _iter(_entity, **kw):
            if kw.get("max_id") is not None:
                return
            for m in msgs:
                yield m

        class _Dup:
            async def refresh_cache(self): pass
            async def check(self, title="", year=None, original_title=None, media_type="movie", tmdb_id=None, **_kw):
                if tmdb_id == 777001:
                    return SimpleNamespace(is_duplicate=True, match_type="exact", matched_id=mov_id)
                if tmdb_id == 31911:
                    return SimpleNamespace(is_duplicate=True, match_type="exact", matched_id=1)
                return SimpleNamespace(is_duplicate=False, match_type=None, matched_id=None)

        async def _enrich(raw_title, year=None, **_kw):
            if "alximik" in (raw_title or "").lower():
                return {"title": "Po'lat alximik: Birodarlik", "tmdb_id": 31911, "tmdb_content_type": "tv", "release_year": 2009, "season_counts": {1: 64}}
            return {"title": "Test Film", "tmdb_id": 777001, "tmdb_content_type": "movie", "release_year": 2025, "runtime": 100}

        fake_client = AsyncMock()
        fake_client.get_me = AsyncMock(return_value=SimpleNamespace(premium=False))
        fake_client.get_input_entity = AsyncMock(return_value="peer")
        fake_client.send_file = AsyncMock(side_effect=_send)
        fake_client.iter_messages = _iter

        donor = SimpleNamespace(
            id=99, title="Test Donor", channel_ref="test_donor", telegram_chat_id=-1001,
            media_type_hint="auto", min_year=None, forwards_allowed=True,
            newest_message_id=0, oldest_message_id=0, total_forwarded=0,
            last_status="ready", last_error=None, last_scanned_at=None,
        )

        # Real final_check, real check_file_belongs_to_multiple_titles, real cascade decisions.
        with patch("app.infrastructure.db.session.async_session_factory", sm), \
             patch.object(parser, "_resolve_telethon_entity", new=AsyncMock(return_value=SimpleNamespace(id=-1001, title="Test Donor", noforwards=False, forum=False))), \
             patch.object(parser, "enrich_movie_smart", new=AsyncMock(side_effect=_enrich)), \
             patch.object(parser, "report_donor_live_activity", new=AsyncMock()), \
             patch("app.infrastructure.external.tmdb_client.tmdb_client.get_details", new=AsyncMock(return_value=None)), \
             patch("telethon.utils.pack_bot_file_id", side_effect=lambda _m: f"new_fid_{seq_id[0]}"), \
             patch.object(parser, "_verify_vision_match", new=AsyncMock()), \
             patch.object(parser, "_safe_delete_storage", new=AsyncMock(side_effect=lambda _c, cid, mid: deleted.append((cid, mid)))), \
             patch.object(parser, "_send_topic_indexed_via_bot", new=AsyncMock()), \
             patch("app.core.cache.invalidate_media_cache", new=AsyncMock()), \
             patch.object(parser, "_notify_backend_cache_invalidate", new=AsyncMock()), \
             patch("app.core.channel_digest.maybe_enqueue_channel_digest", new=AsyncMock()):
            async with sm() as db:
                res = await parser.scan_donor_channel_with_client(
                    fake_client, donor, db=db, dup_checker=_Dup(), limit=10, dry_run=False
                )

        assert res["errors"] == 0
        assert res["forwarded"] == 3
        assert res["skipped"] == 1
        assert deleted == [(-100999, 101), (-100999, 201)]
        async with sm() as db:
            ep1_tr = (await db.execute(select(EpisodeTranslationModel).where(EpisodeTranslationModel.episode_id == ep1_id))).scalar_one()
            assert (ep1_tr.quality, ep1_tr.storage_channel_message_id) == ("1080p", 901)
            ep7_tr = (await db.execute(select(EpisodeTranslationModel).where(EpisodeTranslationModel.episode_id == ep7_id))).scalar_one()
            assert (ep7_tr.quality, ep7_tr.storage_channel_message_id) == ("1080p", 107)
            mov_trs = (await db.execute(select(MovieTranslationModel).where(MovieTranslationModel.movie_id == mov_id))).scalars().all()
            assert {(t.language, t.quality) for t in mov_trs} == {("O'zbekcha", "1080p"), ("Ruscha", "1080p")}
            assert len((await db.execute(select(MovieModel))).scalars().all()) == 1
    finally:
        await engine.dispose()
