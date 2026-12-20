"""RED/GREEN tests for Slice 3: service/API/pipeline metadata & digest enqueue wiring."""
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.application.movies.service import MovieService
from app.application.series.series_service import SeriesService
from app.domain.series.entities import EpisodeCreate, SeasonCreate, SeriesCreate
from app.infrastructure.db.repositories.movie_repo import MovieRepositoryImpl
from app.infrastructure.db.repositories.series_repository import SeriesRepository
from app.infrastructure.db.session import Base


@pytest.mark.asyncio
async def test_services_save_file_size_bytes_and_quality():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            m_svc = MovieService(MovieRepositoryImpl(session))
            m = await m_svc.create_movie(title="Dyuna", code="DN01", publish_status="published")
            linked_m = await m_svc.link_movie_video_from_message(
                movie_id=m.id,
                message_id=8001,
                language="O'zbekcha (720p)",
                telegram_file_id="fid_dn01",
                file_size_bytes=1_400_000_000,
                quality="720p",
            )
            assert linked_m is not None
            assert linked_m.translations[0].file_size_bytes == 1_400_000_000
            assert linked_m.translations[0].quality == "720p"

            s_svc = SeriesService(SeriesRepository(session))
            s = await s_svc.create_series(SeriesCreate(title="Test Serial", publish_status="published"))
            sn = await s_svc.create_season(SeasonCreate(series_id=s.id, season_number=1))
            ep = await s_svc.create_episode(EpisodeCreate(season_id=sn.id, episode_number=1, duration=48))
            ep_id = ep.id
            await s_svc.add_episode_translation(
                episode_id=ep_id,
                language="O'zbekcha (1080p)",
                file_id="fid_s_e1",
                message_id=8002,
                file_size_bytes=680_000_000,
                quality="1080p",
            )
            await session.commit()

        async with session_maker() as verify_sess:
            v_ep = await SeriesRepository(verify_sess).get_episode_by_id(ep_id)
            assert v_ep is not None
            assert v_ep.translations[0].file_size_bytes == 680_000_000
            assert v_ep.translations[0].quality == "1080p"
    finally:
        await engine.dispose()


def test_movies_series_and_pipeline_wire_channel_digest_enqueue():
    root = Path(__file__).resolve().parents[2]
    for rel in (
        "backend/app/api/v1/movies.py",
        "backend/app/api/v1/series.py",
        "scraper/telethon_moderator_pipeline.py",
    ):
        txt = (root / rel).read_text(encoding="utf-8")
        assert "maybe_enqueue_channel_digest" in txt, f"Missing maybe_enqueue_channel_digest in {rel}"
