"""RED/GREEN tests for channel_digest_entries table & translation file_size_bytes/quality columns."""
import importlib.util
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.domain.movies.entities import Movie, MovieTranslation
from app.domain.series.entities import EpisodeTranslation, SeasonCreate
from app.infrastructure.db.models.translation import EpisodeTranslationModel, MovieTranslationModel
from app.infrastructure.db.repositories.movie_repo import MovieRepositoryImpl
from app.infrastructure.db.repositories.series_repository import SeriesRepository
from app.infrastructure.db.session import Base


def test_digest_model_and_translation_media_meta_columns_exist():
    from app.infrastructure.db.models.channel_digest import ChannelDigestEntryModel

    for col in (
        "media_type",
        "media_id",
        "season_number",
        "episode_numbers",
        "source_type",
        "content_kind",
        "status",
        "batch_key",
        "telegram_message_ids",
        "sent_at",
    ):
        assert col in ChannelDigestEntryModel.__table__.columns

    for model in (MovieTranslationModel, EpisodeTranslationModel):
        assert "file_size_bytes" in model.__table__.columns
        assert "quality" in model.__table__.columns

    m_tr = MovieTranslation(movie_id=1, language="O'zbekcha (720p)", file_size_bytes=1_450_000_000, quality="720p")
    e_tr = EpisodeTranslation(episode_id=2, language="O'zbekcha (1080p)", file_size_bytes=650_000_000, quality="1080p")
    assert m_tr.file_size_bytes == 1_450_000_000
    assert m_tr.quality == "720p"
    assert e_tr.file_size_bytes == 650_000_000
    assert e_tr.quality == "1080p"


def test_alembic_migration_o5d6e7f8a9b0_is_reversible_from_n4c5d6e7f8a9():
    mig_path = (
        Path(__file__).resolve().parents[1]
        / "alembic"
        / "versions"
        / "o5d6e7f8a9b0_add_digest_and_translation_media_meta.py"
    )
    assert mig_path.exists(), f"Missing migration: {mig_path}"
    spec = importlib.util.spec_from_file_location("mig_o5", mig_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    assert mod.revision == "o5d6e7f8a9b0"
    assert mod.down_revision == "n4c5d6e7f8a9"
    assert callable(mod.upgrade) and callable(mod.downgrade)


@pytest.mark.asyncio
async def test_repositories_persist_file_size_bytes_and_quality():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            m_repo = MovieRepositoryImpl(session)
            movie = await m_repo.create(Movie(title="Bleyd", code="BLD1", short_code="5072", publish_status="published"))
            updated_movie = await m_repo.add_translation(
                movie.id,
                "O'zbekcha (720p)",
                "fid_bleyd_720",
                9001,
                file_size_bytes=1_520_435_200,
                quality="720p",
            )
            assert updated_movie is not None
            assert updated_movie.translations[0].file_size_bytes == 1_520_435_200
            assert updated_movie.translations[0].quality == "720p"

            s_repo = SeriesRepository(session)
            series = await s_repo.create_series({"title": "Yetti Qirollik", "publish_status": "published"})
            season = await s_repo.create_season(SeasonCreate(series_id=series.id, season_number=1))
            ep = await s_repo.create_episode(
                {"season_id": season.id, "episode_number": 1, "code": "YK1E1", "display_code": "S1-CH1"}
            )
            ep_id = ep.id
            await s_repo.add_episode_translation(
                ep_id,
                "O'zbekcha (1080p)",
                "fid_yk_e1",
                9002,
                file_size_bytes=734_003_200,
                quality="1080p",
            )
            await session.commit()

        async with session_maker() as verify_session:
            v_repo = SeriesRepository(verify_session)
            updated_ep = await v_repo.get_episode_by_id(ep_id)
            assert updated_ep is not None
            assert updated_ep.translations[0].file_size_bytes == 734_003_200
            assert updated_ep.translations[0].quality == "1080p"
    finally:
        await engine.dispose()
