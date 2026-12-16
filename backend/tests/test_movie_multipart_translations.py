"""RED/GREEN tests for multi-part movie translations (Variant C - Slice 1)."""
import importlib.util
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.movies import LinkVideoRequest, MovieTranslationResponse
from app.core.admission_gate import final_check
from app.domain.movies.entities import Movie, MovieTranslation
from app.infrastructure.db.models.translation import EpisodeTranslationModel, MovieTranslationModel
from app.infrastructure.db.repositories.movie_repo import MovieRepositoryImpl
from app.infrastructure.db.session import Base


def test_movie_translation_schemas_and_admission_gate_support_part_number():
    assert "part_number" in MovieTranslationModel.__table__.columns
    assert "part_number" not in EpisodeTranslationModel.__table__.columns
    tr_domain = MovieTranslation(movie_id=1, language="1-qism (720p)", part_number=1)
    assert tr_domain.part_number == 1

    tr_resp = MovieTranslationResponse(id=10, movie_id=1, language="2-qism (720p)", part_number=2)
    assert tr_resp.part_number == 2

    req = LinkVideoRequest(message_id=555, language="O'zbekcha", part_number=2)
    assert req.part_number == 2

    ok, defects = final_check(
        "movie",
        {
            "telegram_file_id": "fid_part2",
            "storage_channel_message_id": 556,
            "language": "O'zbekcha",
            "part_number": 2,
            "duration": 4800,
            "existing_translations": [
                {
                    "language": "O'zbekcha",
                    "part_number": 1,
                    "telegram_file_id": "fid_part1",
                    "storage_channel_message_id": 555,
                }
            ],
        },
    )
    assert ok is True, f"Unexpected defects: {defects}"


@pytest.mark.asyncio
async def test_movie_repository_adds_multiple_parts_and_sorts_by_part_number():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            repo = MovieRepositoryImpl(session)
            movie = await repo.create(Movie(title="Dyuna", code="DUNE01", short_code="9001", publish_status="published"))

            # Insert Part 2 first, then Part 1 to verify deterministic sorting by part_number
            await repo.add_translation(
                movie.id,
                language="O'zbekcha",
                telegram_file_id="fid_p2",
                storage_channel_message_id=2002,
                part_number=2,
            )
            saved = await repo.add_translation(
                movie.id,
                language="O'zbekcha",
                telegram_file_id="fid_p1",
                storage_channel_message_id=2001,
                part_number=1,
            )
            await session.commit()

            assert saved is not None
            assert [(t.part_number, t.storage_channel_message_id) for t in saved.translations] == [
                (1, 2001),
                (2, 2002),
            ]

            with pytest.raises(ValueError, match="No overwrite"):
                await repo.add_translation(
                    movie.id,
                    language="O'zbekcha",
                    telegram_file_id="fid_p1_dup",
                    storage_channel_message_id=2003,
                    part_number=1,
                )
    finally:
        await engine.dispose()


def test_alembic_part_number_migration_exists_with_downgrade():
    mig_path = Path("backend/alembic/versions/m3b4c5d6e7f8_add_part_number_to_movie_translations.py")
    if not mig_path.exists():
        mig_path = Path("alembic/versions/m3b4c5d6e7f8_add_part_number_to_movie_translations.py")
    assert mig_path.exists(), "Migration m3b4c5d6e7f8 missing"
    spec = importlib.util.spec_from_file_location("m3b4c5d6e7f8", mig_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    assert mod.down_revision == "l2a3b4c5d6e7"
    assert callable(mod.upgrade) and callable(mod.downgrade)
