"""Tests for release_date column, sorting order, enrichment, and serialization."""
from datetime import date, datetime
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.pages import _HOME_SLIM_FIELDS
from app.core.tmdb_auto_enrich import enrich_model_tmdb_extensions_safe, parse_tmdb_release_date
from app.domain.movies.entities import Movie
from app.domain.series.entities import SeriesSummary
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import SeriesModel
from app.infrastructure.db.query_filters import build_catalog_order_by
from app.infrastructure.db.session import Base


def test_models_have_indexed_nullable_release_date():
    for model_cls in (MovieModel, SeriesModel):
        assert hasattr(model_cls, "release_date")
        col = model_cls.__table__.c["release_date"]
        assert col.nullable is True
        assert col.index is True


def test_home_slim_fields_and_entities_expose_release_date():
    assert "release_date" in _HOME_SLIM_FIELDS
    m = Movie(
        id=1,
        title="Test Movie",
        code="TM01",
        release_year=2026,
        release_date=date(2026, 5, 15),
    )
    assert m.release_date == date(2026, 5, 15)
    now = datetime(2026, 12, 1)
    s = SeriesSummary(
        id=2,
        title="Test Series",
        release_year=2026,
        release_date=date(2026, 11, 2),
        created_at=now,
        updated_at=now,
    )
    assert s.release_date == date(2026, 11, 2)


def test_parse_tmdb_release_date():
    assert parse_tmdb_release_date("2026-05-15") == date(2026, 5, 15)
    assert parse_tmdb_release_date("2026-05-15T00:00:00Z") == date(2026, 5, 15)
    assert parse_tmdb_release_date("2026") is None
    assert parse_tmdb_release_date("bad-date") is None
    assert parse_tmdb_release_date(None) is None


@pytest.mark.asyncio
async def test_build_catalog_order_by_sorts_by_release_date_desc_within_year():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as session:
        session.add_all(
            [
                MovieModel(
                    id=1,
                    title="May 2026",
                    code="M1",
                    release_year=2026,
                    release_date=date(2026, 5, 15),
                    publish_status="published",
                    updated_at=datetime(2026, 12, 20),
                ),
                MovieModel(
                    id=2,
                    title="Nov 2026",
                    code="M2",
                    release_year=2026,
                    release_date=date(2026, 11, 20),
                    publish_status="published",
                    updated_at=datetime(2026, 12, 1),
                ),
                MovieModel(
                    id=3,
                    title="No date 2026",
                    code="M3",
                    release_year=2026,
                    release_date=None,
                    publish_status="published",
                    updated_at=datetime(2026, 12, 30),
                ),
                MovieModel(
                    id=4,
                    title="Dec 2025",
                    code="M4",
                    release_year=2025,
                    release_date=date(2025, 12, 30),
                    publish_status="published",
                    updated_at=datetime(2026, 12, 31),
                ),
            ]
        )
        await session.commit()

        rows = (
            await session.execute(
                select(MovieModel).order_by(*build_catalog_order_by(MovieModel, None))
            )
        ).scalars().all()
        assert [r.id for r in rows] == [2, 1, 3, 4]

    await engine.dispose()


@pytest.mark.asyncio
async def test_auto_enrich_populates_release_date_and_missing_year():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as session:
        movie = MovieModel(
            title="New Film",
            code="NF1",
            tmdb_id=999,
            release_year=None,
            release_date=None,
            logo_url="https://img/logo.png",
            age_rating="12+",
            imdb_id="tt1234567",
            trailer_url="https://youtu.be/abc",
            genres="Drama",
            publish_status="published",
        )
        session.add(movie)
        await session.commit()
        await session.refresh(movie)

        fake_details = {"release_date": "2026-08-21"}
        with (
            patch(
                "app.core.tmdb_auto_enrich.tmdb_client.get_images_meta",
                new=AsyncMock(return_value={}),
            ),
            patch(
                "app.core.tmdb_auto_enrich.tmdb_client.get_certification_and_releases",
                new=AsyncMock(return_value={}),
            ),
            patch(
                "app.core.tmdb_auto_enrich.tmdb_client.get_alternative_titles",
                new=AsyncMock(return_value=[]),
            ),
            patch(
                "app.core.tmdb_auto_enrich.tmdb_client.get_external_ids",
                new=AsyncMock(return_value={}),
            ),
            patch(
                "app.core.tmdb_auto_enrich.tmdb_client.get_details",
                new=AsyncMock(return_value=fake_details),
            ),
        ):
            changed = await enrich_model_tmdb_extensions_safe(session, movie, "movie")

        assert changed is True
        assert movie.release_date == date(2026, 8, 21)
        assert movie.release_year == 2026

    await engine.dispose()
