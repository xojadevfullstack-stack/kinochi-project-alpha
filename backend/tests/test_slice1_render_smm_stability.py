from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import delete

from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.smm import SmmClipJobModel, SmmSettingsModel
from app.infrastructure.db.models.translation import MovieTranslationModel
from scraper.smm_publishers.base import PublishResult


@pytest.fixture(autouse=True)
async def _cleanup_shared_sqlite(db_session):
    yield
    await db_session.execute(delete(SmmClipJobModel))
    await db_session.execute(delete(MovieTranslationModel))
    await db_session.execute(delete(MovieModel))
    await db_session.execute(delete(SmmSettingsModel))
    await db_session.commit()


@pytest.mark.asyncio
async def test_crashed_generating_job_at_attempt_2_is_failed_and_scheduled_publishes(db_session, tmp_path):
    from scraper.smm_worker import run_smm_worker_tick

    await db_session.execute(delete(SmmClipJobModel))
    await db_session.merge(
        SmmSettingsModel(
            id=1,
            mode="FULL_AUTO",
            daily_limit=3,
            schedule_hours=["11:00", "16:00", "21:00"],
            auto_pick_from_catalog=False,
            enabled_platforms=["telegram"],
            telegram_channel_id="-100123",
        )
    )
    crashed_job = SmmClipJobModel(
        movie_code="HM9LVU",
        title="Mustafo xizmatkori",
        status="generating",
        progress_pct=45,
        progress_stage="[2/2] AI sahna va reklama tahlili...",
    )
    due_job = SmmClipJobModel(
        movie_code="1213",
        title="Mashaqqatlar sari S01E01",
        status="scheduled",
        scheduled_at=datetime.now(timezone.utc) - timedelta(minutes=5),
    )
    db_session.add_all([crashed_job, due_job])
    await db_session.commit()

    pub_ids = []

    async def _fake_pub(db, job, cfg, **kwargs):
        pub_ids.append(job.id)
        job.status = "completed"
        return job

    with (
        patch("scraper.smm_worker.create_smart_smm_clip", new=AsyncMock()) as mock_gen,
        patch("scraper.smm_worker.process_publish_job", side_effect=_fake_pub),
        patch("scraper.smm_worker.send_admin_alert", new=AsyncMock()),
    ):
        res = await run_smm_worker_tick(db_session, tg_client=MagicMock(), storage_chat_id=-100999)

    await db_session.refresh(crashed_job)
    assert crashed_job.status == "failed"
    assert "crash" in (crashed_job.progress_stage or "").lower()
    mock_gen.assert_not_awaited()
    assert pub_ids == [due_job.id]
    assert res["published"] == 1


@pytest.mark.asyncio
async def test_process_publish_job_honors_explicit_instagram_force_publish_without_duplicating_other_platforms(db_session, tmp_path):
    from scraper.smm_worker import process_publish_job

    await db_session.execute(delete(SmmClipJobModel))
    cfg = await db_session.merge(
        SmmSettingsModel(
            id=1,
            mode="FULL_AUTO",
            enabled_platforms=["telegram", "instagram", "tiktok"],
            telegram_channel_id="-1004330292996",
        )
    )
    clip = tmp_path / "clip_144.mp4"
    clip.write_bytes(b"mp4-audio-ok")
    job = SmmClipJobModel(
        movie_code="1022",
        title="Ob-havo farzandi",
        clip_mode="scene",
        clip_path=str(clip),
        status="completed",
        platforms_status={
            "telegram": {"enabled": True, "status": "published", "post_id": "61"},
            "tiktok": {"enabled": True, "status": "published", "post_id": "tt1"},
            "instagram": {"enabled": True, "status": "failed", "retries": 0, "force_publish": True},
        },
    )
    db_session.add(job)
    await db_session.commit()

    called_platforms = []

    async def _fake_ig_pub(video_path, caption, movie_code, **kwargs):
        called_platforms.append("instagram")
        return PublishResult("instagram", True, post_id="make_ig_ok")

    fake_disp = MagicMock()

    async def _publish_all(video_path, caption, movie_code, platforms=None, **kwargs):
        from scraper.smm_publishers.dispatcher import MultiPlatformDispatcher

        d = MultiPlatformDispatcher(
            publishers={
                "instagram": MagicMock(publish=_fake_ig_pub),
                "telegram": MagicMock(publish=AsyncMock()),
                "tiktok": MagicMock(publish=AsyncMock()),
            }
        )
        return await d.publish_all(video_path, caption, movie_code, platforms=platforms, **kwargs)

    fake_disp.publish_all = _publish_all
    updated = await process_publish_job(db_session, job, cfg, dispatcher=fake_disp, base_public_url="https://example.com")
    assert called_platforms == ["instagram"]
    assert updated.platforms_status["instagram"]["status"] == "published"
    assert updated.platforms_status["instagram"]["post_id"] == "make_ig_ok"
    assert updated.platforms_status["telegram"]["post_id"] == "61"



