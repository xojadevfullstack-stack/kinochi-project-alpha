from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import EpisodeModel, SeasonModel, SeriesModel
from app.infrastructure.db.models.smm import SmmClipJobModel
from app.infrastructure.db.session import Base
from scripts.audit_catalog_and_smm_health import (
    collect_catalog_and_smm_health,
    format_health_report_uz,
)


@pytest.mark.asyncio
async def test_health_audit_detects_ep1_missing_gaps_cyrillic_posters_and_smm_stalls():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    now = datetime.now(timezone.utc)

    async with session_factory() as db:
        # 1. Clean series & season (should NOT be flagged)
        s_ok = SeriesModel(
            title="Clean Series",
            description="O'zbek tilidagi toza tavsif.",
            poster_url="/api/v1/posters/tg/series_ok",
            publish_status="published",
        )
        db.add(s_ok)
        await db.flush()
        sea_ok = SeasonModel(series_id=s_ok.id, season_number=1, title="1-fasl")
        db.add(sea_ok)
        await db.flush()
        db.add_all([
            EpisodeModel(season_id=sea_ok.id, episode_number=1, code="e1", display_code="S1-E1"),
            EpisodeModel(season_id=sea_ok.id, episode_number=2, code="e2", display_code="S1-E2"),
        ])

        # 2. Defective series: missing Ep 1, episode gap [2, 4], Cyrillic description, external TMDB poster
        s_bad = SeriesModel(
            title="Defective Series",
            description="Это русское описание сериала которое не переведено.",
            poster_url="https://image.tmdb.org/t/p/original/abc.jpg",
            tmdb_id=12345,
            publish_status="published",
        )
        db.add(s_bad)
        await db.flush()
        sea_bad = SeasonModel(series_id=s_bad.id, season_number=1, title="1-fasl")
        db.add(sea_bad)
        await db.flush()
        db.add_all([
            EpisodeModel(season_id=sea_bad.id, episode_number=2, code="e3", display_code="S1-E2"),
            EpisodeModel(season_id=sea_bad.id, episode_number=4, code="e4", display_code="S1-E4"),
        ])

        # 3. Defective movie: Cyrillic description + unlocalized TMDB poster
        m_bad = MovieModel(
            title="Defective Movie",
            description="Русский текст без перевода на узбекский язык.",
            poster_url="https://image.tmdb.org/t/p/original/xyz.jpg",
            tmdb_id=54321,
            code="M900",
            publish_status="published",
        )
        db.add(m_bad)

        # 4. Stuck SMM generating job & partial failed completed job
        db.add(
            SmmClipJobModel(
                movie_code="M900",
                title="Stuck Clip",
                status="generating",
                progress_pct=15,
                progress_stage="[2/2] AI sahna...",
                updated_at=now - timedelta(minutes=30),
                created_at=now - timedelta(hours=1),
                platforms_status={},
            )
        )
        db.add(
            SmmClipJobModel(
                movie_code="M901",
                title="Partial Clip",
                status="completed",
                progress_pct=100,
                progress_stage="Done",
                created_at=now - timedelta(hours=2),
                updated_at=now - timedelta(hours=2),
                platforms_status={
                    "facebook": {"status": "published"},
                    "telegram": {"status": "failed", "error": "Video topilmadi"},
                },
            )
        )
        await db.commit()

    async with session_factory() as db:
        report = await collect_catalog_and_smm_health(db, now=now)

    await engine.dispose()

    assert len(report["missing_ep1_seasons"]) == 1
    assert report["missing_ep1_seasons"][0]["series_id"] == s_bad.id

    assert len(report["seasons_with_gaps"]) == 1
    assert report["seasons_with_gaps"][0]["missing_episodes"] == [1, 3]

    assert any(r["id"] == s_bad.id for r in report["cyrillic_series"])
    assert any(r["id"] == m_bad.id for r in report["cyrillic_movies"])

    assert any(r["id"] == s_bad.id for r in report["unlocalized_series_posters"])
    assert any(r["id"] == m_bad.id for r in report["unlocalized_movies_posters"])

    assert len(report["stuck_smm_generating"]) == 1
    assert len(report["partial_failed_smm"]) == 1

    text = format_health_report_uz(report)
    assert "Defective Series" in text
    assert "Stuck Clip" in text
