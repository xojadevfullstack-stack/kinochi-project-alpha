import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def test_score_tmdb_candidate_rejects_noisy_concert_title_mismatch():
    """'Dream Galaxy' must not score >= 50 against 'BanG Dream! 11th☆LIVE DAY1...GALAXY to GALAXY'."""
    from scraper.smart_enricher import score_tmdb_candidate

    wrong_concert = {
        "id": 1298888,
        "title": "BanG Dream! 11th☆LIVE DAY1 : Poppin'Party×RAISE A SUILEN「GALAXY to GALAXY」",
        "original_title": "BanG Dream! 11th☆LIVE DAY1 : Poppin'Party×RAISE A SUILEN「GALAXY to GALAXY」",
        "release_year": 2023,
        "poster_url": "https://image.tmdb.org/t/p/w500/6fkS8ClkEO7tjoZtvDrDgKCS72c.jpg",
        "vote_average": 0.0,
        "genre_ids": [10402],
        "content_type": "movie",
    }
    score = score_tmdb_candidate(
        wrong_concert,
        query="Dream Galaxy",
        target_year=2026,
        expected_original_title="Dream Galaxy",
    )
    assert score < 50.0, f"Expected < 50.0 for noisy concert mismatch, got {score}"


def test_score_tmdb_candidate_prefers_exact_movie_match():
    from scraper.smart_enricher import score_tmdb_candidate

    exact_movie = {
        "id": 1359005,
        "title": "Per Aspera Ad Astra",
        "original_title": "星河入梦",
        "release_year": 2026,
        "poster_url": "https://image.tmdb.org/t/p/w500/cuNGOSr0oSuBm0uAa28516Iw3Bw.jpg",
        "vote_average": 8.1,
        "content_type": "movie",
    }
    score = score_tmdb_candidate(
        exact_movie,
        query="Per Aspera Ad Astra",
        target_year=2026,
        expected_original_title="Per Aspera Ad Astra",
    )
    assert score >= 90.0


def test_gemini_identify_movie_retries_503_and_requests_search_titles(monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock
    import httpx
    import scraper.smart_enricher as se

    monkeypatch.setattr(se.settings, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(se.asyncio, "sleep", AsyncMock())

    calls = []

    class FakeResp:
        def __init__(self, status_code, body):
            self.status_code = status_code
            self._body = body

        def json(self):
            return self._body

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, json=None, **kwargs):
            calls.append((url, json))
            if len(calls) == 1:
                return FakeResp(503, {"error": {"code": 503}})
            return FakeResp(
                200,
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": (
                                            '{"clean_uz_title": "Ouk Strit ko\'chasining oxiri",'
                                            ' "original_title": null,'
                                            ' "search_title_en": "The End of Oak Street",'
                                            ' "search_title_ru": "Конец Оук-Стрит",'
                                            ' "release_year": 2026}'
                                        )
                                    }
                                ]
                            }
                        }
                    ]
                },
            )

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)

    result = asyncio.run(se.gemini_identify_movie("Ouk Strit ko'chasining oxiri", year_hint=2026))
    assert result is not None
    assert result["search_title_en"] == "The End of Oak Street"
    # Must retry 503 on the SAME primary model instead of breaking immediately
    assert len(calls) == 2
    assert calls[0][0] == calls[1][0]
    # Must enforce JSON mime type and instruct search_title_en translation even when original_title is null
    payload = calls[0][1]
    assert payload["generationConfig"].get("responseMimeType") == "application/json"
    prompt_text = payload["contents"][0]["parts"][0]["text"]
    assert "search_title_en" in prompt_text and "tarjima" in prompt_text.lower()