@pytest.mark.asyncio
async def test_process_generating_job_stamps_attempt_1_and_attempt_2(db_session, tmp_path):
    from scraper.smm_worker import process_generating_job

    await db_session.execute(delete(SmmClipJobModel))
    movie = MovieModel(title="Attempt Kino", code="ATM1", short_code="9801", imdb_rating=8.1, publish_status="published")
    db_session.add(movie)
    await db_session.flush()
    db_session.add(MovieTranslationModel(movie_id=movie.id, language="O'zbekcha", storage_channel_message_id=7001))
    cfg = await db_session.merge(SmmSettingsModel(id=1, mode="FULL_AUTO", enabled_platforms=["telegram"], telegram_channel_id="-1001"))

    job = SmmClipJobModel(
        movie_code="9801",
        title="Attempt Kino",
        media_id=movie.id,
        media_type="movie",
        status="generating",
        progress_stage="Navbatda (klipp kutilmoqda)",
    )
    db_session.add(job)
    await db_session.commit()

    observed_stages = []

    async def _fake_clip(**kwargs):
        await kwargs["progress_cb"](45, "AI sahna va reklama tahlili...")
        observed_stages.append(job.progress_stage)
        out = Path(kwargs["output_path"])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"mp4")
        return {"start_sec": 10.0, "duration_sec": 28.0}

    tg = AsyncMock()
    tg.get_messages = AsyncMock(return_value=MagicMock(id=7001))
    with (
        patch("scraper.smm_worker.create_smart_smm_clip", side_effect=_fake_clip),
        patch("scraper.smm_worker._resolve_media_poster_url", new=AsyncMock(return_value=None)),
        patch("scraper.smm_worker._post_telegram_video", new=AsyncMock(return_value=(True, "11", None))),
        patch("scraper.smm_worker.send_admin_smm_preview", new=AsyncMock(return_value=True)),
        patch("scraper.smm_worker.send_smm_topic_clip", new=AsyncMock(return_value=True)),
    ):
        await process_generating_job(db_session, job, cfg, tg, storage_chat_id=-1009, uploads_dir=str(tmp_path))
        assert observed_stages[0].startswith("[1/2] ")

        job.status = "generating"
        job.progress_stage = "[1/2] AI sahna va reklama tahlili..."
        await process_generating_job(db_session, job, cfg, tg, storage_chat_id=-1009, uploads_dir=str(tmp_path))
        assert observed_stages[1].startswith("[2/2] ")


def test_is_schedule_due_catches_up_missed_slot_same_day():
    from scraper.smm_worker import is_schedule_due

    tashkent = timezone(timedelta(hours=5))
    now_missed = datetime(2026, 12, 6, 13, 20, tzinfo=tashkent)
    # 11:00 slot was missed (e.g. Render crashed), daily_count=0 -> must catch up!
    assert is_schedule_due(["11:00", "16:00", "21:00"], now_missed, last_published_at=None, daily_count=0, daily_limit=3) is True
    # 11:00 already published (daily_count=1), 16:00 not due yet -> False
    earlier = datetime(2026, 12, 6, 11, 5, tzinfo=tashkent)
    assert is_schedule_due(["11:00", "16:00", "21:00"], now_missed, last_published_at=earlier, daily_count=1, daily_limit=3) is False


@pytest.mark.asyncio
async def test_daily_count_ignores_old_job_updated_today_by_stats_sync(db_session):
    from scraper.smm_worker import run_smm_worker_tick

    await db_session.execute(delete(SmmClipJobModel))
    await db_session.merge(
        SmmSettingsModel(
            id=1,
            mode="FULL_AUTO",
            daily_limit=1,
            schedule_hours=["11:00"],
            auto_pick_from_catalog=False,
            enabled_platforms=["telegram"],
            telegram_channel_id="-1001",
        )
    )
    two_days_ago = datetime.now(timezone.utc) - timedelta(days=2)
    old_job = SmmClipJobModel(
        movie_code="OLD1",
        title="Two Days Ago",
        status="completed",
        created_at=two_days_ago,
        updated_at=datetime.now(timezone.utc),  # bumped today by stats sync
        platforms_status={
            "telegram": {"enabled": True, "status": "published", "post_id": "10", "published_at": two_days_ago.isoformat()}
        },
    )
    today_sched = SmmClipJobModel(
        movie_code="NEW1",
        title="Ready Today",
        status="scheduled",
    )
    db_session.add_all([old_job, today_sched])
    await db_session.commit()

    tashkent = timezone(timedelta(hours=5))
    now_local = datetime.now(tashkent).replace(hour=11, minute=10)
    pub_ids = []

    async def _fake_pub(db, job, cfg, **kwargs):
        pub_ids.append(job.id)
        job.status = "completed"
        return job

    with patch("scraper.smm_worker.process_publish_job", side_effect=_fake_pub):
        res = await run_smm_worker_tick(db_session, tg_client=None, storage_chat_id=0, now_local=now_local)

    assert pub_ids == [today_sched.id]
    assert res["published"] == 1


