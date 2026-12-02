"""TDD tests for Slice 1: zero-drift per-sentence rubric TTS sync, Gemma 4 script fallback, & yangiliklar quality."""
from __future__ import annotations

import os
import wave
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import httpx
import numpy as np
import pytest

from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.translation import MovieTranslationModel


def _tone_pcm_bytes(lead_sil_s: float, tone_s: float, tail_sil_s: float, sr: int = 24000) -> bytes:
    lead = np.zeros(int(lead_sil_s * sr), dtype=np.float32)
    t = np.linspace(0, tone_s, int(tone_s * sr), endpoint=False)
    tone = (0.35 * np.sin(2 * np.pi * 440.0 * t)).astype(np.float32)
    tail = np.zeros(int(tail_sil_s * sr), dtype=np.float32)
    full = np.concatenate([lead, tone, tail])
    return (np.clip(full, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()


def test_concat_tts_segments_exact_eliminates_pause_drift(tmp_path):
    from scraper.smm_rubric_engine import concat_tts_segments_exact

    seg1 = _tone_pcm_bytes(0.45, 1.00, 0.50)
    seg2 = _tone_pcm_bytes(0.40, 1.50, 0.45)
    cta = _tone_pcm_bytes(0.30, 1.20, 0.40)

    out_wav = str(tmp_path / "joined.wav")
    clauses, total_dur, narration_end = concat_tts_segments_exact(
        segments=[(seg1, "Birinchi gap.", True), (seg2, "Ikkinchi gap.", True), (cta, "Kod: 10 12.", False)],
        out_wav=out_wav,
        tmp_dir=str(tmp_path),
        gap_sec=0.15,
    )
    assert os.path.exists(out_wav)
    with wave.open(out_wav, "rb") as w:
        real_dur = w.getnframes() / float(w.getframerate())
    assert abs(total_dur - real_dur) < 0.05
    # Trimmed speech ~1.0 + 0.15 + ~1.5 + 0.15 + ~1.2 ~= 4.00s (not 5.8s with un-trimmed silences!)
    assert 3.8 <= total_dur <= 4.3
    assert len(clauses) == 3
    assert abs(clauses[0][0] - 0.0) < 0.05
    assert 1.00 <= clauses[0][1] <= 1.12
    assert 1.15 <= clauses[1][0] <= 1.28
    assert 2.70 <= clauses[1][1] <= 2.85
    assert abs((clauses[1][1] - clauses[1][0]) - 1.58) < 0.03
    assert 2.80 <= narration_end <= 3.00


def test_build_rubric_ass_keeps_spoken_words_within_sp_en_not_dwell(tmp_path):
    from scraper.smm_rubric_visuals import build_rubric_ass

    ass_p = tmp_path / "sync.ass"
    # sp_st=0.0, sp_en=1.8 (narrator finishes), dwell_en=4.0 (gap before next sentence)
    build_rubric_ass([(0.0, 1.8, 4.0, "Bir ikki uch tort besh olti yetti")], str(ass_p))
    lines = [ln for ln in ass_p.read_text(encoding="utf-8").splitlines() if ln.startswith("Dialogue:")]
    assert len(lines) == 7
    # Last word Dialogue end timestamp must stop near sp_en (1.8s), NOT stretch to dwell_en (4.0s)
    last_end_str = lines[-1].split(",")[2]
    h, m, s = last_end_str.split(":")
    last_end_sec = int(h) * 3600 + int(m) * 60 + float(s)
    assert last_end_sec <= 1.90, f"Subtitles lingered across silence until {last_end_sec}s instead of ending at ~1.8s!"


@pytest.mark.asyncio
async def test_generate_rubric_script_uz_uses_gemma4_when_gemini_429():
    from scraper.smm_rubric_engine import generate_rubric_script_uz

    async def fake_post(self, url, json=None, **kwargs):
        if "gemma-4-26b-a4b-it" in url:
            assert "responseMimeType" not in (json.get("generationConfig") or {})
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"text": "* Draft...", "thought": True},
                                    {
                                        "text": (
                                            '{"headline": "Bu sirni bilmasdingiz!", '
                                            '"segments": ["Film boshidan keskin boshlanadi.", "Oxirigacha taranglik saqlanadi."]}'
                                        )
                                    },
                                ]
                            }
                        }
                    ]
                },
            )
        return httpx.Response(429, json={"error": {"code": 429}})

    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        out = await generate_rubric_script_uz("bilasizmi", "Inception", 2010, 8.8, "Dreams heist", "Ekshn", api_key="k-test")

    assert out["headline"] == "Bu sirni bilmasdingiz!"
    assert len(out["segments"]) == 2