def test_score_tmdb_candidate_matches_end_of_oak_street_via_search_title_en():
    from scraper.smart_enricher import score_tmdb_candidate

    cand = {
        "id": 1101383,
        "title": "The End of Oak Street",
        "original_title": "The End of Oak Street",
        "release_year": 2026,
        "poster_url": "https://image.tmdb.org/t/p/w500/abc.jpg",
        "vote_average": 0.0,
        "content_type": "movie",
    }
    score = score_tmdb_candidate(
        cand,
        query="The End of Oak Street",
        target_year=2026,
        expected_en_title="The End of Oak Street",
    )
    assert score >= 90.0


def test_pick_canonical_uzbek_title_preserves_uzbek_when_translation_fails():
    from scraper.smart_enricher import pick_canonical_uzbek_title

    # When translation returns False (fallback to English), keep existing Uzbek title
    assert (
        pick_canonical_uzbek_title(
            existing_title="Ouk Strit ko'chasining oxiri",
            translated_title="The End of Oak Street",
            is_translated=False,
            tmdb_title="The End of Oak Street",
            tmdb_original="The End of Oak Street",
        )
        == "Ouk Strit ko'chasining oxiri"
    )
    # When translation explicitly succeeds in Uzbek, accept canonical title
    assert (
        pick_canonical_uzbek_title(
            existing_title="Odam o'rgimchak",
            translated_title="O'rgimchak odam",
            is_translated=True,
            tmdb_title="Spider-Man",
            tmdb_original="Spider-Man",
        )
        == "O'rgimchak odam"
    )
    # When Gemini failed and machine GTX fallback returned a calque (is_translated=False),
    # keep existing clean Uzbek donor title instead of overwriting with calque
    assert (
        pick_canonical_uzbek_title(
            existing_title="Darbadar Yer",
            translated_title="Qochgan Yer",
            is_translated=False,
            tmdb_title="Блуждающая Земля",
            tmdb_original="流浪地球",
            tmdb_en="The Wandering Earth",
        )
        == "Darbadar Yer"
    )
    # Even when Gemini marks is_translated=True, never overwrite clean Uzbek donor title
    # with untranslated English/original TMDb title or raw Russian transliteration
    assert (
        pick_canonical_uzbek_title(
            existing_title="Anne with an E",
            translated_title="Anne with an E",
            is_translated=True,
            tmdb_title="Anne with an E",
            tmdb_original="Anne with an E",
            tmdb_en="Anne with an E",
            donor_title="Meni Enn deb chaqiring",
        )
        == "Meni Enn deb chaqiring"
    )
    assert (
        pick_canonical_uzbek_title(
            existing_title="Orol",
            translated_title="Ostrov",
            is_translated=True,
            tmdb_title="Остров",
            tmdb_original="The Island",
            tmdb_en="The Island",
            donor_title="Orol",
        )
        == "Orol"
    )


def test_score_tmdb_candidate_rejects_animation_for_dorama():
    """Live-action dorama ('Orol') must not match an Animation (16) anime ('ISLAND')."""
    from scraper.smart_enricher import score_tmdb_candidate

    anime_island = {
        "id": 80535,
        "title": "ISLAND",
        "original_title": "ISLAND",
        "release_year": 2018,
        "poster_url": "https://image.tmdb.org/t/p/w500/x.jpg",
        "vote_average": 7.0,
        "genre_ids": [16, 35, 18],
        "content_type": "tv",
    }
    score = score_tmdb_candidate(
        anime_island,
        query="ISLAND",
        target_year=2022,
        expected_en_title="Island",
        media_type="dorama",
        source="asilmedia",
    )
    assert score <= -150.0, f"Expected animation rejection for dorama, got {score}"


