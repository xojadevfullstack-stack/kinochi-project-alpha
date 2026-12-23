"""RED/GREEN tests for batched Telegram channel digest posts (Variant B)."""
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.infrastructure.db.models.category import CategoryModel
from app.infrastructure.db.models.channel_digest import ChannelDigestEntryModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.page import PageModel
from app.infrastructure.db.models.series import EpisodeModel, SeasonModel, SeriesModel
from app.infrastructure.db.models.smm import SmmSettingsModel
from app.infrastructure.db.models.translation import EpisodeTranslationModel, MovieTranslationModel
from app.infrastructure.db.session import Base


@pytest.mark.asyncio
async def test_enqueue_deduplicates_movies_and_merges_series_episodes():
    from app.core.channel_digest import enqueue_channel_digest

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as db:
            m = MovieModel(
                title="Bleyd",
                code="BLD98",
                short_code="5072",
                release_year=1998,
                runtime=120,
                source_type="uzmovi",
                publish_status="published",
            )
            db.add(m)
            s = SeriesModel(title="Solo Leveling", release_year=2025, source_type="anitoob", publish_status="published")
            p_anime = PageModel(id=1, title="Anime", slug="anime")
            s.pages.append(p_anime)
            db.add(s)
            await db.flush()

            now = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)
            e1 = await enqueue_channel_digest(db, media_type="movie", media_id=m.id, now_utc=now)
            e2 = await enqueue_channel_digest(db, media_type="movie", media_id=m.id, now_utc=now + timedelta(minutes=10))
            assert e1 is not None and e2 is not None
            assert e1.id == e2.id

            se1 = await enqueue_channel_digest(db, media_type="series", media_id=s.id, season_number=1, episode_number=1, now_utc=now)
            se2 = await enqueue_channel_digest(db, media_type="series", media_id=s.id, season_number=1, episode_number=3, now_utc=now + timedelta(minutes=5))
            se3 = await enqueue_channel_digest(db, media_type="series", media_id=s.id, season_number=1, episode_number=2, now_utc=now + timedelta(minutes=6))
            assert se1 is not None and se1.id == se2.id == se3.id
            assert se3.episode_numbers == [1, 2, 3]
            assert se3.content_kind == "anime"
    finally:
        await engine.dispose()


def test_should_flush_digest_batch_rules():
    from app.core.channel_digest import should_flush_digest

    base = datetime(2026, 12, 20, 7, 0, tzinfo=timezone.utc)  # 12:00 Tashkent
    assert should_flush_digest(pending_count=0, oldest_created_at=base, now_utc=base) is False
    assert should_flush_digest(pending_count=5, oldest_created_at=base, now_utc=base + timedelta(hours=2)) is False
    # Strict batch mode (default): < 6 items never flushes on 4h or 22:00 timers
    assert should_flush_digest(pending_count=3, oldest_created_at=base, now_utc=base + timedelta(hours=4)) is False
    evening_utc = datetime(2026, 12, 20, 17, 5, tzinfo=timezone.utc)
    assert should_flush_digest(pending_count=2, oldest_created_at=evening_utc - timedelta(minutes=20), now_utc=evening_utc) is False
    # Trigger 1: >= 6 items (exact 1 studio batch)
    assert should_flush_digest(pending_count=6, oldest_created_at=base, now_utc=base + timedelta(minutes=30)) is True
    # Trigger 2: force=True
    assert should_flush_digest(pending_count=1, oldest_created_at=base, now_utc=base, force=True) is True
    # Legacy timer triggers still work when strict_batch=False
    assert should_flush_digest(pending_count=3, oldest_created_at=base, now_utc=base + timedelta(hours=4), strict_batch=False) is True


