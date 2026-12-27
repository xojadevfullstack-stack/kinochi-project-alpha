"""RED/GREEN tests for canonical Uzbek title rules and Cyrillic description leak prevention."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin, get_db_session
from app.infrastructure.external.translator import normalize_uzbek_title_orthography
from app.main import app


def test_normalize_uzbek_title_canonical_replacements():
    assert normalize_uzbek_title_orthography("O'yinlar ochko'zi: Hosil tongi") == "Hayot-mamot o'yinlari: Hosil tongi"
    assert normalize_uzbek_title_orthography("The Hunger Games: Sunrise on the Reaping") == "Hayot-mamot o'yinlari: Sunrise on the Reaping"
    assert normalize_uzbek_title_orthography("Ruhlar dengizida yo'qolganlar") == "Ruhlar olami"
    assert normalize_uzbek_title_orthography("It's What's Inside") == "Ichimizdagi sir"
    assert normalize_uzbek_title_orthography("Thor") == "Tor"
    assert normalize_uzbek_title_orthography("Thor: Love and Thunder") == "Thor: Love and Thunder"


@pytest.mark.asyncio
async def test_content_lookup_blocks_untranslated_cyrillic_description():
    mock_session = AsyncMock(spec=AsyncSession)
    mock_result = MagicMock()
    mock_result.all.return_value = []
    mock_session.execute.return_value = mock_result

    app.dependency_overrides[get_db_session] = lambda: mock_session
    app.dependency_overrides[get_current_admin] = lambda: {"id": 1, "role": "admin"}

    fake_details = {
        "tmdb_id": 10195,
        "title": "Тор",
        "original_title": "Thor",
        "title_en": "Thor",
        "overview": "Эпическое приключение происходит как на нашей планете Земля...",
        "genres_raw": [],
        "release_year": 2011,
    }
    try:
        with patch("app.api.v1.content_lookup.tmdb_client.get_details", new=AsyncMock(return_value=fake_details)), \
             patch("app.api.v1.content_lookup.translator_service.translate_to_uzbek", new=AsyncMock(return_value=(fake_details["overview"], False))), \
             patch("app.api.v1.content_lookup.translator_service.translate_title_to_uzbek", new=AsyncMock(return_value=("Tor", True))), \
             patch.object(__import__("app.api.v1.content_lookup", fromlist=["tmdb_client"]).tmdb_client, "_api_key", "mock_key"):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.get("/api/v1/content-lookup/details/movie/10195")
            assert resp.status_code == 200
            body = resp.json()
            assert body["description"] == ""
            assert body["is_translated"] is False
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_audit_autofix_replaces_cyrillic_only_when_translated():
    fake_movie = MagicMock()
    fake_movie.id = 1206
    fake_movie.tmdb_id = 10195
    fake_movie.title = "Tor"
    fake_movie.poster_url = "https://example.com/poster.jpg"
    fake_movie.description = "Эпическое приключение происходит как на нашей планете Земля и в другом мире."
    fake_movie.genres = "Fantastika"
    fake_movie.trailer_url = "https://youtube.com/watch?v=abc"
    fake_movie.release_year = 2011
    fake_movie.imdb_rating = 7.0
    fake_movie.tmdb_rating = 7.0
    fake_movie.categories = [MagicMock(id=1, name="Fantastika")]

    mock_session = AsyncMock(spec=AsyncSession)
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = fake_movie
    mock_session.execute.return_value = mock_result

    app.dependency_overrides[get_db_session] = lambda: mock_session
    app.dependency_overrides[get_current_admin] = lambda: {"id": 1, "role": "admin"}

    ru_overview = "Эпическое приключение происходит как на нашей планете Земля и в вымышленном королевстве Асгард."
    uz_overview = "Epik sarguzasht Yer sayyorasida va Asgard qirolligida kechadi."
    fake_details = {
        "tmdb_id": 10195,
        "overview": ru_overview,
        "genres": ["Fantastika"],
        "release_year": 2011,
        "vote_average": 7.0,
    }
    try:
        audit_mod = __import__("app.api.v1.audit", fromlist=["tmdb_client"])
        with patch.object(audit_mod.tmdb_client, "_api_key", "mock_key"), \
             patch("app.api.v1.audit.tmdb_client.get_details", new=AsyncMock(return_value=fake_details)), \
             patch("app.api.v1.audit.translator_service.translate_to_uzbek", new=AsyncMock(return_value=(ru_overview, False))), \
             patch("app.api.v1.audit.delete_cache_pattern", new=AsyncMock()):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                r1 = await client.post("/api/v1/audit/autofix/movie/1206")
            assert r1.status_code == 200
            assert "Tasnif (O'zbekcha)" not in r1.json()["fixed_fields"]
            assert fake_movie.description.startswith("Эпическое")

        with patch.object(audit_mod.tmdb_client, "_api_key", "mock_key"), \
             patch("app.api.v1.audit.tmdb_client.get_details", new=AsyncMock(return_value=fake_details)), \
             patch("app.api.v1.audit.translator_service.translate_to_uzbek", new=AsyncMock(return_value=(uz_overview, True))), \
             patch("app.api.v1.audit.delete_cache_pattern", new=AsyncMock()):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                r2 = await client.post("/api/v1/audit/autofix/movie/1206")
            assert r2.status_code == 200
            assert "Tasnif (O'zbekcha)" in r2.json()["fixed_fields"]
            assert fake_movie.description == uz_overview
    finally:
        app.dependency_overrides.clear()
