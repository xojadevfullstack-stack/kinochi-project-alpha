"""TDD tests for Slice 2: Bulk enqueue of all unposted catalog movies & series into SMM queue."""

from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import EpisodeModel, SeasonModel, SeriesModel
from app.infrastructure.db.models.smm import SmmClipJobModel, SmmSettingsModel
from app.infrastructure.db.models.translation import EpisodeTranslationModel, MovieTranslationModel


@pytest.mark.asyncio
async def test_enqueue_unposted_catalog_jobs_queues_movies_series_and_resumes_paused(db_session):
    from sqlalchemy import delete
    from scraper.smm_worker import enqueue_unposted_catalog_jobs

    await db_session.execute(delete(SmmClipJobModel))
    await db_session.execute(delete(EpisodeTranslationModel))
    await db_session.execute(delete(EpisodeModel))
    await db_session.execute(delete(SeasonModel))
    await db_session.execute(delete(SeriesModel))
    await db_session.execute(delete(MovieTranslationModel))
    await db_session.execute(delete(MovieModel))
    await db_session.execute(delete(SmmSettingsModel))

    await db_session.merge(
        SmmSettingsModel(
            id=1,
            mode="FULL_AUTO",
            clip_duration_sec=28,
            daily_limit=3,
            enabled_platforms=["telegram", "instagram", "facebook", "youtube", "tiktok"],
        )
    )

    m_unposted = MovieModel(
        title="Unposted Action", code="UA01", short_code="5001", release_year=2025,
        imdb_rating=7.8, genres="Jangari", publish_status="published",
    )
    m_already = MovieModel(
        title="Already Posted", code="AP01", short_code="5002", release_year=2025,
        imdb_rating=8.0, genres="Drama", publish_status="published",
    )
    m_adult = MovieModel(
        title="Adult Film", code="AD01", short_code="5003", release_year=2025,
        imdb_rating=7.0, is_18_plus=True, publish_status="published",
    )
    m_nostorage = MovieModel(
        title="No Storage Film", code="NS01", short_code="5004", release_year=2025,
        imdb_rating=7.0, publish_status="published",
    )
    db_session.add_all([m_unposted, m_already, m_adult, m_nostorage])
    await db_session.flush()

    db_session.add_all([
        MovieTranslationModel(movie_id=m_unposted.id, language="O'zbekcha", storage_channel_message_id=1001),
        MovieTranslationModel(movie_id=m_already.id, language="O'zbekcha", storage_channel_message_id=1002),
        MovieTranslationModel(movie_id=m_adult.id, language="O'zbekcha", storage_channel_message_id=1003),
    ])

    ser = SeriesModel(title="Unposted Series", release_year=2025, imdb_rating=8.2, publish_status="published")
    db_session.add(ser)
    await db_session.flush()
    sn = SeasonModel(series_id=ser.id, season_number=1, title="1-Mavsum")
    db_session.add(sn)
    await db_session.flush()
    ep1 = EpisodeModel(season_id=sn.id, episode_number=1, code="EP5005", short_code="5005", display_code="5005", title="1-qism")
    db_session.add(ep1)
    await db_session.flush()
    db_session.add(EpisodeTranslationModel(episode_id=ep1.id, language="O'zbekcha", storage_channel_message_id=2001))

    existing_done = SmmClipJobModel(
        media_type="movie", media_id=m_already.id, movie_code="5002", title="Already Posted", status="completed"
    )
    paused_old = SmmClipJobModel(
        media_type="movie", media_id=99999, movie_code="5099", title="Paused Film",
        status="paused", progress_stage="Vaqtincha toxtatilgan",
    )
    db_session.add_all([existing_done, paused_old])
    await db_session.commit()

    res = await enqueue_unposted_catalog_jobs(db_session, limit=50, include_series=True, resume_paused=True)
    await db_session.commit()

    assert res["movies_queued"] == 1
    assert res["series_queued"] == 1
    assert res["resumed_paused"] == 1
    assert res["total_queued"] == 3

    jobs = (await db_session.execute(select(SmmClipJobModel).order_by(SmmClipJobModel.id.asc()))).scalars().all()
    codes = {j.movie_code: j for j in jobs}
    assert codes["5001"].status == "generating"
    assert codes["5005"].status == "generating"
    assert codes["5005"].media_type == "episode"
    assert codes["5099"].status == "generating"
    assert "5003" not in codes
    assert "5004" not in codes

    await db_session.execute(delete(SmmClipJobModel))
    await db_session.execute(delete(EpisodeTranslationModel))
    await db_session.execute(delete(EpisodeModel))
    await db_session.execute(delete(SeasonModel))
    await db_session.execute(delete(SeriesModel))
    await db_session.execute(delete(MovieTranslationModel))
    await db_session.execute(delete(MovieModel))
    await db_session.execute(delete(SmmSettingsModel))
    await db_session.commit()


@pytest.mark.asyncio
async def test_smm_enqueue_unposted_endpoint_requires_admin_and_returns_counts(db_session):
    from app.api.deps import get_current_admin, get_db_session
    from app.main import app

    async def _override_db():
        yield db_session

    app.dependency_overrides[get_db_session] = _override_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            unauth = await client.post("/api/v1/smm/enqueue-unposted")
            assert unauth.status_code in (401, 403)

            app.dependency_overrides[get_current_admin] = lambda: {"id": 1, "role": "admin"}
            with patch(
                "scraper.smm_worker.enqueue_unposted_catalog_jobs",
                return_value={"movies_queued": 43, "series_queued": 121, "resumed_paused": 16, "total_queued": 180},
            ):
                ok = await client.post("/api/v1/smm/enqueue-unposted")
            assert ok.status_code == 200
            assert ok.json()["total_queued"] == 180
    finally:
        app.dependency_overrides.clear()