def test_build_digest_messages_adaptive_columns_and_chunking():
    from app.core.channel_digest import DigestItemView, build_digest_messages, resolve_digest_button_columns

    assert resolve_digest_button_columns(1) == 1
    assert resolve_digest_button_columns(4) == 2
    assert resolve_digest_button_columns(9) == 2
    assert resolve_digest_button_columns(15) == 2

    items = [
        DigestItemView(
            media_type="movie" if i % 4 else "series",
            media_id=i + 1,
            title=f"Test Film {i + 1}",
            release_year=2020 + (i % 6),
            code=f"s_{i + 1}" if i % 4 == 0 else str(5000 + i),
            start_payload=f"s_{i + 1}" if i % 4 == 0 else f"m_{5000 + i}",
            content_kind=["series", "movie", "anime", "cartoon", "dorama"][i % 5],
            source_type=["uzmovi", "asilmedia", "anitoob"][i % 3],
            quality="720p" if i % 2 == 0 else None,
            duration_min=115 if i % 4 else 42,
            file_size_bytes=1_500_000_000 if i % 3 else None,
            season_number=1 if i % 4 == 0 else None,
            episode_numbers=[1, 2, 3] if i % 4 == 0 else [],
        )
        for i in range(28)
    ]

    messages = build_digest_messages(items, bot_username="@MediaPlusOfficialBot")
    assert len(messages) >= 5
    all_buttons = []
    for text, markup in messages:
        assert len(text) <= 1024
        rows = markup["inline_keyboard"]
        flat = [btn for row in rows for btn in row]
        assert len(flat) <= 6
        assert all(1 <= len(row) <= 2 for row in rows)
        all_buttons.extend(flat)

    assert len(all_buttons) == 28
    assert "manbadan" not in messages[0][0]
    assert "28 ta" in messages[0][0]
    assert "720p" in messages[0][0]
    assert "1.40 GB" in messages[0][0]
    assert all_buttons[0]["url"] == "https://t.me/MediaPlusOfficialBot?start=s_1"
    assert all_buttons[1]["url"] == "https://t.me/MediaPlusOfficialBot?start=m_5001"
    assert all_buttons[1]["text"] == "🎬 2. Test Film 2"
    assert "5001" not in all_buttons[1]["text"]


@pytest.mark.asyncio
async def test_flush_due_channel_digest_sends_and_marks_entries_sent():
    from app.core.channel_digest import enqueue_channel_digest, flush_due_channel_digest

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as db:
            db.add(SmmSettingsModel(id=1, bot_username="@MediaPlusOfficialBot", telegram_channel_id="-100999888"))
            cat = CategoryModel(id=22, name="Multfilm", slug="multfilm")
            db.add(cat)
            m = MovieModel(
                title="Uyda yolg'iz",
                code="HY1990",
                short_code="5080",
                release_year=1990,
                runtime=103,
                source_type="asilmedia",
                publish_status="published",
            )
            m.translations.append(
                MovieTranslationModel(
                    language="O'zbekcha (720p)",
                    telegram_file_id="fid_hy",
                    storage_channel_message_id=701,
                    file_size_bytes=1_288_490_188,
                    quality="720p",
                )
            )
            s = SeriesModel(title="Qishki Dorama", release_year=2025, source_type="uzmovi", publish_status="published")
            db.add_all([m, s])
            await db.flush()
            sn = SeasonModel(series_id=s.id, season_number=1)
            db.add(sn)
            await db.flush()
            ep = EpisodeModel(season_id=sn.id, episode_number=1, code="QD1E1", display_code="S1-CH1", duration=55)
            ep.translations.append(
                EpisodeTranslationModel(
                    language="O'zbekcha (1080p)",
                    telegram_file_id="fid_qd1",
                    storage_channel_message_id=702,
                    file_size_bytes=734_003_200,
                    quality="1080p",
                )
            )
            db.add(ep)
            await db.flush()

            t0 = datetime(2026, 12, 20, 6, 0, tzinfo=timezone.utc)
            await enqueue_channel_digest(db, media_type="movie", media_id=m.id, now_utc=t0)
            await enqueue_channel_digest(db, media_type="series", media_id=s.id, season_number=1, episode_number=1, now_utc=t0)
            await db.commit()

            with patch("app.core.channel_digest._send_digest_telegram_message", new=AsyncMock(return_value=(True, 4242, None))) as mock_send:
                sent_batches = await flush_due_channel_digest(
                    db,
                    bot_token="123:test",
                    force=True,
                    now_utc=t0 + timedelta(hours=4, minutes=5),
                )
                await db.commit()

            assert sent_batches == 1
            assert mock_send.await_count == 1
            kwargs = mock_send.await_args.kwargs
            assert kwargs["chat_id"] == "-100999888"
            assert "Uyda yolg&#x27;iz" in kwargs["text"]
            assert "5080" in kwargs["text"]
            assert "1.20 GB" in kwargs["text"]
            assert "103 daq" in kwargs["text"]

            rows = (await db.execute(select(ChannelDigestEntryModel))).scalars().all()
            assert len(rows) == 2
            assert all(r.status == "sent" and r.telegram_message_ids == [4242] for r in rows)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_backfill_translation_media_meta_populates_missing_size_and_quality():
    from app.core.channel_digest import backfill_translation_media_meta, height_to_quality

    assert height_to_quality(1080) == "1080p"
    assert height_to_quality(720) == "720p"
    assert height_to_quality(480) == "480p"
    assert height_to_quality(None) is None

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as db:
            m = MovieModel(title="Bleyd", code="BLD1", short_code="5072", release_year=1998, publish_status="published")
            m.translations.append(MovieTranslationModel(language="O'zbek (720p)", telegram_file_id="f1", storage_channel_message_id=7995))
            s = SeriesModel(title="Serial", release_year=2025, publish_status="published")
            db.add_all([m, s])
            await db.flush()
            sn = SeasonModel(series_id=s.id, season_number=1)
            db.add(sn)
            await db.flush()
            ep = EpisodeModel(season_id=sn.id, episode_number=1, code="SE1", display_code="S1-CH1")
            ep.translations.append(EpisodeTranslationModel(language="O'zbek", telegram_file_id="f2", storage_channel_message_id=7996))
            db.add(ep)
            await db.commit()

            inspect_mock = AsyncMock(side_effect=[(1_450_000_000, "720p"), (650_000_000, "1080p")])
            with patch("app.core.channel_digest._inspect_storage_video_meta", new=inspect_mock):
                stats = await backfill_translation_media_meta(
                    db,
                    bot_token="123:test",
                    storage_chat_id="-1003762157591",
                    limit=10,
                )
                await db.commit()

            assert stats["movies_updated"] == 1
            assert stats["episodes_updated"] == 1
            await db.refresh(m.translations[0])
            await db.refresh(ep.translations[0])
            assert m.translations[0].file_size_bytes == 1_450_000_000
            assert m.translations[0].quality == "720p"
            assert ep.translations[0].file_size_bytes == 650_000_000
            assert ep.translations[0].quality == "1080p"
    finally:
        await engine.dispose()


