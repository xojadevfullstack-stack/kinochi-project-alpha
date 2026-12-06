"""TDD tests for fast-paced ~25-29s Rubric TTS guard, tight pacing, compact live outro, and Image-1 consistency."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
import pytest
from PIL import Image


def _img_bytes(w: int = 320, h: int = 180) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (w, h), (40, 60, 90)).save(buf, format="JPEG")
    return buf.getvalue()


@pytest.mark.asyncio
async def test_synthesize_tts_skips_200_empty_candidates_without_keyerror():
    from scraper.smm_rubric_engine import synthesize_single_take_tts

    empty_200 = MagicMock(status_code=200)
    empty_200.json.return_value = {"candidates": [{"finishReason": "SAFETY"}]}
    ok_200 = MagicMock(status_code=200)
    ok_200.json.return_value = {
        "candidates": [{"content": {"parts": [{"inlineData": {"data": "AQIDBA=="}}]}}]
    }

    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.post.side_effect = [empty_200, ok_200]

    with (
        patch("app.core.gemini_keys.resolve_gemini_keys", return_value=["k_test"]),
        patch("app.core.gemini_keys.is_key_model_cooled_down", return_value=False),
        patch("app.core.gemini_keys.mark_key_model_cooldown"),
        patch("httpx.AsyncClient", return_value=mock_client),
    ):
        raw = await synthesize_single_take_tts("Салом.", api_key="k_test")

    assert raw == b"\x01\x02\x03\x04"


@pytest.mark.asyncio
async def test_create_rubric_smm_clip_uses_tight_gaps_and_compact_cta(tmp_path: Path):
    from scraper.smm_rubric_engine import create_rubric_smm_clip

    src = tmp_path / "movie.mp4"
    src.write_bytes(b"fake")
    out = tmp_path / "rubric_fast.mp4"
    fake_pcm = (np.ones(24000 * 4, dtype=np.int16) * 2000).tobytes()
    script_payload = {
        "headline": "VAQT TUGAMOQDA!",
        "segments": [
            "Nomzodning o'g'li yarim tunda g'oyib bo'ladi.",
            "Yetti million dollar talab qilinadi.",
            "Banklar yopiq, ota qonunni buzadi.",
            "Ortida esa katta sir bor edi.",
        ],
    }

    with (
        patch("scraper.smm_rubric_engine.probe_video_duration", return_value=2400.0),
        patch("scraper.smm_rubric_engine.generate_rubric_script_uz", new=AsyncMock(return_value=script_payload)),
        patch("scraper.smm_rubric_engine.synthesize_single_take_tts", new=AsyncMock(return_value=fake_pcm)) as mock_tts,
        patch("scraper.smm_rubric_engine.render_rubric_reels_mp4", return_value=str(out)) as mock_render,
    ):
        res = await create_rubric_smm_clip(
            video_path=str(src),
            output_path=str(out),
            rubric="tavsiya",
            title="Hayvonlar",
            year=2026,
            imdb_rating=6.8,
            movie_code="4901",
            poster_bytes=_img_bytes(200, 300),
            backdrop_bytes=_img_bytes(480, 270),
            low_ram=True,
        )

    # Option 1 single-take optimization: ALL narration + CTA generated in ONE Gemini TTS call (6x quota savings!)
    assert mock_tts.await_count == 1
    tts_text = mock_tts.call_args.args[0]
    assert "ўн" in tts_text.lower() or "қирқ" in tts_text.lower() or "тўққиз" in tts_text.lower()
    # End CTA window duration must be snappy (< 4.5s, not forced >= 4.5s wall)
    last_win_dur = mock_render.call_args.kwargs.get("windows", mock_render.call_args.args[1])[-1][1]
    assert last_win_dur < 4.5, f"Outro dragged too long: {last_win_dur}s"
    assert res["duration_sec"] < 26.0


def test_align_single_take_rubric_audio_splits_story_from_cta_cleanly(tmp_path: Path):
    import wave
    from scraper.smm_rubric_engine import align_single_take_rubric_audio

    sr = 24000
    def _tone(s):
        t = np.linspace(0, s, int(s * sr), endpoint=False)
        return (0.3 * np.sin(2 * np.pi * 440.0 * t)).astype(np.float32)
    def _sil(s):
        return np.zeros(int(s * sr), dtype=np.float32)

    # 3 spoken parts (1.5s, 1.5s, CTA 1.2s) separated by 0.22s pauses -> total ~4.64s
    pcm = np.concatenate([_tone(1.5), _sil(0.22), _tone(1.5), _sil(0.22), _tone(1.2)])
    raw_buf = (np.clip(pcm, -1.0, 1.0) * 32767.0).astype(np.int16)
    wav_in = tmp_path / "in.wav"
    with wave.open(str(wav_in), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(raw_buf.tobytes())

    out_wav = str(tmp_path / "aligned.wav")
    clauses, voice_dur, nar_end = align_single_take_rubric_audio(
        wav_in.read_bytes(),
        segments=[
            ("Birinchi keskin savol?", "Birinchi keskin savol?", True),
            ("Ikkinchi javob shu.", "Ikkinchi javob shu.", True),
            ("Kod: 48 12.", "Kod: 48 12.", False),
        ],
        out_wav=out_wav,
        tmp_dir=str(tmp_path),
    )
    assert Path(out_wav).exists()
    assert len(clauses) == 3
    assert clauses[0][1] <= clauses[1][0] + 0.05
    assert clauses[1][1] <= nar_end <= clauses[2][0] + 0.08
    assert voice_dur >= 4.0


def test_outro_png_keeps_middle_live_clear_and_excludes_boundary_subtitles(tmp_path: Path):
    from scraper.smm_rubric_engine import render_rubric_reels_mp4
    from scraper.smm_rubric_visuals import render_rubric_outro_png

    outro_p = tmp_path / "outro.png"
    render_rubric_outro_png("tavsiya", "Hayvonlar", 2026, 6.8, "4901", str(outro_p), size=(360, 640))
    rgba = Image.open(outro_p).convert("RGBA")
    # Center movie viewport around y=42% must stay mostly transparent so live scene motion shows through!
    _, _, _, mid_alpha = rgba.getpixel((180, 270))
    assert mid_alpha <= 80, f"Center video obstructed by dark outro wall: alpha={mid_alpha}"

    captured_ass = []

    def _fake_run(cmd, **kwargs):
        for tok in cmd:
            if isinstance(tok, str) and "ass='" in tok:
                ap = tok.split("ass='", 1)[1].split("'", 1)[0].replace("\\:", ":")
                if Path(ap).exists():
                    captured_ass.append(Path(ap).read_text(encoding="utf-8"))
        if "-frames:v" in cmd:
            Image.new("RGB", (32, 32), (20, 20, 20)).save(cmd[-1], format="JPEG")
        else:
            Path(cmd[-1]).write_bytes(b"mp4")
        return MagicMock(returncode=0)

    cov, hud, wav = tmp_path / "c.jpg", tmp_path / "h.png", tmp_path / "v.wav"
    for f in (cov, hud, wav):
        f.write_bytes(b"x")
    with patch("scraper.smm_rubric_engine.subprocess.run", side_effect=_fake_run):
        # Clause 2 starts at 22.17 (< 22.26 - 0.05 = 22.21!) and ends at 26.5 -> previously leaked onto outro!
        render_rubric_reels_mp4(
            video_path=str(tmp_path / "src.mp4"),
            windows=[(1.0, 3.5), (5.0, 2.5)],
            clauses=[(0.0, 22.10, 22.16, "Sir yashiringan edi."), (22.17, 26.50, 26.80, "Botimizda. Kod: 49 01.")],
            voice_wav=str(wav),
            cover_jpg=str(cov),
            hud_png=str(hud),
            outro_png=str(outro_p),
            narration_end=22.26,
            output_path=str(tmp_path / "out.mp4"),
            low_ram=True,
        )
    assert captured_ass and "YASHIRINGAN" in captured_ass[0]
    assert "49 01" not in captured_ass[0] and "BOTIMIZDA" not in captured_ass[0]


@pytest.mark.asyncio
async def test_generate_rubric_script_uz_forbids_dry_synopsis_and_uses_rubric_angle():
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
                                {
                                    "text": '{"headline": "BIR XATO QIMMATGA TUSHDI", "segments": ["Tasavvur qiling, bir kechada hamma narsadan ayrildingiz.", "Qonun taqiqlagan yo\'l endi yagona umidga aylandi.", "Har bir qadam ortida esa dahshatli badal kutardi.", "Oxirgi soniyada haqiqat hammani larzaga soladi."]}'
                                }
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
        await generate_rubric_script_uz(
            rubric="tavsiya",
            title="Metal alximik aka uka",
            year=2009,
            imdb_rating=8.7,
            description="🍿 Metal alximik aka uka seriali o'zbek tilida.",
            genres="Anime, Sarguzasht",
            api_key="k-test",
        )
        await generate_rubric_script_uz(
            rubric="bilasizmi",
            title="Metal alximik aka uka",
            year=2009,
            imdb_rating=8.7,
            description="🍿 Metal alximik aka uka seriali o'zbek tilida.",
            genres="Anime, Sarguzasht",
            api_key="k-test",
        )

    assert len(prompts_seen) == 2
    assert "TAQIQLANADI" in prompts_seen[0] and "DILEMMA" in prompts_seen[0]
    assert "seriali o'zbek tilida" not in prompts_seen[0]
    assert "FAKT" in prompts_seen[1] or "SIR" in prompts_seen[1]


def test_pick_dynamic_rubric_windows_prefers_bright_vivid_shots_over_dark_frames(tmp_path: Path):
    import cv2
    from scraper.smm_rubric_engine import pick_dynamic_rubric_windows

    mp4 = tmp_path / "dark_and_bright.mp4"
    writer = cv2.VideoWriter(str(mp4), cv2.VideoWriter_fourcc(*"mp4v"), 10, (320, 180))
    for i in range(100):  # 10.0s total
        if i < 50:
            # First half (0..5s) pitch dark
            frame = np.zeros((180, 320, 3), dtype=np.uint8)
        else:
            # Second half (5..10s) bright dynamic motion
            frame = np.full((180, 320, 3), 150, dtype=np.uint8)
            x = (i * 19) % 240
            cv2.rectangle(frame, (x, 30), (x + 60, 140), (30, 30, 230), -1)
        writer.write(frame)
    writer.release()

    wins = pick_dynamic_rubric_windows(str(mp4), start_bound=0.5, end_bound=8.0, count=2, clip_sec=1.5)
    assert len(wins) == 2
    # Must pick bright second half (>= 4.5s), NOT pitch-black 0.5..3.5s
    assert all(st >= 4.2 for st, _ in wins), f"Picked dark windows instead of vivid shots: {wins}"