def test_enrich_and_page_routing_isolates_anime_cartoon_and_dorama(monkeypatch):
    import asyncio
    import scraper.smart_enricher as se
    from scraper.telethon_moderator_pipeline import resolve_page_ids

    async def fake_cats():
        return {
            "anime": 2,
            "animatsiya": 22,
            "drama": 3,
            "doramalar": 40,
            "tarjima kinolar": 36,
            "turk seriallari": 39,
            "hind kinolari": 37,
        }

    monkeypatch.setattr(se, "get_all_categories_map", fake_cats)

    async def fake_gemini(*args, **kwargs):
        return None

    monkeypatch.setattr(se, "gemini_identify_movie", fake_gemini)
    monkeypatch.setattr(se.translator_service, "translate_title_to_uzbek", lambda **kw: asyncio.sleep(0, result=(kw.get("title"), False)))
    monkeypatch.setattr(se.translator_service, "translate_to_uzbek", lambda text: asyncio.sleep(0, result=(text, False)))

    async def run_case(raw_title, media_type, source, tmdb_item):
        async def fake_search(query, content_type="movie"):
            return [{
                "id": tmdb_item["id"],
                "title": tmdb_item["title"],
                "original_title": tmdb_item["original_title"],
                "release_year": tmdb_item["release_year"],
                "poster_url": "https://image.tmdb.org/t/p/w500/p.jpg",
                "vote_average": 8.0,
                "genre_ids": [g["id"] for g in tmdb_item["genres_raw"]],
                "content_type": content_type,
            }]

        async def fake_details(tmdb_id, content_type="movie", **kw):
            return {
                "title": tmdb_item["title"],
                "title_en": tmdb_item["title"],
                "original_title": tmdb_item["original_title"],
                "release_year": tmdb_item["release_year"],
                "poster_url": "https://image.tmdb.org/t/p/w500/p.jpg",
                "genres_raw": tmdb_item["genres_raw"],
                "original_language": tmdb_item["original_language"],
                "overview": "Test overview long enough for validation.",
            }

        monkeypatch.setattr(se.tmdb_client, "search", fake_search)
        monkeypatch.setattr(se.tmdb_client, "get_details", fake_details)
        return await se.enrich_movie_smart(raw_title=raw_title, media_type=media_type, source=source)

    # Case A: Japanese anime ingested as uzmovi series -> Anime (2), NO Animatsiya (22), Page 1
    anime_meta = asyncio.run(run_case(
        "Kimetsu",
        "series",
        "uzmovi",
        {"id": 85937, "title": "Kimetsu", "original_title": "Kimetsu", "release_year": 2019,
         "original_language": "ja", "genres_raw": [{"id": 16, "name": "Animation"}, {"id": 18, "name": "Drama"}]},
    ))
    assert 2 in anime_meta["category_ids"]
    assert 22 not in anime_meta["category_ids"]
    assert anime_meta["tmdb_genre_ids"] == [16, 18]
    assert resolve_page_ids(type("I", (), {"media_type": "series", "title": "Kimetsu"})(), anime_meta) == [1]

    # Case B: Western cartoon (Coraline) even from anitoob -> Animatsiya (22), NO Anime (2), Page 8
    cartoon_meta = asyncio.run(run_case(
        "Coraline",
        "movie",
        "anitoob",
        {"id": 14836, "title": "Coraline", "original_title": "Coraline", "release_year": 2009,
         "original_language": "en", "genres_raw": [{"id": 16, "name": "Animation"}, {"id": 10751, "name": "Family"}]},
    ))
    assert 22 in cartoon_meta["category_ids"]
    assert 2 not in cartoon_meta["category_ids"]
    assert resolve_page_ids(type("I", (), {"media_type": "movie", "title": "Coraline"})(), cartoon_meta) == [8]

    # Case C: Korean live-action series -> Doramalar (40), NO Anime/Animatsiya, Page 5
    dorama_meta = asyncio.run(run_case(
        "Bloodhounds",
        "series",
        "kinochilar",
        {"id": 127529, "title": "Bloodhounds", "original_title": "사냥개들", "release_year": 2023,
         "original_language": "ko", "genres_raw": [{"id": 18, "name": "Drama"}]},
    ))
    assert 40 in dorama_meta["category_ids"]
    assert 2 not in dorama_meta["category_ids"]
    assert 22 not in dorama_meta["category_ids"]
    assert resolve_page_ids(type("I", (), {"media_type": "series", "title": "Bloodhounds"})(), dorama_meta) == [5]
