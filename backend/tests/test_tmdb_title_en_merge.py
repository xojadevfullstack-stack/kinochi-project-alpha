"""TDD regression tests for TMDb ru-RU/en-US title_en merge fixing Korean/Turkish drama matching."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest


@pytest.mark.asyncio
async def test_tmdb_search_merges_english_title_onto_russian_hit():
    from app.infrastructure.external.tmdb_client import TMDbClient

    client = TMDbClient()
    ru_resp = {
        "results": [
            {
                "id": 113268,
                "name": "Необыкновенный охотник на демонов",
                "original_name": "경이로운 소문",
                "first_air_date": "2020-11-28",
                "poster_path": "/abc.jpg",
                "vote_average": 8.2,
                "vote_count": 400,
                "popularity": 45.0,
                "genre_ids": [18, 9648, 10759],
            }
        ]
    }
    en_resp = {
        "results": [
            {
                "id": 113268,
                "name": "The Uncanny Counter",
                "original_name": "경이로운 소문",
                "first_air_date": "2020-11-28",
                "poster_path": "/abc.jpg",
            }
        ]
    }

    async def _fake_req(endpoint: str, params: dict | None = None):
        return en_resp if (params or {}).get("language") == "en-US" else ru_resp

    with (
        patch.object(client, "_request_with_retry", side_effect=_fake_req),
        patch("app.infrastructure.external.tmdb_client.get_cache", AsyncMock(return_value=None)),
        patch("app.infrastructure.external.tmdb_client.set_cache", AsyncMock()),
    ):
        results = await client.search("The Uncanny Counter", content_type="tv")

    assert len(results) == 1
    assert results[0]["title"] == "Необыкновенный охотник на демонов"
    assert results[0]["title_en"] == "The Uncanny Counter"


def test_score_tmdb_candidate_matches_via_merged_title_en_for_hangul_and_turkish_dramas():
    from scraper.smart_enricher import score_tmdb_candidate

    uncanny = {
        "id": 113268,
        "content_type": "series",
        "title": "Необыкновенный охотник на демонов",
        "title_en": "The Uncanny Counter",
        "original_title": "경이로운 소문",
        "release_year": 2020,
        "poster_url": "https://image.tmdb.org/t/p/w500/abc.jpg",
        "vote_average": 8.2,
        "vote_count": 400,
        "popularity": 45.0,
        "genre_ids": [18, 9648, 10759],
    }
    sc1 = score_tmdb_candidate(
        uncanny,
        query="The Uncanny Counter",
        target_year=2020,
        expected_original_title="Gyeong-i-ro-un So-mun",
        expected_en_title="The Uncanny Counter",
        expected_ru_title="Чудесный слух",
        media_type="dorama",
    )
    assert sc1 >= 80.0, f"Expected high match via title_en, got {sc1}"

    king = {
        "id": 93846,
        "content_type": "series",
        "title": "Король: Правитель вечности",
        "title_en": "The King: Eternal Monarch",
        "original_title": "더 킹 : 영원의 군주",
        "release_year": 2020,
        "poster_url": "https://image.tmdb.org/t/p/w500/xyz.jpg",
        "vote_average": 8.1,
        "vote_count": 500,
        "popularity": 50.0,
        "genre_ids": [10765, 18],
    }
    sc2 = score_tmdb_candidate(
        king,
        query="The King: Eternal Monarch",
        target_year=2020,
        expected_original_title="The King: Eternal Monarch",
        expected_en_title="The King: Eternal Monarch",
        expected_ru_title="Король: Вечный монарх",
        media_type="dorama",
    )
    assert sc2 >= 80.0, f"Expected high match via title_en, got {sc2}"
