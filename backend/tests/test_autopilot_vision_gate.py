import pytest
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scraper"))

from scraper.autopilot_vision_gate import (
    should_trigger_vision_check,
    detect_filename_episode_anomaly,
)

def test_detect_filename_episode_anomaly():
    # Anomaly cases
    assert detect_filename_episode_anomaly("mob psixo(1s) 6.mp4", expected_season=1, expected_episode=1) is not None
    assert detect_filename_episode_anomaly("ARRA-ODAM {6-qism}.mp4", expected_season=1, expected_episode=1) is not None
    assert detect_filename_episode_anomaly("ko'k zindon {5-qism}.mp4", expected_season=1, expected_episode=1) is not None
    assert detect_filename_episode_anomaly("Кибер 6 Тг(1).mp4", expected_season=1, expected_episode=1) is not None
    assert detect_filename_episode_anomaly("6.mp4", expected_season=1, expected_episode=1) is not None

    # Clean matching cases
    assert detect_filename_episode_anomaly("mob psixo(1s) 1.mp4", expected_season=1, expected_episode=1) is None
    assert detect_filename_episode_anomaly("Naruto 01.mp4", expected_season=1, expected_episode=1) is None
    assert detect_filename_episode_anomaly("Titanlar_hujumi_S01E01.mp4", expected_season=1, expected_episode=1) is None
    assert detect_filename_episode_anomaly("Animedia.mp4", expected_season=1, expected_episode=1) is None


def test_detect_filename_episode_anomaly_avoids_false_positives_and_catches_real_shifts():
    # False positives fixed: Title_season_episode_res, duplicate (1) copy tag, 1920x1080 resolution
    assert detect_filename_episode_anomaly("Yigitlar_1_2_1080.mp4", expected_season=1, expected_episode=2) is None
    assert detect_filename_episode_anomaly("115(1).mp4", expected_season=1, expected_episode=115) is None
    assert detect_filename_episode_anomaly("Hunter22(1).mp4", expected_season=1, expected_episode=22) is None
    assert detect_filename_episode_anomaly("100-Finsh(2).mp4", expected_season=1, expected_episode=100) is None
    assert (
        detect_filename_episode_anomaly(
            "Arifureta_Shokugyou_de_Sekai_Saikyou_S2_12_END_1920x1080_HEVC2_AAC.mp4",
            expected_season=2,
            expected_episode=12,
        )
        is None
    )

    # Real shifts MUST still be flagged
    assert detect_filename_episode_anomaly("Yigitlar_4_8_1080.mp4", expected_season=4, expected_episode=7) is not None
    assert detect_filename_episode_anomaly("One Piece [15+] (2).mp4", expected_season=1, expected_episode=34) is not None
    assert detect_filename_episode_anomaly("@tarjima_anime(6).mp4", expected_season=1, expected_episode=1) is not None

def test_should_trigger_vision_check():
    # Universal Vision Gate triggers for 100% of all media items
    assert should_trigger_vision_check("movie", {"title": "Oppenheimer"}) is True
    assert should_trigger_vision_check("episode", {"season_number": 1, "episode_number": 1}) is True
    assert should_trigger_vision_check("episode", {"season_number": 1, "episode_number": 2, "filename": "Oshi_no_ko_02.mp4"}) is True
    assert should_trigger_vision_check("episode", {"season_number": 2, "episode_number": 12}) is True

@pytest.mark.asyncio
async def test_verify_autopilot_media_vision_clean_match():
    from unittest.mock import AsyncMock, MagicMock
    from scraper.autopilot_vision_gate import verify_autopilot_media_vision

    mock_client = MagicMock()
    mock_verifier = MagicMock()
    mock_verifier.extract_frames_from_message = AsyncMock(return_value=["dummy_b64"])
    mock_verifier.verify_content = AsyncMock(return_value={
        "is_match": True,
        "confidence": "HIGH",
        "detected_title": "Oshi no Ko",
        "detected_season": 1,
        "detected_episode": 2,
        "reason": "Ai Hoshino and twins confirmed"
    })
    mock_msg = MagicMock()
    mock_msg.media = MagicMock()

    ok, err = await verify_autopilot_media_vision(
        client=mock_client,
        verifier=mock_verifier,
        storage_msg=mock_msg,
        title="Oshi no Ko",
        kind="series",
        season_number=1,
        episode_number=2
    )
    assert ok is True
    assert err is None