def test_build_digest_banner_bytes_renders_6_card_3x2_studio_grid():
    import io
    from PIL import Image
    from app.core.channel_digest_visuals import build_digest_banner_bytes

    sample_posters: list[bytes] = []
    for i in range(6):
        img = Image.new("RGB", (300, 450), (30 + i * 25, 40 + i * 15, 80 + i * 12))
        buf = io.BytesIO()
        img.save(buf, format="JPEG")
        sample_posters.append(buf.getvalue())

    out = build_digest_banner_bytes(
        poster_bytes_list=sample_posters,
        titles=[f"Kino {i + 1}" for i in range(6)],
        total_count=6,
        headline="Bugungi yangi premyeralar",
        subtitle="MediaPlusOfficialBot",
    )
    assert out is not None
    rendered = Image.open(io.BytesIO(out))
    assert rendered.size == (1080, 950)
    assert rendered.format == "JPEG"


@pytest.mark.asyncio
async def test_sync_today_published_for_digest_uses_naive_utc_for_movie_and_series_updated_at():
    from app.core.channel_digest import _sync_today_published_for_digest

    captured_params: list[tuple[str, list[datetime]]] = []

    class _FakeResult:
        def scalars(self):
            return self

        def all(self):
            return []

        def scalar_one_or_none(self):
            return None

    class _FakeSession:
        async def execute(self, stmt):
            sql = str(stmt)
            dt_vals = [v for v in stmt.compile().params.values() if isinstance(v, datetime)]
            captured_params.append((sql, dt_vals))
            return _FakeResult()

    now = datetime(2026, 12, 22, 19, 10, tzinfo=timezone.utc)
    await _sync_today_published_for_digest(_FakeSession(), now)

    created_at_queries = [vals for sql, vals in captured_params if "created_at" in sql]
    assert len(created_at_queries) == 2
    for vals in created_at_queries:
        assert vals and all(dt.tzinfo is None for dt in vals)


