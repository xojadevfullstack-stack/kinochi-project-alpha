"""RED/GREEN tests for batch creating season episodes without duplicates."""
import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.series import BatchEpisodeCreateRequest, batch_create_episodes
from app.application.series.series_service import SeriesService
from app.domain.series.entities import EpisodeCreate
from app.infrastructure.db.models.series import SeasonModel, SeriesModel
from app.infrastructure.db.repositories.series_repository import SeriesRepository
from app.infrastructure.db.session import Base


@pytest.mark.asyncio
async def test_batch_create_episodes_creates_missing_range_and_skips_existing():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            series = SeriesModel(title="Test Serial", publish_status="pending")
            session.add(series)
            await session.flush()

            season = SeasonModel(series_id=series.id, season_number=1, status="ongoing")
            session.add(season)
            await session.commit()

            service = SeriesService(SeriesRepository(session), telegram_api=None)
            await service.create_episode(
                EpisodeCreate(season_id=season.id, episode_number=1, duration=42)
            )
            await service.create_episode(
                EpisodeCreate(season_id=season.id, episode_number=3, duration=42)
            )
            await session.commit()

            res = await batch_create_episodes(
                season_id=season.id,
                payload=BatchEpisodeCreateRequest(start_number=1, end_number=5, default_duration=45),
                service=service,
                admin={"id": 1, "role": "admin"},
            )
            assert res["created_count"] == 3
            assert res["skipped_count"] == 2
            assert res["created_numbers"] == [2, 4, 5]

            episodes = await service.repository.get_episodes_by_season(season.id)
            assert [e.episode_number for e in episodes] == [1, 2, 3, 4, 5]
            assert all(bool(e.short_code) for e in episodes)

            with pytest.raises(HTTPException) as exc_info:
                await batch_create_episodes(
                    season_id=season.id,
                    payload=BatchEpisodeCreateRequest(start_number=6, end_number=3),
                    service=service,
                    admin={"id": 1, "role": "admin"},
                )
            assert exc_info.value.status_code == 400
    finally:
        await engine.dispose()