@pytest.mark.asyncio
async def test_verify_autopilot_media_vision_mismatch_rejected():
    from unittest.mock import AsyncMock, MagicMock
    from scraper.autopilot_vision_gate import verify_autopilot_media_vision

    mock_client = MagicMock()
    mock_verifier = MagicMock()
    mock_verifier.extract_frames_from_message = AsyncMock(return_value=["dummy_b64"])
    mock_verifier.verify_content = AsyncMock(return_value={
        "is_match": False,
        "confidence": "HIGH",
        "detected_title": "Kakegurui",
        "detected_season": None,
        "detected_episode": None,
        "reason": "Shows opening theme of Kakegurui by Chanmina"
    })
    mock_msg = MagicMock()
    mock_msg.media = MagicMock()

    ok, err = await verify_autopilot_media_vision(
        client=mock_client,
        verifier=mock_verifier,
        storage_msg=mock_msg,
        title="Oshi no Ko",
        kind="series",
        season_number=1,
        episode_number=1
    )
    assert ok is False
    assert "Vision Mismatch" in err
    assert "Kakegurui" in err


def test_is_split_part_video_message():
    from unittest.mock import MagicMock
    from scraper.telethon_moderator_pipeline import is_split_part_video_message

    m_part0 = MagicMock()
    m_part0.file.name = "video_16360_1080_1792014572_part000.mp4"
    assert is_split_part_video_message(m_part0) is True

    m_part1 = MagicMock()
    m_part1.file.name = "video_16360_1080_1792014572_part001.mp4"
    assert is_split_part_video_message(m_part1) is True

    m_whole = MagicMock()
    m_whole.file.name = "video_16360_720_1792014387.mp4"
    assert is_split_part_video_message(m_whole) is False


def test_parse_vision_response_handles_truncated_json():
    from scraper.video_verifier import parse_vision_response

    truncated = '```json\n{\n  "is_match": false,\n  "confidence": "HIGH",\n  "detected_title": "Demon Slayer: Kimetsu no Yaiba",\n  "detected_season": 1,\n  "detected_episode": 1,\n  "reason": "The frames show Tanjiro'
    res = parse_vision_response(truncated)
    assert res["confidence"] == "HIGH"
    assert res["detected_title"] == "Demon Slayer: Kimetsu no Yaiba"
    assert res["is_match"] is False


@pytest.mark.asyncio
async def test_verify_autopilot_media_vision_ignores_unknown_or_studio_intro_false_positive():
    """When Gemini Vision only sees studio intros, watermarks, or 'Unknown' cast credits, it must NOT reject the movie."""
    from unittest.mock import AsyncMock, MagicMock
    from scraper.autopilot_vision_gate import verify_autopilot_media_vision

    mock_client = MagicMock()
    mock_verifier = MagicMock()
    mock_verifier.extract_frames_from_message = AsyncMock(return_value=["dummy_b64"])

    for non_specific_title in ["Unknown", "Unknown studio intro / watermark", "N/A", "None", "Kinochilar watermark"]:
        mock_verifier.verify_content = AsyncMock(return_value={
            "is_match": False,
            "confidence": "HIGH",
            "detected_title": non_specific_title,
            "detected_season": None,
            "detected_episode": None,
            "reason": "The frames only show a generic studio or website logo animation."
        })
        mock_msg = MagicMock()
        mock_msg.media = MagicMock()

        ok, err = await verify_autopilot_media_vision(
            client=mock_client,
            verifier=mock_verifier,
            storage_msg=mock_msg,
            title="Mutlaq hokimiyat",
            kind="movie"
        )
        assert ok is True, f"Expected graceful pass for non-specific detected_title='{non_specific_title}', got err={err}"
        assert err is None


