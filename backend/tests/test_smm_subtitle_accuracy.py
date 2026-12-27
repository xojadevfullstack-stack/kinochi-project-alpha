"""TDD regression tests for SMM scene & rubric subtitle accuracy and sync."""
from __future__ import annotations

import json
import wave
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
import pytest


def test_is_hallucinated_subtitle_filters_persian_thanks_and_sfx():
    from scraper.smm_clipper import is_hallucinated_subtitle

    assert is_hallucinated_subtitle("ی ق س و م") is True
    assert is_hallucinated_subtitle("موسیقی") is True
    assert is_hallucinated_subtitle("TOMOSHA QILGANINGIZ UCHUN RAHMAT.") is True
    assert is_hallucinated_subtitle("Спасибо за просмотр!") is True
    assert is_hallucinated_subtitle("Thank you for watching") is True
    assert is_hallucinated_subtitle("Subtitr yaratuvchi DimaTorzok") is True
    assert is_hallucinated_subtitle("FU!") is True
    assert is_hallucinated_subtitle("...") is True

    assert is_hallucinated_subtitle("Oyi.") is False
    assert is_hallucinated_subtitle("Yo'q, xudo, nima qilyapsiz?") is False
    assert is_hallucinated_subtitle("Lekin uning bitta sharti bor.") is False
    assert is_hallucinated_subtitle("Qochishga hojat yo'q.") is False


def test_build_scene_uz_ass_drops_hallucinations_and_splits_long_lines_without_truncation(tmp_path: Path):
    from scraper.smm_clipper import build_scene_uz_ass

    ass_out = tmp_path / "long_and_clean.ass"
    long_line = "Unda Yerlan Sakinovich, agar o'zingiz istayotgan ekansiz, nega endi yo'q?"
    build_scene_uz_ass(
        context_hook="",
        dialog_phrases=[
            (1.0, 2.5, "ی ق س و م"),
            (3.0, 4.5, "TOMOSHA QILGANINGIZ UCHUN RAHMAT."),
            (5.0, 10.0, long_line),
        ],
        clip_dur=28.0,
        out_ass=str(ass_out),
        cover_offset=0.12,
        pts_scale=1.0,
    )
    txt = ass_out.read_text(encoding="utf-8")
    assert "ی ق س و م" not in txt
    assert "TOMOSHA QILGANINGIZ" not in txt
    # Full ending word must NOT be silently truncated by [:2]
    assert "YO'Q?" in txt
    assert "YERLAN" in txt
    assert txt.count("SceneSub") >= 3  # style line + >= 2 sequential chunks


def test_build_cinematic_filter_complex_resamples_audio_to_48khz():
    from scraper.smm_clipper import build_cinematic_filter_complex

    _, af = build_cinematic_filter_complex(movie_code="CD38HK", copyright_shield=True, low_ram=True)
    assert "aresample=48000" in af
    assert "atempo=1.02" in af


@pytest.mark.asyncio
async def test_transcribe_clip_uz_subtitles_prefers_gemini_audio_over_cf_whisper(tmp_path: Path):
    from scraper.smm_pipeline import transcribe_clip_uz_subtitles

    raw_mp4 = tmp_path / "firibgarlar.mp4"
    raw_mp4.write_bytes(b"0" * 4096)

    def _fake_ffmpeg(cmd, **kwargs):
        out_p = cmd[-1]
        Path(out_p).write_bytes(b"RIFF" + b"\x00" * 2048)
        return MagicMock(returncode=0, stderr="")

    gemini_resp = MagicMock(status_code=200)
    gemini_resp.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": json.dumps(
                                [
                                    {"start": 0.0, "end": 1.2, "text": "Lekin uning bitta sharti bor."},
                                    {"start": 5.4, "end": 5.9, "text": "ی ق س و م"},
                                    {"start": 6.3, "end": 7.6, "text": "Bu meni o'g'lim Ulon."},
                                ]
                            )
                        }
                    ]
                }
            }
        ]
    }
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.post.return_value = gemini_resp

    mock_whisper = AsyncMock(return_value=[(21.0, 22.0, "TOMOSHA QILGANINGIZ UCHUN RAHMAT.")])
    with (
        patch("app.core.gemini_keys.resolve_gemini_keys", return_value=["AIzaTestKey"]),
        patch("app.core.gemini_keys.is_key_model_cooled_down", return_value=False),
        patch("scraper.smm_pipeline.subprocess.run", side_effect=_fake_ffmpeg),
        patch("httpx.AsyncClient", return_value=mock_client),
        patch("scraper.smm_pipeline._transcribe_whisper_cf_uz", new=mock_whisper),
    ):
        phrases = await transcribe_clip_uz_subtitles(str(raw_mp4), start_sec=2867.15, duration_sec=28.0)

    mock_whisper.assert_not_awaited()
    assert [p[2] for p in phrases] == ["Lekin uning bitta sharti bor.", "Bu meni o'g'lim Ulon."]


