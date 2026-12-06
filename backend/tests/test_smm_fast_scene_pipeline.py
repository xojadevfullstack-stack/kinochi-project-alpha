"""TDD tests for fast-paced 25-30s Scene & Image-1 unified packaging."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from scraper.smm_scene_scorer import score_audio_profile


def test_score_audio_profile_rewards_continuous_energy_and_penalizes_long_dead_pauses():
    continuous = {
        "mean_db": -18.5,
        "max_db": -4.0,
        "max_silence_sec": 1.1,
        "silent_ratio": 0.04,
        "leading_silence_sec": 0.0,
    }
    dragging = {
        "mean_db": -24.0,
        "max_db": -8.0,
        "max_silence_sec": 5.5,
        "silent_ratio": 0.36,
        "leading_silence_sec": 1.8,
    }
    assert score_audio_profile(continuous) > score_audio_profile(dragging) + 20.0


@pytest.mark.asyncio
async def test_transcribe_clip_uz_subtitles_uses_whisper_and_llm_cleanup(tmp_path):
    from scraper.smm_pipeline import transcribe_clip_uz_subtitles

    raw_mp4 = tmp_path / "src.mp4"
    raw_mp4.write_bytes(b"0" * 2048)

    whisper_json = {
        "result": {
            "segments": [
                {"start": 0.2, "end": 2.4, "text": "Menge vaxt verin, iltimaz!"},
                {"start": 2.6, "end": 5.1, "text": "Bolayını qıyma qılıp jonataman!"},
                {"start": 5.2, "end": 7.0, "text": "Субтитры создавал DimaTorzok"},
            ]
        }
    }
    llm_cleaned = {
        "lines": [
            {"i": 0, "uz": "Menga vaqt bering, iltimos!"},
            {"i": 1, "uz": "Bolangni qiyma qilib jo'nataman!"},
        ]
    }

    def _fake_ffmpeg(cmd, **kwargs):
        out_audio = cmd[-1]
        with open(out_audio, "wb") as f:
            f.write(b"ID3" + b"\x00" * 2048)
        return MagicMock(returncode=0, stderr="")

    mock_resp = MagicMock(status_code=200)
    mock_resp.json.return_value = whisper_json
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.post.return_value = mock_resp

    with (
        patch.dict("os.environ", {"CLOUDFLARE_ACCOUNT_ID": "cf_acc", "CLOUDFLARE_API_TOKEN": "cf_tok"}),
        patch("scraper.smm_pipeline.subprocess.run", side_effect=_fake_ffmpeg),
        patch("httpx.AsyncClient", return_value=mock_client),
        patch("scraper.smm_scene_finder._post_scene_llm_json", new=AsyncMock(return_value=llm_cleaned)),
    ):
        phrases = await transcribe_clip_uz_subtitles(str(raw_mp4), start_sec=1488.0, duration_sec=28.0)

    assert len(phrases) == 2
    assert phrases[0][2] == "Menga vaqt bering, iltimos!"
    assert phrases[1][2] == "Bolangni qiyma qilib jo'nataman!"
    assert all("DimaTorzok" not in p[2] for p in phrases)


@pytest.mark.asyncio
async def test_create_smart_smm_clip_enforces_fast_duration_and_image1_hud(tmp_path):
    from scraper.smm_pipeline import create_smart_smm_clip

    out_path = str(tmp_path / "fast_scene.mp4")

    async def fake_download(client, msg, dest_path, target_ratio=0.35, chunk_mb=None):
        with open(dest_path, "wb") as f:
            f.write(b"raw")
        return dest_path, 2600.0

    mock_hint = {
        "peak_sec": 1510.0,
        "srt_end_sec": 2600.0,
        "target_ratio": 0.57,
        "backup_ratio": 0.35,
        "visual_cue": "panic phone call",
        "hook_uz": "Tunda banklar yopiq, vaqt tugadi!",
        "yt_title_uz": "7 mln tovon talabi!",
        "is_heuristic": False,
        "srt_blocks": [],
    }
    mock_score = {
        "start_sec": 1488.0,
        "score": 92.0,
        "mean_volume_db": -22.0,
        "has_ad_banner": False,
        "blur_boxes": [{"x": 0.84, "y": 0.88, "w": 0.16, "h": 0.12, "kind": "watermark"}],
        "ig_recommendable": True,
        "reason": "Tense panic call",
    }

    captured_render_kwargs = {}

    def fake_render(**kwargs):
        captured_render_kwargs.update(kwargs)
        with open(kwargs["output_path"], "wb") as f:
            f.write(b"mp4")
        return kwargs["output_path"]

    with (
        patch("scraper.smm_pipeline.find_viral_scene_target", new=AsyncMock(return_value=mock_hint)),
        patch("scraper.smm_pipeline.download_sparse_clip_source", side_effect=fake_download),
        patch("scraper.smm_pipeline.select_best_scene_start", new=AsyncMock(return_value=mock_score)),
        patch("scraper.smm_pipeline.transcribe_clip_uz_subtitles", new=AsyncMock(return_value=[(1.0, 3.0, "Menga vaqt bering!")])),
        patch("scraper.smm_pipeline.evaluate_rendered_clip_quality", new=AsyncMock(return_value={"passed": True})),
        patch("scraper.smm_pipeline.render_vertical_clip", side_effect=fake_render),
    ):
        meta = await create_smart_smm_clip(
            client=MagicMock(),
            storage_msg=MagicMock(),
            output_path=out_path,
            movie_code="4901",
            imdb_rating=6.8,
            duration_sec=45.0,
            original_title="Hayvonlar",
            year=2026,
            tmdb_id=1236045,
        )

    assert meta["duration_sec"] <= 32.0, f"Auto scene duration too slow: {meta['duration_sec']}s"
    assert captured_render_kwargs.get("wide_framing") is True
    assert captured_render_kwargs.get("hud_image_path")
    assert captured_render_kwargs.get("title") == "Hayvonlar"
    assert captured_render_kwargs.get("year") == 2026


def test_render_scene_hud_png_matches_image2_hook_style(tmp_path):
    from PIL import Image
    from scraper.smm_clipper import render_scene_hud_png

    hud = tmp_path / "scene_hud.png"
    out = render_scene_hud_png(
        title="Hayvonlar",
        year=2026,
        imdb_rating=6.8,
        movie_code="4901",
        bot_username="@MediaPlusOfficialBot",
        out_path=str(hud),
        hook_text="7 MLN TOVON PULI UCHUN VAQT TUGADI",
        size=(720, 1280),
    )
    im = Image.open(out).convert("RGBA")
    assert im.size == (720, 1280)
    # Center viewport must stay transparent so live video plays unobstructed!
    assert im.getpixel((360, 600))[3] == 0