def test_score_tmdb_candidate_Rejects_1999_movie_for_2023_series_and_matches_ru_title():
    from scraper.smart_enricher import score_tmdb_candidate

    # 1. 1999 movie 'Bloodhounds, Inc.' should NOT match 2023 Korean series 'Ovchi itlari' (Охотничьи псы / 사냥개들)
    bad_movie_1999 = {
        "id": 312502,
        "title": "Bloodhounds, Inc.",
        "original_title": "Bloodhounds, Inc.",
        "release_year": 1999,
        "poster_url": "https://image.tmdb.org/t/p/w500/bad.jpg",
        "content_type": "movie",
        "vote_average": 8.0,
    }
    good_series_2023 = {
        "id": 154825,
        "title": "Охотничьи псы",
        "original_title": "사냥개들",
        "release_year": 2023,
        "poster_url": "https://image.tmdb.org/t/p/w500/good.jpg",
        "content_type": "series",
        "vote_average": 8.3,
    }

    s_bad = score_tmdb_candidate(
        candidate=bad_movie_1999,
        query="Bloodhounds",
        target_year=2023,
        expected_original_title="사냥개들",
        expected_en_title="Bloodhounds",
        expected_ru_title="Охотничьи псы",
        media_type="series",
    )
    s_good = score_tmdb_candidate(
        candidate=good_series_2023,
        query="Bloodhounds",
        target_year=2023,
        expected_original_title="사냥개들",
        expected_en_title="Bloodhounds",
        expected_ru_title="Охотничьи псы",
        media_type="series",
    )
    assert s_good > 80.0
    assert s_good > s_bad
    assert s_bad < 50.0


@pytest.mark.asyncio
async def test_enrich_movie_smart_accepts_vision_gate_parameter():
    from unittest.mock import AsyncMock, patch
    from scraper.smart_enricher import enrich_movie_smart

    fake_tmdb_results = [
        {
            "id": 154825,
            "tmdb_id": 154825,
            "content_type": "series",
            "title": "Охотничьи псы",
            "original_title": "사냥개들",
            "release_year": 2023,
            "poster_url": "https://image.tmdb.org/t/p/w500/good.jpg",
            "overview": "Ikki yosh bokschi sudxo'rlarga qarshi kurashadi.",
            "vote_average": 8.3,
            "adult": False,
            "genre_ids": [10759, 18, 80],
        }
    ]
    fake_details = {
        "tmdb_id": 154825,
        "content_type": "tv",
        "title": "Охотничьи псы",
        "original_title": "사냥개들",
        "release_year": 2023,
        "poster_url": "https://image.tmdb.org/t/p/w500/good.jpg",
        "overview": "Ikki yosh bokschi sudxo'rlarga qarshi kurashadi.",
        "vote_average": 8.3,
        "tmdb_rating": 8.3,
        "imdb_rating": 8.1,
        "adult": False,
        "genres_raw": [{"id": 10759, "name": "Action & Adventure"}],
    }

    with patch("scraper.smart_enricher.gemini_identify_movie", new=AsyncMock(return_value=None)), \
         patch("scraper.smart_enricher.tmdb_client.search", new=AsyncMock(return_value=fake_tmdb_results)), \
         patch("scraper.smart_enricher.tmdb_client.get_details", new=AsyncMock(return_value=fake_details)), \
         patch("scraper.smart_enricher.get_all_categories_map", new=AsyncMock(return_value={})):
        meta = await enrich_movie_smart(
            raw_title="Ovchi itlari",
            media_type="series",
            vision_gate={
                "detected_title": "Bloodhounds",
                "detected_original_title": "사냥개들",
                "detected_ru_title": "Охотничьи псы",
                "detected_year": 2023,
                "confidence": "HIGH",
            },
        )
        assert meta["tmdb_id"] == 154825
        assert meta["release_year"] == 2023
        assert meta["poster_url"] == "https://image.tmdb.org/t/p/w500/good.jpg"