@pytest.mark.asyncio
async def test_whisper_fallback_never_returns_raw_uncleaned_gibberish(tmp_path: Path):
    from scraper.smm_pipeline import _transcribe_whisper_cf_uz

    raw_mp4 = tmp_path / "avgust.mp4"
    raw_mp4.write_bytes(b"0" * 4096)

    def _fake_ffmpeg(cmd, **kwargs):
        Path(cmd[-1]).write_bytes(b"ID3" + b"\x00" * 2048)
        return MagicMock(returncode=0, stderr="")

    whisper_resp = MagicMock(status_code=200)
    whisper_resp.json.return_value = {
        "result": {"segments": [{"start": 20.0, "end": 22.0, "text": "PYM JBZ"}]}
    }
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.post.return_value = whisper_resp

    with (
        patch.dict("os.environ", {"CLOUDFLARE_ACCOUNT_ID": "acc", "CLOUDFLARE_API_TOKEN": "tok"}),
        patch("scraper.smm_pipeline.subprocess.run", side_effect=_fake_ffmpeg),
        patch("httpx.AsyncClient", return_value=mock_client),
        patch("scraper.smm_scene_finder._post_scene_llm_json", new=AsyncMock(return_value=None)),
    ):
        out = await _transcribe_whisper_cf_uz("ffmpeg", str(raw_mp4), 0.0, 28.0)

    assert out == []


def test_align_single_take_rubric_audio_uses_spoken_length_on_no_gap_fallback(tmp_path: Path):
    from scraper.smm_rubric_engine import align_single_take_rubric_audio

    sr = 24000
    # Continuous 10.0s voice with NO silence gaps -> triggers proportional fallback
    t = np.linspace(0, 10.0, sr * 10, endpoint=False)
    pcm = (0.25 * np.sin(2 * np.pi * 220.0 * t)).astype(np.float32)
    raw = (pcm * 32767.0).astype(np.int16)
    wav_in = tmp_path / "cont.wav"
    with wave.open(str(wav_in), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(raw.tobytes())

    cta_spoken = "To'liq film botimizda. Kod: ellik uch, nol olti."
    clauses, voice_dur, nar_end = align_single_take_rubric_audio(
        wav_in.read_bytes(),
        segments=[
            ("Birinchi gap qirq belgi atrofida boladi.", "Birinchi gap qirq belgi atrofida boladi.", True),
            (cta_spoken, "Kod: 53 06.", False),
        ],
        out_wav=str(tmp_path / "out.wav"),
        tmp_dir=str(tmp_path),
    )
    assert len(clauses) == 2
    assert clauses[1][3] == "Kod: 53 06."
    # Spoken CTA (48 chars) vs story (40 chars) -> story must end ~4.5s, NOT ~7.8s!
    assert 3.8 <= nar_end <= 5.5, f"nar_end drifted due to display CTA length: {nar_end}s (voice={voice_dur}s)"


@pytest.mark.asyncio
async def test_generate_rubric_script_uz_instructs_digits_not_spelled_numbers():
    from scraper.smm_rubric_engine import generate_rubric_script_uz

    prompts_seen = []

    async def fake_post(self, url, json=None, **kwargs):
        txt = ((json or {}).get("contents") or [{}])[0].get("parts", [{}])[0].get("text", "")
        prompts_seen.append(txt)
        return MagicMock(
            status_code=200,
            json=lambda: {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": '{"headline": "TEST", "segments": ["7.6 reyting bejiz berilmadi."]}'}
                            ]
                        }
                    }
                ]
            },
        )

    with (
        patch("app.core.gemini_keys.resolve_gemini_keys", return_value=["k-test"]),
        patch("app.core.gemini_keys.is_key_model_cooled_down", return_value=False),
        patch("httpx.AsyncClient.post", new=fake_post),
    ):
        await generate_rubric_script_uz("yangiliklar", "Avatar", 2025, 7.6, "Desc", "Action", api_key="k-test")

    assert prompts_seen and "raqam bilan" in prompts_seen[0].lower()
