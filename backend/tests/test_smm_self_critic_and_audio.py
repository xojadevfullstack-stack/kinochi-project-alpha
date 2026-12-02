"""TDD tests for Slice 2: broadcast loudnorm audio, tight SRT climax lock, & post-render Self-Critic gate."""
from __future__ import annotations

import subprocess
from unittest.mock import AsyncMock, patch

import pytest

from scraper.smm_clipper import build_cinematic_filter_complex, resolve_ffmpeg_bin


def test_build_cinematic_filter_uses_clean_highpass_and_loudnorm_not_dynaudnorm():
    _, af = build_cinematic_filter_complex(movie_code="1213", imdb_rating=9.5, duration_sec=28.0, low_ram=True)
    assert "highpass=" in af
    assert "loudnorm=" in af
    assert "dynaudnorm" not in af


@pytest.mark.asyncio
async def test_find_viral_scene_target_anchors_tightly_near_peak_not_60s_early():
    from scraper.smm_scene_finder import find_viral_scene_target

    sample_srt = (
        "1\n00:02:00,000 --> 00:02:04,000\nIntro.\n\n"
        "2\n00:54:05,000 --> 00:54:08,000\nWhat happened?\n\n"
        "3\n00:54:14,000 --> 00:54:18,000\nRed phosphorus in the presence of moisture...\n\n"
        "4\n00:58:00,000 --> 00:58:05,000\nEnd.\n"
    )
    mock_pick = {
        "start_sec": 3245,
        "peak_sec": 3254,
        "visual_cue": "RV desert standoff",
        "hook_uz": "Zaharli gaz bilan qurolli to'qnashuv!",
    }
    with (
        patch("scraper.smm_scene_finder.fetch_imdb_id", new=AsyncMock(return_value="tt0959621")),
        patch("scraper.smm_scene_finder.fetch_stremio_srt", new=AsyncMock(return_value=sample_srt)),
        patch("scraper.smm_scene_finder._ask_gemini_scene_timecode", new=AsyncMock(return_value=mock_pick)),
    ):
        target = await find_viral_scene_target(tmdb_id=1396, title="Breaking Bad", content_type="tv", season_number=1, episode_number=1)

    assert target is not None
    # target_ratio * srt_end (3405s) must land tightly around ~3240s, NOT 3210s before dialogue starts
    anchored_sec = target["target_ratio"] * target["srt_end_sec"]
    assert anchored_sec >= 3236.0, f"Anchored too early at {anchored_sec:.1f}s (before 3245s dialogue)!"
    assert len(target.get("srt_blocks") or []) >= 2


@pytest.mark.asyncio
async def test_translate_srt_window_to_uz_maps_relative_timestamps():
    from scraper.smm_scene_finder import translate_srt_window_to_uz

    blocks = [
        (3245.5, 3247.2, "What happened?"),
        (3250.0, 3253.0, "Hey, what did you do to them?"),
        (3290.0, 3293.0, "Outside window."),
    ]
    with patch(
        "scraper.smm_scene_finder._post_scene_llm_json",
        new=AsyncMock(return_value={"lines": [{"i": 0, "uz": "Nima bo'ldi?"}, {"i": 1, "uz": "Ularga nima qildingiz?"}]}),
    ):
        phrases = await translate_srt_window_to_uz(
            blocks=blocks,
            chosen_start=3242.0,
            duration_sec=28.0,
            srt_end_sec=3405.0,
            effective_dur=3405.0,
        )
    assert len(phrases) == 2
    assert abs(phrases[0][0] - 3.5) < 0.2
    assert phrases[0][2] == "Nima bo'ldi?"
    assert phrases[1][2] == "Ularga nima qildingiz?"


@pytest.mark.asyncio
async def test_evaluate_rendered_clip_quality_rejects_boring_or_silent_and_passes_active(tmp_path):
    from scraper.smm_scene_scorer import evaluate_rendered_clip_quality

    ffmpeg = resolve_ffmpeg_bin()
    src_active = tmp_path / "active.mp4"
    src_silent = tmp_path / "silent.mp4"
    subprocess.run(
        [ffmpeg, "-y", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24:d=4", "-f", "lavfi", "-i", "sine=frequency=440:duration=4", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(src_active)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    subprocess.run(
        [ffmpeg, "-y", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24:d=4", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo:d=4", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(src_silent)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    boring_vis = AsyncMock(return_value={"is_clean": True, "vision_used": True, "excitement_score": 2, "reason": "Empty fog"})
    with patch("scraper.smm_scene_scorer.check_frames_for_ads_or_nsfw", new=boring_vis):
        res_boring = await evaluate_rendered_clip_quality(ffmpeg, str(src_active), check_vision=True)
    assert res_boring["passed"] is False

    good_vis = AsyncMock(return_value={"is_clean": True, "vision_used": True, "excitement_score": 8, "reason": "Fight climax"})
    with patch("scraper.smm_scene_scorer.check_frames_for_ads_or_nsfw", new=good_vis):
        res_silent = await evaluate_rendered_clip_quality(ffmpeg, str(src_silent), check_vision=True)
        res_ok = await evaluate_rendered_clip_quality(ffmpeg, str(src_active), check_vision=True)
    assert res_silent["passed"] is False
    assert res_ok["passed"] is True