def test_process_manager_updates_progress_on_episode_lines():
    from scraper.process_manager import ProcessManager

    pm = ProcessManager()
    pm._set_progress(0, 15)
    pm._parse_line("  📺 [1-mavsum] 9-qism yuklanmoqda (Qism: 9/15, yuklangan: 8)...")
    assert pm.progress["current"] == 8
    assert pm.progress["total"] == 15
    assert pm.progress["percentage"] > 50.0

    pm._parse_line("  ✅ [1-mavsum] 9-qism saqlandi va ulandi (9/15)")
    assert pm.progress["current"] == 9
    assert pm.progress["total"] == 15
    assert pm.progress["percentage"] == 60.0


def test_detect_text_episode_anomaly_catches_prefix_ranges_and_caption():
    from scraper.autopilot_vision_gate import detect_filename_episode_anomaly, detect_text_episode_anomaly

    # Prefix formats across Telegram/site scrapers
    assert detect_filename_episode_anomaly("Qism 75.mp4", expected_season=1, expected_episode=18) is not None
    assert detect_filename_episode_anomaly("Episode 18.mp4", expected_season=1, expected_episode=17) is not None
    assert detect_filename_episode_anomaly("Ep06.mp4", expected_season=1, expected_episode=1) is not None
    assert detect_filename_episode_anomaly("Episode 18 1080p.mp4", expected_season=1, expected_episode=18) is None
    assert detect_filename_episode_anomaly("Black_Clover_75_720p_x265.mp4", expected_season=1, expected_episode=75) is None

    # Multi-episode combined packs must not pass as single episode
    assert detect_filename_episode_anomaly("Qora klever 17-18 qism.mp4", expected_season=1, expected_episode=17) is not None
    assert detect_filename_episode_anomaly("1-2 ep.mp4", expected_season=1, expected_episode=1) is not None

    # Caption mismatch caught even when filename is generic
    assert detect_text_episode_anomaly("video.mp4", "Qora klever 75-qism", expected_season=1, expected_episode=18) is not None
    assert detect_text_episode_anomaly("video.mp4", "Qora klever 18-qism", expected_season=1, expected_episode=18) is None


@pytest.mark.asyncio
async def test_verify_autopilot_media_vision_rejects_ep_mismatch_even_when_title_unknown():
    from unittest.mock import AsyncMock, MagicMock
    from scraper.autopilot_vision_gate import verify_autopilot_media_vision

    mock_client = MagicMock()
    mock_verifier = MagicMock()
    mock_verifier.extract_frames_from_message = AsyncMock(return_value=["dummy_b64"])
    mock_verifier.verify_content = AsyncMock(return_value={
        "is_match": True,
        "confidence": "HIGH",
        "detected_title": "Unknown",
        "detected_season": 1,
        "detected_episode": 75,
        "reason": "Episode 75 title card visible",
    })
    mock_msg = MagicMock()
    mock_msg.media = MagicMock()

    ok, err = await verify_autopilot_media_vision(
        client=mock_client,
        verifier=mock_verifier,
        storage_msg=mock_msg,
        title="Qora klever",
        kind="series",
        season_number=1,
        episode_number=18,
    )
    assert ok is False
    assert err and "Vision Episode Mismatch" in err


def test_detect_duplicate_episode_signature_blocks_same_mp4_for_two_episodes():
    from scraper.autopilot_vision_gate import detect_duplicate_episode_signature

    seen: dict = {}
    assert detect_duplicate_episode_signature(seen, file_size=250_000_000, duration=1420, episode_number=17) is None
    # Same file size + duration for same episode (retry) is allowed
    assert detect_duplicate_episode_signature(seen, file_size=250_000_000, duration=1420, episode_number=17) is None
    # Same MP4 assigned to Episode 18 must be flagged
    dup_err = detect_duplicate_episode_signature(seen, file_size=250_000_000, duration=1420, episode_number=18)
    assert dup_err is not None and "17" in dup_err






