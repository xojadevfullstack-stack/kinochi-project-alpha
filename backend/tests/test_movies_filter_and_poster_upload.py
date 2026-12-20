"""RED/GREEN tests for source_type/code search in list_movies and poster upload validation."""
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.domain.movies.entities import Movie
from app.infrastructure.db.repositories.movie_repo import MovieRepositoryImpl
from app.infrastructure.db.session import Base


@pytest.mark.asyncio
async def test_list_movies_filters_by_source_type_and_searches_code():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            repo = MovieRepositoryImpl(session)
            await repo.create(
                Movie(
                    title="Dyuna",
                    code="DUNE01",
                    short_code="9101",
                    source_type="asilmedia",
                    publish_status="published",
                )
            )
            await repo.create(
                Movie(
                    title="Avatar",
                    code="AVAT02",
                    short_code="9102",
                    source_type="uzmovi",
                    publish_status="published",
                )
            )
            await session.commit()

            asil_items, asil_total = await repo.list_movies(source_type="asilmedia", publish_status="all")
            assert asil_total == 1
            assert len(asil_items) == 1
            assert asil_items[0].code == "DUNE01"

            code_items, code_total = await repo.list_movies(search="AVAT02", publish_status="all")
            assert code_total == 1
            assert code_items[0].title == "Avatar"
    finally:
        await engine.dispose()


def test_posters_upload_route_and_image_validator():
    from app.api.v1 import posters as posters_api

    route_paths = {getattr(r, "path", None) for r in posters_api.router.routes}
    assert "/posters/upload" in route_paths
    assert posters_api.is_allowed_poster_upload("poster.jpg", "image/jpeg") is True
    assert posters_api.is_allowed_poster_upload("cover.webp", "application/octet-stream") is True
    assert posters_api.is_allowed_poster_upload("video.mp4", "video/mp4") is False