@pytest.mark.asyncio
async def test_flush_due_channel_digest_caps_storage_hydration_calls(monkeypatch):
    from app.core.channel_digest import enqueue_channel_digest, flush_due_channel_digest

    monkeypatch.setenv("CHANNEL_DIGEST_HYDRATE_LIMIT", "3")
    monkeypatch.setenv("STORAGE_CHANNEL_ID", "-1003762157591")

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as db:
            db.add(SmmSettingsModel(id=1, bot_username="@MediaPlusOfficialBot", telegram_channel_id="-100999888"))
            s = SeriesModel(title="Ko'p qismli serial", release_year=2025, source_type="anitoob", publish_status="published")
            db.add(s)
            await db.flush()
            sn = SeasonModel(series_id=s.id, season_number=1)
            db.add(sn)
            await db.flush()
            for ep_num in range(1, 13):
                ep = EpisodeModel(season_id=sn.id, episode_number=ep_num, code=f"KP{ep_num}", display_code=f"S1-CH{ep_num}")
                ep.translations.append(
                    EpisodeTranslationModel(
                        language="O'zbekcha",
                        telegram_file_id=f"fid_{ep_num}",
                        storage_channel_message_id=9000 + ep_num,
                    )
                )
                db.add(ep)
            await db.flush()
            for ep_num in range(1, 13):
                await enqueue_channel_digest(
                    db,
                    media_type="series",
                    media_id=s.id,
                    season_number=1,
                    episode_number=ep_num,
                    now_utc=datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc),
                )
            await db.commit()

            inspect_mock = AsyncMock(return_value=(500_000_000, "720p"))
            with (
                patch("app.core.channel_digest._inspect_storage_video_meta", new=inspect_mock),
                patch("app.core.channel_digest._send_digest_telegram_message", new=AsyncMock(return_value=(True, 5151, None))),
            ):
                sent_batches = await flush_due_channel_digest(
                    db,
                    bot_token="123:test",
                    force=True,
                    now_utc=datetime(2026, 12, 22, 18, 30, tzinfo=timezone.utc),
                )
                await db.commit()

            assert sent_batches == 1
            assert inspect_mock.await_count <= 3
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_flush_due_channel_digest_sends_exact_6_batch_and_keeps_7th_pending(monkeypatch):
    from app.core.channel_digest import ChannelDigestEntryModel, enqueue_channel_digest, flush_due_channel_digest

    monkeypatch.setenv("CHANNEL_DIGEST_BATCH_SIZE", "6")
    monkeypatch.setenv("CHANNEL_DIGEST_HYDRATE_LIMIT", "0")
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        t_enqueue = datetime(2026, 12, 22, 20, 45, tzinfo=timezone.utc)  # 01:45 Tashkent
        t_flush = datetime(2026, 12, 22, 20, 59, tzinfo=timezone.utc)    # 01:59 Tashkent
        async with session_maker() as db:
            db.add(SmmSettingsModel(id=1, bot_username="@MediaPlusOfficialBot", telegram_channel_id="-100999888"))
            movies = []
            for i in range(1, 8):
                m = MovieModel(title=f"Kino {i}", code=f"K{i:03d}", release_year=2026, publish_status="published")
                m.translations.append(MovieTranslationModel(language="O'zbekcha", telegram_file_id=f"f{i}", storage_channel_message_id=100 + i, file_size_bytes=900_000_000, quality="720p"))
                db.add(m)
                movies.append(m)
            await db.flush()
            for m in movies:
                await enqueue_channel_digest(db, media_type="movie", media_id=m.id, now_utc=t_enqueue)
            await db.commit()

            send_mock = AsyncMock(return_value=(True, 8001, None))
            with patch("app.core.channel_digest._send_digest_telegram_message", new=send_mock):
                res = await flush_due_channel_digest(db, bot_token="123:test", force=False, now_utc=t_flush)
                await db.commit()

            assert res == 1
            assert send_mock.await_count == 1
            rows = (await db.execute(select(ChannelDigestEntryModel).order_by(ChannelDigestEntryModel.id.asc()))).scalars().all()
            assert [r.status for r in rows] == ["sent"] * 6 + ["pending"]
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_enqueue_does_not_requeue_movie_sent_today_even_if_created_yesterday():
    from app.core.channel_digest import ChannelDigestEntryModel, enqueue_channel_digest

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as db:
            m = MovieModel(title="Duna 2", code="DUN2", release_year=2026, publish_status="published")
            db.add(m)
            await db.flush()
            # Created 23:00 Tashkent (18:00Z), flushed/sent at 00:59 Tashkent (19:59Z)
            db.add(ChannelDigestEntryModel(
                media_type="movie", media_id=m.id, episode_numbers=[], content_kind="movie",
                status="sent",
                created_at=datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc),
                sent_at=datetime(2026, 12, 22, 19, 59, tzinfo=timezone.utc),
            ))
            await db.commit()

            # Re-sync at 01:59 Tashkent (20:59Z) must NOT duplicate it!
            await enqueue_channel_digest(db, media_type="movie", media_id=m.id, now_utc=datetime(2026, 12, 22, 20, 59, tzinfo=timezone.utc))
            rows = (await db.execute(select(ChannelDigestEntryModel).where(ChannelDigestEntryModel.media_id == m.id))).scalars().all()
            assert len(rows) == 1
            assert rows[0].status == "sent"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_flush_due_channel_digest_skips_when_advisory_lock_busy():
    from app.core.channel_digest import flush_due_channel_digest

    with patch("app.core.channel_digest._acquire_digest_advisory_lock", new=AsyncMock(return_value=False)):
        fake_db = AsyncMock()
        res = await flush_due_channel_digest(fake_db, bot_token="123:test", channel_id="-100999", force=True)
        assert res == 0
        fake_db.execute.assert_not_called()