@pytest.mark.asyncio
async def test_pick_rubric_media_yangiliklar_prefers_recent_high_imdb_and_blocks_old_low(db_session):
    from sqlalchemy import delete
    from app.infrastructure.db.models.smm import SmmClipJobModel
    from scraper.smm_rubric_planner import pick_rubric_media

    await db_session.execute(delete(SmmClipJobModel))
    await db_session.execute(delete(MovieTranslationModel))
    await db_session.execute(delete(MovieModel))

    now = datetime.now(timezone.utc)
    m_old_low = MovieModel(
        title="Belle va Sebastian",
        code="OLD15",
        short_code="1078",
        release_year=2015,
        imdb_rating=6.9,
        publish_status="published",
        created_at=now - timedelta(days=5),
    )
    m_recent_hit = MovieModel(
        title="Monster",
        code="NEW85",
        short_code="1038",
        release_year=None,
        imdb_rating=8.5,
        tmdb_id=30981,
        publish_status="published",
        created_at=now,
    )
    db_session.add_all([m_old_low, m_recent_hit])
    await db_session.flush()
    db_session.add_all([
        MovieTranslationModel(movie_id=m_old_low.id, language="O'zbekcha", storage_channel_message_id=101),
        MovieTranslationModel(movie_id=m_recent_hit.id, language="O'zbekcha", storage_channel_message_id=102),
    ])
    await db_session.commit()

    picked = await pick_rubric_media(db_session, "yangiliklar")
    assert picked is not None
    assert picked["movie_code"] == "1038", f"Expected recent 8.5 hit, got {picked}"
    db_session.add(SmmClipJobModel(movie_code="1038", title="Monster", media_id=m_recent_hit.id, media_type="movie", clip_mode="yangiliklar", status="completed"))
    await db_session.commit()

    # Old 6.9 movie must NOT pass quality floor (7.3)
    assert await pick_rubric_media(db_session, "yangiliklar") is None


def test_outro_png_has_dark_scrim_and_render_omits_outro_ass(tmp_path):
    from pathlib import Path
    from unittest.mock import MagicMock
    from PIL import Image
    from scraper.smm_rubric_engine import render_rubric_reels_mp4
    from scraper.smm_rubric_visuals import render_rubric_outro_png

    outro_p = tmp_path / "outro.png"
    render_rubric_outro_png("yangiliklar", "Laputa", 1986, 8.0, "1041", str(outro_p), size=(360, 640))
    rgba = Image.open(outro_p).convert("RGBA")
    # Corner pixel away from text must carry a dark translucent backdrop scrim (alpha >= 160)
    r, g, b, a = rgba.getpixel((10, 10))
    assert a >= 160 and r < 25 and g < 25 and b < 30

    ass_captured = []

    def _fake_run(cmd, **kwargs):
        for tok in cmd:
            if isinstance(tok, str) and "ass='" in tok:
                ass_path = tok.split("ass='", 1)[1].split("'", 1)[0].replace("\\:", ":")
                if os.path.exists(ass_path):
                    ass_captured.append(Path(ass_path).read_text(encoding="utf-8"))
        if "-frames:v" in cmd:
            Image.new("RGB", (32, 32), (20, 20, 20)).save(cmd[-1], format="JPEG")
        else:
            Path(cmd[-1]).write_bytes(b"x")
        return MagicMock(returncode=0)

    cov, hud, wav = tmp_path / "c.jpg", tmp_path / "h.png", tmp_path / "v.wav"
    for f in (cov, hud, wav):
        f.write_bytes(b"x")
    with patch("scraper.smm_rubric_engine.subprocess.run", side_effect=_fake_run):
        render_rubric_reels_mp4(
            video_path=str(tmp_path / "src.mp4"),
            windows=[(1.0, 1.5), (3.0, 2.0)],
            clauses=[(0.0, 1.4, 1.5, "Sirli qasr topildi."), (1.7, 3.0, 3.1, "Kod: 10 41.")],
            voice_wav=str(wav),
            cover_jpg=str(cov),
            hud_png=str(hud),
            outro_png=str(outro_p),
            narration_end=1.55,
            output_path=str(tmp_path / "out.mp4"),
            low_ram=True,
        )
    assert ass_captured and "SIRLI" in ass_captured[0]
    assert "10 41" not in ass_captured[0], "CTA code must not overlap Outro card as ASS subtitle"


