"""RED/GREEN tests for Slice A: manual upload session isolation, duration checks, and link-video Telegram meta fetch."""
import asyncio
import io
import inspect
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.deps import get_admin_or_bot, get_current_admin, get_db_session
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import EpisodeModel, SeasonModel, SeriesModel
from app.infrastructure.db.session import Base
from app.main import app
import app.api.v1.movies as movies_mod
import app.api.v1.series as series_mod


@pytest.mark.asyncio
async def test_manual_upload_endpoints_do_not_reuse_request_service_and_invalidate_pages():
    m_src = inspect.getsource(movies_mod.upload_movie_video)
    s_src = inspect.getsource(series_mod.upload_episode_video)
    assert "service.add_movie_translation" not in m_src
    assert "service.add_episode_translation" not in s_src
    assert "cache:pages:*" in m_src
    assert "cache:pages:*" in s_src


@pytest.mark.asyncio
async def test_upload_video_fails_job_when_duration_missing_and_publishes_when_valid():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with sf() as s:
        m = MovieModel(title="Upload Movie", code="UPL01", short_code="8001", release_year=2024, runtime=100, tmdb_id=501, publish_status="pending")
        sr = SeriesModel(title="Upload Series", release_year=2024, publish_status="pending")
        s.add_all([m, sr])
        await s.flush()
        sn = SeasonModel(series_id=sr.id, season_number=2, title="2-mavsum")
        s.add(sn)
        await s.flush()
        ep = EpisodeModel(season_id=sn.id, episode_number=3, title="3-qism", code="s_upl_e3", display_code="S2-CH3", short_code="8002")
        s.add(ep)
        await s.commit()
        movie_id, series_id, episode_id = m.id, sr.id, ep.id

    async def override_db():
        async with sf() as sess:
            try:
                yield sess
                await sess.commit()
            except Exception:
                await sess.rollback()
                raise

    async def override_admin():
        return {"id": 1, "role": "admin"}

    jobs = {}

    class FakeJM:
        async def create_job(self, meta=None):
            jid = f"j-{len(jobs)+1}"
            jobs[jid] = {"status": "pending", "progress": 0, "error": None, "result": None}
            return jid

        async def set_processing(self, jid, progress=5):
            jobs[jid]["status"] = "processing"
            jobs[jid]["progress"] = progress

        async def set_progress(self, jid, pct):
            jobs[jid]["progress"] = pct

        async def set_done(self, jid, result=None):
            jobs[jid]["status"] = "done"
            jobs[jid]["result"] = result

        async def set_failed(self, jid, err):
            jobs[jid]["status"] = "failed"
            jobs[jid]["error"] = err

        async def cleanup_old_jobs(self):
            pass

    app.dependency_overrides[get_db_session] = override_db
    app.dependency_overrides[get_current_admin] = override_admin
    app.dependency_overrides[get_admin_or_bot] = override_admin
    fake_jm = FakeJM()

    async def wait_job(jid: str) -> dict:
        for _ in range(50):
            st = jobs[jid]["status"]
            if st in ("done", "failed"):
                return jobs[jid]
            await asyncio.sleep(0.05)
        return jobs[jid]

    transport = ASGITransport(app=app)
    try:
        with patch.object(movies_mod, "async_session_factory", sf), \
             patch.object(series_mod, "async_session_factory", sf), \
             patch.object(movies_mod, "job_manager", fake_jm), \
             patch.object(series_mod, "job_manager", fake_jm), \
             patch.object(movies_mod, "delete_cache_pattern", new=AsyncMock()), \
             patch.object(series_mod, "delete_cache_pattern", new=AsyncMock()), \
             patch.object(movies_mod.telegram_client, "send_video_to_storage", new=AsyncMock(side_effect=[("FID_M_BAD", 101), ("FID_M_OK", 102), ("FID_E_OK", 103)])), \
             patch.object(movies_mod.telegram_client, "get_video_meta_from_message", new=AsyncMock(return_value={"file_id": "FID_LINK_1", "duration": 6000, "file_size": 1000}), create=True):
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                # 1. Missing duration -> job MUST fail, movie MUST remain pending
                with patch("app.utils.video_upload.probe_video_duration_sec", return_value=None, create=True), \
                     patch.object(movies_mod.telegram_client, "get_video_meta_from_message", new=AsyncMock(return_value={"file_id": "FID_M_BAD", "duration": None}), create=True):
                    r_bad = await client.post(
                        f"/api/v1/movies/{movie_id}/upload-video",
                        files={"file": ("m.mp4", io.BytesIO(b"vid"), "video/mp4")},
                        data={"language": "O'zbekcha"},
                    )
                    j_bad = await wait_job(r_bad.json()["job_id"])
                    assert j_bad["status"] == "failed"
                    assert "duration_missing" in (j_bad["error"] or "")

                # 2. Valid movie upload (duration=6000s == 100m) -> done + published
                with patch("app.utils.video_upload.probe_video_duration_sec", return_value=6000, create=True):
                    r_ok = await client.post(
                        f"/api/v1/movies/{movie_id}/upload-video",
                        files={"file": ("m.mp4", io.BytesIO(b"vid"), "video/mp4")},
                        data={"language": "O'zbekcha"},
                    )
                    j_ok = await wait_job(r_ok.json()["job_id"])
                    assert j_ok["status"] == "done", j_ok

                # 3. Valid episode upload (duration=2700s == 45m) -> done + parent series published
                with patch("app.utils.video_upload.probe_video_duration_sec", return_value=2700, create=True):
                    r_ep = await client.post(
                        f"/api/v1/series/episodes/{episode_id}/upload-video",
                        files={"file": ("e3.mp4", io.BytesIO(b"vid"), "video/mp4")},
                        data={"language": "O'zbekcha"},
                    )
                    j_ep = await wait_job(r_ep.json()["job_id"])
                    assert j_ep["status"] == "done", j_ep

                # 4. Admin VideoUploadModal link-video WITHOUT file_id/duration fetches meta from Telegram!
                r_link = await client.post(
                    f"/api/v1/movies/{movie_id}/link-video",
                    json={"message_id": 777, "language": "Ruscha", "source_url": "https://t.me/c/123/777"},
                )
                assert r_link.status_code == 200, r_link.text

        async with sf() as s:
            m_db = await s.get(MovieModel, movie_id)
            sr_db = await s.get(SeriesModel, series_id)
            assert m_db.publish_status == "published"
            assert sr_db.publish_status == "published"
            assert len(m_db.translations) == 2
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()