@pytest.mark.asyncio
async def test_sync_today_published_for_digest_handles_series_with_sent_and_pending_rows():
    from app.core.channel_digest import ChannelDigestEntryModel, _sync_today_published_for_digest

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        now = datetime(2026, 12, 23, 4, 2, tzinfo=timezone.utc)
        async with session_maker() as db:
            s = SeriesModel(
                title="Ko'rkam yigitlar",
                release_year=2016,
                publish_status="published",
                updated_at=datetime(2026, 12, 22, 22, 49, 31),
            )
            db.add(s)
            await db.flush()
            db.add(
                ChannelDigestEntryModel(
                    media_type="series",
                    media_id=s.id,
                    season_number=1,
                    episode_numbers=[1, 2],
                    content_kind="series",
                    status="sent",
                    created_at=datetime(2026, 12, 22, 20, 42, tzinfo=timezone.utc),
                    sent_at=datetime(2026, 12, 22, 20, 58, tzinfo=timezone.utc),
                )
            )
            db.add(
                ChannelDigestEntryModel(
                    media_type="series",
                    media_id=s.id,
                    season_number=1,
                    episode_numbers=[3, 4, 5],
                    content_kind="series",
                    status="pending",
                    created_at=datetime(2026, 12, 22, 21, 55, tzinfo=timezone.utc),
                )
            )
            await db.commit()

            await _sync_today_published_for_digest(db, now)
            rows = (await db.execute(select(ChannelDigestEntryModel).where(ChannelDigestEntryModel.media_id == s.id))).scalars().all()
            assert len(rows) == 2
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_flush_due_channel_digest_sends_max_one_6_item_batch_and_ignores_old_backfilled_movies(monkeypatch):
    from app.core.channel_digest import ChannelDigestEntryModel, enqueue_channel_digest, flush_due_channel_digest

    monkeypatch.setenv("CHANNEL_DIGEST_BATCH_SIZE", "6")
    monkeypatch.setenv("CHANNEL_DIGEST_HYDRATE_LIMIT", "0")
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        t_old = datetime(2026, 11, 17, 18, 0)
        t_today = datetime(2026, 12, 23, 5, 0, tzinfo=timezone.utc)
        async with session_maker() as db:
            db.add(SmmSettingsModel(id=1, bot_username="@MediaPlusOfficialBot", telegram_channel_id="-100999888"))
            old_m = MovieModel(
                title="Eski Kino", code="OLD1", release_year=2020, publish_status="published",
                created_at=t_old, updated_at=datetime(2026, 12, 23, 6, 0),
            )
            old_m.translations.append(MovieTranslationModel(language="O'zbekcha", telegram_file_id="oldf", storage_channel_message_id=99))
            db.add(old_m)

            new_movies = []
            for i in range(1, 13):
                m = MovieModel(title=f"Yangi {i}", code=f"YM{i}", release_year=2026, publish_status="published", created_at=datetime(2026, 12, 23, 4, i))
                m.translations.append(MovieTranslationModel(language="O'zbekcha", telegram_file_id=f"nf{i}", storage_channel_message_id=200 + i, file_size_bytes=900_000_000, quality="720p"))
                db.add(m)
                new_movies.append(m)
            await db.flush()
            for m in new_movies[:7]:
                await enqueue_channel_digest(db, media_type="movie", media_id=m.id, now_utc=t_today)
            await db.commit()

            send_mock = AsyncMock(return_value=(True, 9001, None))
            with patch("app.core.channel_digest._send_digest_telegram_message", new=send_mock):
                # Even with 12 new movies created today synced (12 pending total), auto-flush sends ONLY ONE 6-item post per tick
                res = await flush_due_channel_digest(db, bot_token="123:test", force=False, now_utc=t_today + timedelta(hours=5))
                await db.commit()

            assert res == 1
            assert send_mock.await_count == 1
            rows = (await db.execute(select(ChannelDigestEntryModel))).scalars().all()
            assert all(r.media_id != old_m.id for r in rows)
            assert sum(1 for r in rows if r.status == "sent") == 6
            assert sum(1 for r in rows if r.status == "pending") == 6
    finally:
        await engine.dispose()



