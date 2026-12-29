"""Regression tests for movie open-topic: db persistence order, movie_repo.session fix, and 429/timeout retry."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_current_admin, get_movie_service
from app.domain.movies.entities import Movie
from app.main import app


@pytest.mark.asyncio
async def test_open_movie_topic_persists_before_intro_and_uses_movie_repo_session():
    order: list[str] = []
    app.dependency_overrides[get_current_admin] = lambda: {"username": "admin", "role": "admin"}

    mock_movie = Movie(id=42, title="Bank", code="BK1", release_year=2026, source_chat_id=None, source_topic_id=None)
    mock_session = AsyncMock()
    mock_srv = MagicMock()
    mock_srv.movie_repo = MagicMock(session=mock_session)
    mock_srv.get_movie = AsyncMock(return_value=mock_movie)

    async def _update_movie(**kw):
        order.append("update_movie")
        return mock_movie.model_copy(update=kw)

    mock_srv.update_movie = AsyncMock(side_effect=_update_movie)
    app.dependency_overrides[get_movie_service] = lambda: mock_srv

    fake_src_repo = MagicMock()
    fake_src_repo.get_all_sources = AsyncMock(return_value=[])
    fake_src_repo.get_by_chat_and_topic = AsyncMock(return_value=None)
    fake_src_repo.create_source = AsyncMock(side_effect=lambda _d: order.append("create_source"))

    async def _send_msg(**_kw):
        order.append("send_topic_message")
        raise RuntimeError("transient telegram send timeout")

    try:
        with patch("app.core.config.settings.AUTO_TOPIC_CHAT_ID", -1003847632555), \
             patch("app.api.v1.movies.telegram_client.create_forum_topic", new=AsyncMock(return_value=17777)), \
             patch("app.api.v1.movies.telegram_client.send_topic_message", new=AsyncMock(side_effect=_send_msg)), \
             patch("app.infrastructure.db.repositories.source_repository.SourceRepository", return_value=fake_src_repo), \
             patch("app.api.v1.movies.delete_cache_pattern", new=AsyncMock()):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                resp = await ac.post("/api/v1/movies/42/open-topic")
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 200
    assert resp.json()["topic_id"] == 17777
    assert order.index("update_movie") < order.index("send_topic_message")
    assert "create_source" in order
    mock_src_args = fake_src_repo.create_source.call_args[0][0]
    assert mock_src_args["topic_id"] == 17777


@pytest.mark.asyncio
async def test_create_forum_topic_retries_on_429_and_succeeds():
    from app.infrastructure.telegram.telegram_client import TelegramClient

    tg = TelegramClient()
    tg.bot_token = "fake-token"
    tg.base_url = "https://api.telegram.org/botfake-token"

    resp_429 = httpx.Response(429, json={"ok": False, "error_code": 429, "parameters": {"retry_after": 0}})
    resp_ok = httpx.Response(200, json={"ok": True, "result": {"message_thread_id": 18001}})

    fake_http = AsyncMock()
    fake_http.post = AsyncMock(side_effect=[resp_429, resp_ok])
    fake_ctx = AsyncMock()
    fake_ctx.__aenter__ = AsyncMock(return_value=fake_http)
    fake_ctx.__aexit__ = AsyncMock(return_value=False)

    with patch("app.infrastructure.telegram.telegram_client.httpx.AsyncClient", return_value=fake_ctx), \
         patch.object(tg, "_create_topic_via_userbot", new=AsyncMock(return_value=None)) as mock_ub:
        tid = await tg.create_forum_topic(-1003847632555, "Test Movie (2026)")

    assert tid == 18001
    assert fake_http.post.await_count == 2
    mock_ub.assert_not_awaited()