def test_lat_to_uz_cyrillic_tts_and_spoken_numbers():
    import re
    from scraper.smm_rubric_planner import lat_to_uz_cyrillic_tts, prepare_rubric_tts_text

    cyr = lat_to_uz_cyrillic_tts("Doctor 'Laputa' va Wanda 1986")
    assert not re.search(r"[A-Za-z]", cyr), f"Untransliterated Latin remained: {cyr}"
    assert "ъЛапутаъ" not in cyr and "ъ" not in cyr

    spoken = prepare_rubric_tts_text("Doctor 'Laputa' 1986-yilda 8.5 ball oldi.")
    assert not re.search(r"[A-Za-z0-9]", spoken), f"Unspoken Latin/digits remained: {spoken}"
    assert "минг" in spoken and "саккиз" in spoken


@pytest.mark.asyncio
async def test_generate_rubric_script_uz_forbids_and_strips_mediaplus_taqdim_etadi():
    from scraper.smm_rubric_engine import generate_rubric_script_uz

    prompts = []

    async def fake_post(self, url, json=None, **kwargs):
        prompts.append(json["contents"][0]["parts"][0]["text"])
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": (
                                        '{"headline": "Osmondagi sirli qasr", '
                                        '"segments": ["MediaPlus SMM taqdim etadi! Osmondagi qasr siri ochiladi.", "Qahramonlar xavfli safarga chiqadi."]}'
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )

    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        out = await generate_rubric_script_uz("yangiliklar", "Laputa", 1986, 8.0, "Sirli qasr", "Anime", api_key="k-test")

    assert prompts and "MediaPlus SMM uchun" not in prompts[0]
    joined = " ".join(out["segments"]).lower()
    assert "mediaplus" not in joined and "taqdim etadi" not in joined
    assert "Osmondagi qasr siri ochiladi." in out["segments"][0]


@pytest.mark.asyncio
async def test_rubric_tts_and_script_rotate_on_read_timeout():
    import base64
    from scraper.smm_rubric_engine import generate_rubric_script_uz, synthesize_single_take_tts

    calls = []

    async def fake_post(self, url, json=None, **kwargs):
        calls.append(url)
        if len(calls) in (1, 3):
            raise httpx.ReadTimeout("")
        if "tts" in url:
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"inlineData": {"data": base64.b64encode(b"PCM").decode()}}]}}]},
            )
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": '{"headline":"Sir","segments":["Birinchi gap."]}'}]}}]},
        )

    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        sc = await generate_rubric_script_uz("yangiliklar", "Test", 2025, 8.0, "Desc", "Ekshn", api_key="k1,k2")
        au = await synthesize_single_take_tts("Салом", api_key="k1,k2")

    assert sc["segments"] == ["Birinchi gap."]
    assert au == b"PCM"


