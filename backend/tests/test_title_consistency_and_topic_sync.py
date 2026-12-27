"""RED/GREEN tests for Uzbek franchise title normalization, raw_foreign number stripping, and Telegram topic rename sync."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin, get_db_session
from app.domain.movies.entities import Movie
from app.domain.series.entities import Series
from app.infrastructure.external.translator import normalize_uzbek_title_orthography
from app.infrastructure.telegram.telegram_client import telegram_client
from app.main import app
from scraper.smart_enricher import pick_canonical_uzbek_title


def test_normalize_uzbek_franchise_title_fixes_forsaj_variants_and_typos():
    assert normalize_uzbek_title_orthography("Formasaj 3: Tokio drifti") == "Forsaj 3: Tokio drifti"
    assert normalize_uzbek_title_orthography("Beshinchi Forsaj") == "Forsaj 5"
    assert normalize_uzbek_title_orthography("Fast & Furious 4") == "Forsaj 4"
    assert normalize_uzbek_title_orthography("Fast & Furious 6") == "Forsaj 6"
    assert normalize_uzbek_title_orthography("Fast & Furious 9") == "Forsaj 9"
    assert normalize_uzbek_title_orthography("Fast Five") == "Forsaj 5"
    assert normalize_uzbek_title_orthography("Fast X") == "Forsaj 10"
    assert normalize_uzbek_title_orthography("Haqiqiy Ta’lim") == "Haqiqiy Ta'lim"


def test_pick_canonical_uzbek_title_rejects_numbered_english_echo():
    picked = pick_canonical_uzbek_title(
        existing_title="Fast & Furious 4",
        translated_title="Fast & Furious 4",
        is_translated=True,
        tmdb_title="Форсаж 4",
        tmdb_original="Fast & Furious",
        tmdb_en="Fast & Furious",
        donor_title="FORSAJ 4",
    )
    assert picked.lower() == "forsaj 4"

    picked_num = pick_canonical_uzbek_title(
        existing_title="Beshinchi Forsaj",
        translated_title="Fast Five",
        is_translated=True,
        tmdb_title="Форсаж 5",
        tmdb_original="Fast Five",
        tmdb_en="Fast Five",
        donor_title="Beshinchi Forsaj",
    )
    assert picked_num == "Forsaj 5"


@pytest.mark.asyncio
async def test_telegram_client_edit_forum_topic_calls_bot_api():
    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.json.return_value = {"ok": True, "result": True}

    with patch.object(telegram_client, "bot_token", "123:TEST"), \
         patch("httpx.AsyncClient.post", new=AsyncMock(return_value=fake_resp)) as mock_post:
        ok = await telegram_client.edit_forum_topic(-100123, 456, "📺 Haqiqiy Ta'lim (2026)")

    assert ok is True
    assert mock_post.await_count == 1
    assert "editForumTopic" in mock_post.call_args.args[0]
    assert mock_post.call_args.kwargs["json"] == {
        "chat_id": -100123,
        "message_thread_id": 456,
        "name": "📺 Haqiqiy Ta'lim (2026)",
    }


@pytest.mark.asyncio
async def test_update_movie_and_series_sync_forum_topic_title_when_renamed():
    mock_session = AsyncMock(spec=AsyncSession)
    app.dependency_overrides[get_db_session] = lambda: mock_session
    app.dependency_overrides[get_current_admin] = lambda: {"id": 1, "role": "admin"}

    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    old_movie = Movie(id=1162, title="Fast & Furious 4", code="FF4001", release_year=2009, source_chat_id=-100999, source_topic_id=77)
    new_movie = Movie(id=1162, title="Forsaj 4", code="FF4001", release_year=2009, source_chat_id=-100999, source_topic_id=77)
    old_series = Series(id=1235, title="Chaqarxona", release_year=2026, created_at=now, updated_at=now, source={"id": 1, "name": "s", "type": "superguruh", "chat_id": -100999, "topic_id": 88, "created_at": now})
    new_series = Series(id=1235, title="Haqiqiy Ta'lim", release_year=2026, created_at=now, updated_at=now, source={"id": 1, "name": "s", "type": "superguruh", "chat_id": -100999, "topic_id": 88, "created_at": now})

    try:
        with patch("app.application.movies.service.MovieService.get_movie", new=AsyncMock(return_value=old_movie)), \
             patch("app.application.movies.service.MovieService.update_movie", new=AsyncMock(return_value=new_movie)), \
             patch("app.application.series.series_service.SeriesService.get_series_by_id", new=AsyncMock(return_value=old_series)), \
             patch("app.application.series.series_service.SeriesService.update_series", new=AsyncMock(return_value=new_series)), \
             patch("app.api.v1.movies.delete_cache_pattern", new=AsyncMock()), \
             patch("app.api.v1.series.delete_cache_pattern", new=AsyncMock()), \
             patch.object(telegram_client, "edit_forum_topic", new=AsyncMock(return_value=True), create=True) as mock_edit:
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                rm = await client.put("/api/v1/movies/1162", json={"title": "Forsaj 4"})
                assert rm.status_code == 200
                rs = await client.put("/api/v1/series/1235", json={"title": "Haqiqiy Ta'lim"})
                assert rs.status_code == 200

            assert mock_edit.await_count == 2
            mock_edit.assert_any_await(-100999, 77, "🎬 Forsaj 4 (2009)")
            mock_edit.assert_any_await(-100999, 88, "📺 Haqiqiy Ta'lim (2026)")
    finally:
        app.dependency_overrides.clear()
