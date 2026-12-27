"""RED/GREEN regression test: PUT /movies/{id} with source_id=null must NOT wipe Telegram topic link and must rename topic."""
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin, get_db_session
from app.domain.movies.entities import Movie
from app.domain.series.entities import Series
from app.infrastructure.telegram.telegram_client import telegram_client
from app.main import app


@pytest.mark.asyncio
async def test_put_movie_with_null_source_id_preserves_topic_and_renames_it():
    mock_session = AsyncMock(spec=AsyncSession)
    app.dependency_overrides[get_db_session] = lambda: mock_session
    app.dependency_overrides[get_current_admin] = lambda: {"id": 1, "role": "admin"}

    old_movie = Movie(
        id=1162,
        title="Fast & Furious 4",
        code="ERH6RB",
        release_year=2009,
        source_chat_id=-1003847632555,
        source_topic_id=15221,
    )
    captured_kwargs = {}

    async def _fake_update(self, movie_id, **kwargs):
        captured_kwargs.update(kwargs)
        return Movie(
            id=1162,
            title=kwargs.get("title", old_movie.title),
            code="ERH6RB",
            release_year=old_movie.release_year,
            source_chat_id=kwargs["source_chat_id"] if "source_chat_id" in kwargs else old_movie.source_chat_id,
            source_topic_id=kwargs["source_topic_id"] if "source_topic_id" in kwargs else old_movie.source_topic_id,
        )

    try:
        with patch("app.application.movies.service.MovieService.get_movie", new=AsyncMock(return_value=old_movie)), \
             patch("app.application.movies.service.MovieService.update_movie", new=_fake_update), \
             patch("app.api.v1.movies.delete_cache_pattern", new=AsyncMock()), \
             patch.object(telegram_client, "edit_forum_topic", new=AsyncMock(return_value=True)) as mock_edit:
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.put(
                    "/api/v1/movies/1162",
                    json={"title": "Forsaj 4", "source_id": None},
                )
            assert resp.status_code == 200
            assert "source_chat_id" not in captured_kwargs
            assert "source_topic_id" not in captured_kwargs
            assert resp.json()["source_chat_id"] == -1003847632555
            assert resp.json()["source_topic_id"] == 15221
            mock_edit.assert_awaited_once_with(-1003847632555, 15221, "🎬 Forsaj 4 (2009)")
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_put_series_with_null_source_id_preserves_source_and_renames_source_and_topic():
    now = datetime.now(timezone.utc)
    mock_session = AsyncMock(spec=AsyncSession)
    app.dependency_overrides[get_db_session] = lambda: mock_session
    app.dependency_overrides[get_current_admin] = lambda: {"id": 1, "role": "admin"}

    old_series = Series(
        id=1235,
        title="Chaqarxona",
        release_year=2026,
        source_id=1461,
        created_at=now,
        updated_at=now,
        source={"id": 1461, "name": "Chaqarxona", "type": "superguruh", "chat_id": -1003847632555, "topic_id": 14979, "created_at": now},
    )
    captured_update = {}
    fake_source_row = MagicMock()
    fake_source_row.name = "Chaqarxona"
    mock_session.get.return_value = fake_source_row

    async def _fake_update(self, sid, data):
        captured_update.update(data)
        return Series(
            id=1235,
            title=data.get("title", old_series.title),
            release_year=old_series.release_year,
            source_id=data["source_id"] if "source_id" in data else old_series.source_id,
            created_at=now,
            updated_at=now,
            source=old_series.source if "source_id" not in data else None,
        )

    try:
        with patch("app.application.series.series_service.SeriesService.get_series_by_id", new=AsyncMock(return_value=old_series)), \
             patch("app.application.series.series_service.SeriesService.update_series", new=_fake_update), \
             patch("app.api.v1.series.delete_cache_pattern", new=AsyncMock()), \
             patch.object(telegram_client, "edit_forum_topic", new=AsyncMock(return_value=True)) as mock_edit:
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.put(
                    "/api/v1/series/1235",
                    json={"title": "Haqiqiy Ta'lim", "source_id": None},
                )
            assert resp.status_code == 200
            assert "source_id" not in captured_update
            mock_edit.assert_awaited_once_with(-1003847632555, 14979, "📺 Haqiqiy Ta'lim (2026)")
    finally:
        app.dependency_overrides.clear()