@pytest.mark.asyncio
async def test_process_publish_job_restores_without_tg_client_and_retries_failed_platform(db_session, tmp_path):
    from scraper.smm_worker import process_publish_job, run_smm_worker_tick

    await db_session.execute(delete(SmmClipJobModel))
    cfg = await db_session.merge(
        SmmSettingsModel(
            id=1,
            mode="FULL_AUTO",
            daily_limit=3,
            schedule_hours=["11:00", "16:00", "21:00"],
            auto_pick_from_catalog=False,
            enabled_platforms=["telegram", "youtube"],
            telegram_channel_id="-1001",
        )
    )
    missing_file = str(tmp_path / "clip_missing.mp4")
    job = SmmClipJobModel(
        movie_code="RST1",
        title="Restore Test",
        clip_path=missing_file,
        clip_storage_message_id=5555,
        caption="Test",
        status="scheduled",
        scheduled_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        platforms_status={
            "telegram": {"enabled": True, "status": "published", "post_id": "12", "published_at": datetime.now(timezone.utc).isoformat()},
            "youtube": {"enabled": True, "status": "failed", "post_id": None, "error": "Video topilmadi"},
        },
    )
    db_session.add(job)
    await db_session.commit()

    async def _fake_restore(dest_path, msg_id):
        Path(dest_path).write_bytes(b"restored-bytes")
        return True

    with (
        patch("app.api.v1.smm._restore_clip_from_telegram", side_effect=_fake_restore) as mock_rest,
        patch("scraper.smm_worker.MultiPlatformDispatcher.publish_all", new=AsyncMock(return_value={"youtube": PublishResult("youtube", True, post_id="yt1")})),
    ):
        updated = await process_publish_job(db_session, job, cfg, tg_client=None, storage_chat_id=-1009)

    mock_rest.assert_awaited_once_with(missing_file, 5555)
    assert updated.platforms_status["youtube"]["status"] == "published"

    # Also test partial retry on an already-completed job when idle
    job2 = SmmClipJobModel(
        movie_code="RTY2",
        title="Partial Failed Retry",
        clip_path=missing_file,
        clip_storage_message_id=5556,
        caption="Test",
        status="completed",
        created_at=datetime.now(timezone.utc),
        platforms_status={
            "telegram": {"enabled": True, "status": "published", "post_id": "20", "published_at": datetime.now(timezone.utc).isoformat()},
            "youtube": {"enabled": True, "status": "failed", "post_id": None, "error": "HTTP 503"},
        },
    )
    db_session.add(job2)
    await db_session.commit()

    retried = []

    async def _fake_pub_retry(db, j, c, **kwargs):
        retried.append(j.id)
        return j

    with patch("scraper.smm_worker.process_publish_job", side_effect=_fake_pub_retry):
        await run_smm_worker_tick(db_session, tg_client=None, storage_chat_id=-1009)

    assert job2.id in retried


@pytest.mark.asyncio
async def test_poster_localization_task_uses_render_media_lock(monkeypatch):
    from app.api.v1 import posters
    from app.core import quota_budget

    entered = []

    class _FakeLock:
        async def __aenter__(self):
            entered.append("enter")
            return self

        async def __aexit__(self, *args):
            entered.append("exit")

    monkeypatch.setattr(quota_budget, "get_render_media_lock", lambda: _FakeLock())
    with patch("app.infrastructure.external.poster_localizer.localize_poster_and_upload", new=AsyncMock(return_value=None)):
        # Should acquire lock before calling DB/localizer; run with mocked session
        fake_session = AsyncMock()
        fake_res = MagicMock()
        fake_res.scalar_one_or_none.return_value = MagicMock(id=1, title="Test", tmdb_id=10, poster_url="https://x.jpg", code="1", source_chat_id=None, source_topic_id=None, original_title=None)
        fake_session.execute = AsyncMock(return_value=fake_res)

        class _FakeCtx:
            async def __aenter__(self):
                return fake_session

            async def __aexit__(self, *args):
                return False

        with patch("app.infrastructure.db.session.async_session_factory", return_value=_FakeCtx()):
            await posters.run_poster_localization_task("movie", 1, allow_in_testing=True)

    assert entered == ["enter", "exit"]
