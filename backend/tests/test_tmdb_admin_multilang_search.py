"""RED/GREEN tests for admin multilingual TMDb search (UZ/EN/RU) & always-merged title_en."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_admin
from app.infrastructure.external.tmdb_client import TMDbClient, tmdb_client
from app.infrastructure.external.translator import TranslatorService
from app.main import app


@pytest.mark.asyncio
async def test_tmdb_search_always_merges_title_en_when_ru_has_3_plus_results():
    client = TMDbClient(api_key="mock_key")
    ru_resp = {
        "results": [
            {
                "id": 100 + i,
                "title": f"Человек-паук {i}",
                "original_title": f"Spider-Man {i}",
                "release_date": f"202{i}-01-01",
                "poster_path": f"/p{i}.jpg",
                "vote_average": 7.5 + i * 0.1,
            }
            for i in range(4)
        ]
    }
    en_resp = {
        "results": [
            {
                "id": 100 + i,
                "title": f"Spider-Man: Part {i}",
                "original_title": f"Spider-Man {i}",
                "release_date": f"202{i}-01-01",
                "poster_path": f"/p{i}.jpg",
            }
            for i in range(4)
        ]
    }

    async def _fake_req(endpoint: str, params: dict | None = None, **kwargs):
        return en_resp if (params or {}).get("language") == "en-US" else ru_resp

    with (
        patch.object(client, "_request_with_retry", side_effect=_fake_req),
        patch("app.infrastructure.external.tmdb_client.get_cache", AsyncMock(return_value=None)),
        patch("app.infrastructure.external.tmdb_client.set_cache", AsyncMock()),
    ):
        results = await client.search("Spider-Man", content_type="movie")

    assert len(results) == 4
    assert results[0]["title"] == "Человек-паук 0"
    assert results[0]["title_en"] == "Spider-Man: Part 0"
    assert results[3]["title_en"] == "Spider-Man: Part 3"


@pytest.mark.asyncio
async def test_tmdb_search_does_not_overwrite_ru_with_unrelated_en_order_when_matching_ids():
    client = TMDbClient(api_key="mock_key")
    ru_resp = {
        "results": [
            {
                "id": 634649,
                "title": "Человек-паук: Нет пути домой",
                "original_title": "Spider-Man: No Way Home",
                "release_date": "2021-12-15",
                "poster_path": "/nwh.jpg",
                "vote_average": 8.0,
            }
        ]
    }
    en_resp = {
        "results": [
            {
                "id": 634649,
                "title": "Spider-Man: No Way Home",
                "original_title": "Spider-Man: No Way Home",
                "release_date": "2021-12-15",
                "poster_path": "/nwh.jpg",
            },
            {
                "id": 999999,
                "title": "Spider-Man Bonus",
                "original_title": "Spider-Man Bonus",
                "release_date": "2022-01-01",
                "poster_path": "/b.jpg",
            },
        ]
    }

    async def _fake_req(endpoint: str, params: dict | None = None, **kwargs):
        return en_resp if (params or {}).get("language") == "en-US" else ru_resp

    with (
        patch.object(client, "_request_with_retry", side_effect=_fake_req),
        patch("app.infrastructure.external.tmdb_client.get_cache", AsyncMock(return_value=None)),
        patch("app.infrastructure.external.tmdb_client.set_cache", AsyncMock()),
    ):
        results = await client.search("Spider-Man", content_type="movie")

    assert len(results) == 2
    assert results[0]["tmdb_id"] == 634649
    assert results[0]["title_en"] == "Spider-Man: No Way Home"
    assert results[1]["tmdb_id"] == 999999
    assert results[1]["title_en"] == "Spider-Man Bonus"


def test_content_lookup_search_translates_uzbek_query_when_direct_search_empty():
    app.dependency_overrides[get_current_admin] = lambda: {"username": "admin", "role": "admin"}
    original_key = tmdb_client._api_key
    tmdb_client._api_key = "valid_test_key"
    client = TestClient(app)

    calls: list[str] = []

    async def _fake_search(query: str, content_type: str = "movie"):
        calls.append(query)
        if query == "Spider-Man":
            return [
                {
                    "id": 634649,
                    "tmdb_id": 634649,
                    "content_type": "movie",
                    "title": "Человек-паук: Нет пути домой",
                    "title_en": "Spider-Man: No Way Home",
                    "original_title": "Spider-Man: No Way Home",
                    "release_year": 2021,
                    "poster_url": "https://image.tmdb.org/t/p/w500/nwh.jpg",
                    "overview": "Spider-Man overview",
                    "vote_average": 8.0,
                }
            ]
        return []

    async def _fake_translate_queries(query: str):
        return ["Spider-Man", "Человек-паук"]

    try:
        with (
            patch(
                "app.api.v1.content_lookup.tmdb_client.search",
                side_effect=_fake_search,
            ),
            patch(
                "app.api.v1.content_lookup.translator_service.translate_search_queries_for_tmdb",
                side_effect=_fake_translate_queries,
            ),
        ):
            resp = client.get(
                "/api/v1/content-lookup/search",
                params={"q": "O'rgimchak odam", "content_type": "movie"},
            )
    finally:
        tmdb_client._api_key = original_key
        app.dependency_overrides.pop(get_current_admin, None)

    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert len(data) == 1
    assert data[0]["tmdb_id"] == 634649
    assert data[0]["title_en"] == "Spider-Man: No Way Home"
    assert "Spider-Man" in calls


@pytest.mark.asyncio
async def test_translate_search_queries_for_tmdb_uses_cache_and_fallback():
    service = TranslatorService(api_key="")
    with (
        patch("app.infrastructure.external.translator.get_cache", AsyncMock(return_value=None)),
        patch("app.infrastructure.external.translator.set_cache", AsyncMock()) as mock_set,
        patch.object(
            service,
            "_translate_query_via_gtx",
            AsyncMock(side_effect=["Home Alone", "Один дома"]),
        ),
    ):
        queries = await service.translate_search_queries_for_tmdb("Uyda yolg'iz")

    assert queries == ["Home Alone", "Один дома"]
    mock_set.assert_awaited_once()


@pytest.mark.asyncio
async def test_tmdb_search_direct_numeric_id_includes_title_en_and_content_type():
    client = TMDbClient(api_key="mock_key")

    async def _fake_details(tmdb_id: int, kind: str = "movie", content_type: str | None = None):
        effective = content_type or kind
        if tmdb_id == 1084244 and effective == "movie":
            return {
                "tmdb_id": 1084244,
                "content_type": "movie",
                "title": "История игрушек 5",
                "title_en": "Toy Story 5",
                "original_title": "Toy Story 5",
                "release_year": 2026,
                "poster_url": "https://image.tmdb.org/t/p/w500/ts5.jpg",
                "overview": "Toy Story 5 overview",
                "tmdb_rating": 8.2,
                "vote_count": 100,
                "popularity": 50.0,
            }
        return None

    with (
        patch.object(client, "get_details", side_effect=_fake_details),
        patch.object(client, "_request_with_retry", AsyncMock(return_value={"results": []})),
        patch("app.infrastructure.external.tmdb_client.get_cache", AsyncMock(return_value=None)),
        patch("app.infrastructure.external.tmdb_client.set_cache", AsyncMock()) as mock_set,
    ):
        results = await client.search("1084244", content_type="tv")

    assert len(results) == 1
    assert results[0]["tmdb_id"] == 1084244
    assert results[0]["content_type"] == "movie"
    assert results[0]["title"] == "История игрушек 5"
    assert results[0]["title_en"] == "Toy Story 5"
    assert mock_set.await_args.args[0].startswith("cache:tmdb:search:v5:")
