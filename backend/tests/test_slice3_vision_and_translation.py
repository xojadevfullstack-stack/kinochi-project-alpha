from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
import re
import pytest

from scraper.autopilot_vision_gate import verify_autopilot_media_vision
import scraper.smart_enricher as se_mod
from scraper.smart_enricher import clean_synopsis_text, score_tmdb_candidate
from app.infrastructure.external.translator import TranslatorService


@pytest.mark.asyncio
async def test_vision_gate_allows_spacing_and_known_aliases_and_generic_anime():
    storage_msg = SimpleNamespace(id=101, media=object(), file=SimpleNamespace(name="ep1.mp4"))
    verifier = SimpleNamespace(
        extract_frames_from_message=AsyncMock(return_value=["frame_b64_1"]),
        verify_content=AsyncMock(),
    )

    # 1. Spacing difference: "Dan Da Dan" vs "Dandadan"
    verifier.verify_content.return_value = {
        "is_match": False,
        "confidence": "HIGH",
        "detected_title": "Dandadan",
        "reason": "Anime spacing variant",
    }
    ok, err = await verify_autopilot_media_vision(
        client=AsyncMock(),
        verifier=verifier,
        storage_msg=storage_msg,
        title="Dan Da Dan",
        kind="series",
        season_number=1,
        episode_number=1,
    )
    assert ok is True, f"Spacing variant Dandadan rejected: {err}"

    # 2. Uzbek title vs English/ANIME_TITLE_MAP alias: "Terror sadosi" vs "Terror in Resonance"
    verifier.verify_content.return_value = {
        "is_match": False,
        "confidence": "HIGH",
        "detected_title": "Terror in Resonance",
        "reason": "English title used instead of Uzbek",
    }
    ok2, err2 = await verify_autopilot_media_vision(
        client=AsyncMock(),
        verifier=verifier,
        storage_msg=storage_msg,
        title="Terror sadosi",
        kind="series",
        season_number=1,
        episode_number=1,
    )
    assert ok2 is True, f"Known alias Terror in Resonance rejected: {err2}"

    # 3. Generic anime label
    verifier.verify_content.return_value = {
        "is_match": False,
        "confidence": "HIGH",
        "detected_title": "Generic Anime Scene",
        "reason": "Could not identify specific anime",
    }
    ok3, err3 = await verify_autopilot_media_vision(
        client=AsyncMock(),
        verifier=verifier,
        storage_msg=storage_msg,
        title="Vinland Saga",
        kind="series",
        season_number=1,
        episode_number=1,
    )
    assert ok3 is True, f"Generic anime label rejected: {err3}"

    # 4. True mismatch STILL rejects
    verifier.verify_content.return_value = {
        "is_match": False,
        "confidence": "HIGH",
        "detected_title": "Attack on Titan",
        "reason": "Completely different anime",
    }
    ok4, err4 = await verify_autopilot_media_vision(
        client=AsyncMock(),
        verifier=verifier,
        storage_msg=storage_msg,
        title="Terror sadosi",
        kind="series",
        season_number=1,
        episode_number=1,
    )
    assert ok4 is False
    assert "Attack on Titan" in err4


def test_clean_synopsis_text_preserves_uzbek_tail_past_stray_cyrillic():
    text = (
        "2029 yilda ota-onasini avtohalokatda yo'qotgan yetti yashar Akira "
        "professor Kazuya Omagi (Акира) tomonidan qutqariladi va yangi dunyoda yashab ketadi."
    )
    cleaned = clean_synopsis_text(text)
    assert "yashab ketadi" in cleaned, f"Synopsis truncated prematurely: {cleaned!r}"
    assert not re.search(r"[А-Яа-яЁё]{3,}", cleaned), f"Cyrillic leaked: {cleaned!r}"


@pytest.mark.asyncio
async def test_translator_splits_long_text_in_free_fallback_when_gemini_throttled():
    svc = TranslatorService()
    long_text = (
        "First English sentence explaining the hero's journey across distant lands in great detail. " * 6
    ).strip()
    assert len(long_text) > 450

    async def _fake_get(url, params=None, **kwargs):
        q = (params or {}).get("q") or ""
        if "mymemory" in str(url):
            assert len(q) <= 450, f"MyMemory called with oversized query ({len(q)} chars)"
            return SimpleNamespace(
                status_code=200,
                json=lambda: {"responseData": {"translatedText": f"[UZ] {q[:30]}"}},
            )
        return SimpleNamespace(status_code=429, json=lambda: {})

    async def _fake_post(url, *args, **kwargs):
        return SimpleNamespace(status_code=429, text="rate_limited", json=lambda: {})

    with patch("app.core.gemini_keys.resolve_gemini_keys", return_value=[]), \
         patch("httpx.AsyncClient.post", side_effect=_fake_post), \
         patch("httpx.AsyncClient.get", side_effect=_fake_get):
        res, ok = await svc.translate_to_uzbek(long_text)

    assert ok is True
    assert "[UZ]" in res


@pytest.mark.asyncio
async def test_enrich_movie_smart_never_persists_untranslated_russian_description():
    fake_details = {
        "tmdb_id": 55501,
        "title": "Test Film",
        "original_title": "Test Film",
        "release_year": 2024,
        "overview": "Это длинное русское описание фильма которое переводчик не смог перевести целиком на узбекский.",
        "overview_en": None,
        "poster_url": "https://img.example/poster.jpg",
        "genres": ["Drama"],
        "runtime": 95,
    }
    mock_tmdb = SimpleNamespace(
        enabled=True,
        search=AsyncMock(return_value=[{"id": 55501, "title": "Test Film", "release_year": 2024, "content_type": "movie", "poster_url": "https://img.example/poster.jpg"}]),
        get_details=AsyncMock(return_value=fake_details),
    )

    async def _fail_ru(text, *args, **kwargs):
        if re.search(r"[А-Яа-яЁё]{4,}", text or ""):
            return (text, False)
        return ("Filmning o'zbekcha tavsifi.", True)

    with patch.object(se_mod, "tmdb_client", mock_tmdb), \
         patch.object(se_mod, "gemini_identify_movie", new=AsyncMock(return_value=None)), \
         patch.object(se_mod.translator_service, "translate_title_to_uzbek", new=AsyncMock(return_value=("Test Film", True))), \
         patch.object(se_mod.translator_service, "translate_to_uzbek", new=AsyncMock(side_effect=_fail_ru)):
        res = await se_mod.enrich_movie_smart(
            raw_title="Test Film",
            year=2024,
            media_type="movie",
        )

    assert res.get("tmdb_id") == 55501
    desc = res.get("description") or ""
    assert not re.search(r"[А-Яа-яЁё]{4,}", desc), f"Untranslated Russian leaked into description: {desc!r}"


def test_score_tmdb_candidate_penalizes_short_film_runtime_mismatch():
    short_cand = {"title": "Rebus", "release_year": 2024, "content_type": "movie", "runtime": 12, "poster_url": "x"}
    feature_cand = {"title": "Rebus", "release_year": 2024, "content_type": "movie", "runtime": 98, "poster_url": "x"}
    s_short = score_tmdb_candidate(short_cand, query="Rebus", target_year=2024, media_type="movie", target_duration_sec=5400)
    s_feat = score_tmdb_candidate(feature_cand, query="Rebus", target_year=2024, media_type="movie", target_duration_sec=5400)
    assert s_short < s_feat - 50.0
