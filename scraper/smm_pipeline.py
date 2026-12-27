"""End-to-end smart clip generation pipeline (Sparse Download -> Scene Scorer -> 9:16 Render)."""
from __future__ import annotations

import asyncio
import base64
import inspect
import json
import logging
import os
import re
import subprocess
import tempfile
from typing import Any, Callable, Dict, List, Optional, Tuple

from scraper.smm_clipper import build_clip_cover_image, build_scene_uz_ass, compute_clip_window, download_sparse_clip_source, is_hallucinated_subtitle, render_scene_hud_png, render_vertical_clip, resolve_ffmpeg_bin
from scraper.smm_scene_finder import (
    fallback_hook_for_genres,
    find_viral_scene_target,
    generate_scene_hook_uz,
    sanitize_hook_text,
    translate_srt_window_to_uz,
)
from scraper.smm_scene_scorer import evaluate_rendered_clip_quality, select_best_scene_start

logger = logging.getLogger(__name__)


async def _fetch_poster_bytes(poster_url: Optional[str]) -> Optional[bytes]:
    """Download poster image bytes directly from Telegram Storage proxy or external HTTPS URL."""
    url = (poster_url or "").strip()
    if not url:
        return None
    if "/api/v1/posters/tg/" in url:
        file_id = url.rsplit("/", 1)[-1].split("?", 1)[0].strip()
        if file_id:
            try:
                from app.infrastructure.telegram.telegram_client import telegram_client

                dl_res = await telegram_client.download_file_bytes(file_id)
                data = dl_res[0] if isinstance(dl_res, tuple) else dl_res
                if data:
                    return data
            except Exception as exc:
                logger.debug("Direct TG poster fetch fallback for %s: %s", file_id, exc)
        if url.startswith("/api/v1/posters/tg/"):
            base = os.getenv("PUBLIC_API_BASE_URL", "https://kinochi-project-alpha.onrender.com").rstrip("/")
            url = f"{base}{url}"
    if not url.startswith(("http://", "https://")):
        return None
    try:
        import httpx
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            resp = await client.get(url)
        return resp.content if resp.status_code == 200 and resp.content else None
    except Exception as exc:
        logger.debug("HTTP poster fetch failed for %s: %s", url, exc)
        return None


async def _emit_progress(progress_cb: Optional[Callable[[int, str], Any]], pct: int, stage: str) -> None:
    if not progress_cb:
        return
    try:
        res = progress_cb(pct, stage)
        if inspect.isawaitable(res):
            await res
    except Exception:
        pass


async def _transcribe_whisper_cf_uz(
    ffmpeg: str,
    raw_path: str,
    start_sec: float,
    duration_sec: float,
    api_key: Optional[str] = None,
) -> List[Tuple[float, float, str]]:
    """Run Cloudflare Whisper-large-v3-turbo on normalized MP3 audio + Gemma/Gemini Latin Uzbek cleanup."""
    cf_acc = (os.getenv("CLOUDFLARE_ACCOUNT_ID") or "").strip()
    cf_tok = (os.getenv("CLOUDFLARE_API_TOKEN") or "").strip()
    if not cf_acc or not cf_tok:
        return []
    fd, mp3_path = tempfile.mkstemp(suffix=".mp3")
    os.close(fd)
    try:
        proc = await asyncio.to_thread(
            subprocess.run,
            [
                ffmpeg, "-y", "-threads", "1", "-probesize", "500000", "-analyzeduration", "500000",
                "-ss", f"{start_sec:.2f}", "-t", f"{duration_sec:.2f}", "-i", raw_path,
                "-vn", "-af", "highpass=f=80,loudnorm=I=-16:TP=-1.5", "-ar", "16000", "-ac", "1", "-b:a", "48k", mp3_path,
            ],
            capture_output=True,
            timeout=25,
        )
        if proc.returncode != 0 or not os.path.exists(mp3_path) or os.path.getsize(mp3_path) < 512:
            return []
        with open(mp3_path, "rb") as f:
            audio_b64 = base64.b64encode(f.read()).decode("ascii")
        import httpx

        async with httpx.AsyncClient(timeout=35.0) as client:
            resp = await client.post(
                f"https://api.cloudflare.com/client/v4/accounts/{cf_acc}/ai/run/@cf/openai/whisper-large-v3-turbo",
                headers={"Authorization": f"Bearer {cf_tok}"},
                json={"audio": audio_b64},
            )
        if resp.status_code != 200:
            return []
        segs = (resp.json().get("result") or {}).get("segments") or []
        raw_cands: List[Tuple[float, float, str]] = []
        for s in segs:
            txt = re.sub(r"\s+", " ", str(s.get("text") or "")).strip()
            if not txt or re.search(r"(субтитр|dimatorzok|müzik|перевод)", txt, re.IGNORECASE):
                continue
            st = max(0.0, min(duration_sec, float(s.get("start") or 0.0)))
            en = max(st + 0.35, min(duration_sec, float(s.get("end") or (st + 2.0))))
            if st < duration_sec - 0.3:
                raw_cands.append((round(st, 2), round(en, 2), txt))
        if not raw_cands:
            return []

        from scraper.smm_scene_finder import _post_scene_llm_json

        indexed = "\n".join(f"{i}: {t}" for i, (_, _, t) in enumerate(raw_cands[:16]))
        clean_prompt = (
            "These ASR lines come from an Uzbek-dubbed movie (sometimes mis-spelled phonetically as Turkish/Russian/garbled words).\n"
            "Convert each clear line into natural conversational Latin Uzbek (o', g', sh, ch).\n"
            "CRITICAL: If a line is pure gibberish, unclear phonetic noise, music tag, or subtitle credit, set \"uz\" to \"\" (empty string) to drop it.\n"
            'Return STRICT JSON ONLY: {"lines": [{"i": 0, "uz": "..."}]}'
            f"\n\nASR LINES:\n{indexed}"
        )
        cleaned = await _post_scene_llm_json(clean_prompt, api_key=api_key, temperature=0.15, timeout=18.0)
        if cleaned and isinstance(cleaned.get("lines"), list):
            u_map = {
                int(it["i"]): re.sub(r"\s+", " ", str(it.get("uz") or "")).strip(" —-")
                for it in cleaned["lines"]
                if isinstance(it, dict) and "i" in it
            }
            out = [
                (st, en, u_map[i])
                for i, (st, en, _) in enumerate(raw_cands[:16])
                if u_map.get(i) and not is_hallucinated_subtitle(u_map[i])
            ]
            return out
        return []
    except Exception as exc:
        logger.debug("Cloudflare Whisper Uzbek subtitle helper skipped: %s", exc)
        return []
    finally:
        if os.path.exists(mp3_path):
            try:
                os.remove(mp3_path)
            except OSError:
                pass


async def transcribe_clip_uz_subtitles(
    raw_path: str,
    start_sec: float,
    duration_sec: float,
    api_key: Optional[str] = None,
) -> List[Tuple[float, float, str]]:
    """Extract clip audio and transcribe spoken Uzbek dialogue (Gemini audio primary, filtered Whisper fallback)."""
    if not os.path.exists(raw_path) or os.path.getsize(raw_path) < 1024:
        return []
    ffmpeg = resolve_ffmpeg_bin()
    from app.core.gemini_keys import is_key_model_cooled_down, mark_key_model_cooldown, resolve_gemini_keys

    keys = resolve_gemini_keys("smm", api_key=api_key)
    if keys:
        fd, wav_path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        try:
            proc = await asyncio.to_thread(
                subprocess.run,
                [
                    ffmpeg, "-y", "-threads", "1", "-ss", f"{start_sec:.2f}", "-t", f"{duration_sec:.2f}",
                    "-i", raw_path, "-vn", "-af", "highpass=f=80,loudnorm=I=-16:TP=-1.5",
                    "-ar", "16000", "-ac", "1", wav_path,
                ],
                capture_output=True,
                timeout=25,
            )
            if proc.returncode == 0 and os.path.exists(wav_path) and os.path.getsize(wav_path) >= 1024:
                with open(wav_path, "rb") as f:
                    wav_b64 = base64.b64encode(f.read()).decode("ascii")
                import httpx

                prompt = (
                    f"Listen carefully to this {duration_sec:.1f}s Uzbek-dubbed movie clip audio and transcribe EVERY clearly spoken Uzbek word/sentence in Latin Uzbek (o', g', sh, ch).\n"
                    "IGNORE background music, screams, roars, breathing, crying, and sound effects (do NOT invent words for non-speech!).\n"
                    "If there is no real speech in a moment, emit nothing for that moment. Split long sentences into short 3-6 word phrases synced to when each phrase is spoken.\n"
                    'Return STRICT JSON ONLY: [{"start": 0.2, "end": 2.4, "text": "..."}]'
                )
                payload = {
                    "contents": [{"parts": [{"text": prompt}, {"inline_data": {"mime_type": "audio/wav", "data": wav_b64}}]}],
                    "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
                }
                async with httpx.AsyncClient(timeout=30.0) as client:
                    from scraper.smm_scene_finder import extract_gemini_response_text

                    for model in ("gemini-flash-lite-latest", "gemini-3.1-flash-lite", "gemini-3-flash-preview", "gemini-3.5-transcribe"):
                        for key in keys:
                            if is_key_model_cooled_down(key, model):
                                continue
                            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
                            try:
                                resp = await client.post(url, json=payload)
                                if resp.status_code != 200:
                                    if resp.status_code in (401, 403, 404, 429, 503):
                                        mark_key_model_cooldown(key, model, resp.status_code)
                                    continue
                                txt = extract_gemini_response_text(resp.json())
                                m = re.search(r"(\[[\s\S]*\])", txt)
                                if not m and not txt.strip().startswith("["):
                                    continue
                                items = json.loads(m.group(1) if m else txt)
                                if not isinstance(items, list):
                                    continue
                                phrases: List[Tuple[float, float, str]] = []
                                for item in items:
                                    if not isinstance(item, dict):
                                        continue
                                    t_uz = re.sub(r"\s+", " ", str(item.get("text") or "")).strip()
                                    if not t_uz or is_hallucinated_subtitle(t_uz):
                                        continue
                                    st = max(0.0, min(duration_sec, float(item.get("start") or 0.0)))
                                    en = max(st + 0.3, min(duration_sec, float(item.get("end") or (st + 2.0))))
                                    phrases.append((round(st, 2), round(en, 2), t_uz))
                                return phrases
                            except Exception:
                                continue
        except Exception as exc:
            logger.debug("Gemini audio subtitle transcription skipped: %s", exc)
        finally:
            if os.path.exists(wav_path):
                try:
                    os.remove(wav_path)
                except OSError:
                    pass

    return await _transcribe_whisper_cf_uz(ffmpeg, raw_path, start_sec, duration_sec, api_key=api_key)


async def create_smart_smm_clip(
    client: Any,
    storage_msg: Any,
    output_path: str,
    movie_code: str,
    imdb_rating: Optional[float] = None,
    duration_sec: float = 30.0,
    target_ratio: float = 0.35,
    start_sec: Optional[float] = None,
    check_vision: bool = True,
    blur_watermark: bool = True,
    copyright_shield: bool = False,
    bot_username: str = "@MediaPlusOfficialBot",
    progress_cb: Optional[Callable[[int, str], Any]] = None,
    tmdb_id: Optional[int] = None,
    original_title: Optional[str] = None,
    content_type: str = "movie",
    season_number: Optional[int] = None,
    episode_number: Optional[int] = None,
    poster_url: Optional[str] = None,
    cover_duration_sec: float = 0.12,
    hook_text: Optional[str] = None,
    genres: Optional[str] = None,
    year: Optional[int] = None,
    display_title: Optional[str] = None,
) -> Dict[str, Any]:
    """Locate viral SRT timecode (with fallback), download targeted sparse chunk, verify with Vision, and render 9:16 clip."""
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    if start_sec is None:
        duration_sec = min(32.0, max(22.0, float(duration_sec or 30.0)))
    fd, raw_path = tempfile.mkstemp(suffix=".mp4")
    os.close(fd)
    cover_path: Optional[str] = None
    ass_path: Optional[str] = None
    hud_path: Optional[str] = None

    try:
        scene_hint: Optional[Dict[str, Any]] = None
        eff_ratio = target_ratio
        if start_sec is None and (tmdb_id or original_title):
            await _emit_progress(progress_cb, 10, "Qiziq sahna taymkodi qidirilmoqda...")
            scene_hint = await find_viral_scene_target(
                tmdb_id=tmdb_id,
                title=original_title or "",
                content_type=content_type,
                season_number=season_number,
                episode_number=episode_number,
                genres=genres,
            )
            if scene_hint and scene_hint.get("target_ratio"):
                eff_ratio = float(scene_hint["target_ratio"])

        await _emit_progress(progress_cb, 15, "Video segment yuklanmoqda...")
        doc_size = int(getattr(getattr(getattr(storage_msg, "media", None), "document", None), "size", 0) or 0)
        allow_multi_probe = doc_size <= 650 * 1024 * 1024
        no_srt_source = float((scene_hint or {}).get("srt_end_sec") or 0.0) <= 0.0
        if start_sec is None and allow_multi_probe and (scene_hint is None or scene_hint.get("is_heuristic") or no_srt_source) and (tmdb_id or original_title):
            best_probe: Optional[tuple[float, float]] = None
            last_probe_ratio = eff_ratio
            effective_dur = 120.0
            probe_ratios: List[float] = [0.24, 0.42, 0.58, 0.72, 0.84]
            if scene_hint and scene_hint.get("target_ratio") and all(abs(float(scene_hint["target_ratio"]) - r) > 0.08 for r in probe_ratios):
                probe_ratios.append(round(float(scene_hint["target_ratio"]), 3))
            for probe_ratio in probe_ratios:
                _, total_dur = await download_sparse_clip_source(
                    client, storage_msg, raw_path, target_ratio=probe_ratio, chunk_mb=None
                )
                effective_dur = total_dur or effective_dur
                last_probe_ratio = probe_ratio
                p_floor = effective_dur * probe_ratio
                p_ceil = min(effective_dur - 10.0, p_floor + duration_sec + 8.0)
                try:
                    probe_res = await asyncio.wait_for(
                        select_best_scene_start(
                            raw_path,
                            clip_duration=duration_sec,
                            scan_start_sec=p_floor + 1.0,
                            scan_end_sec=p_ceil,
                            check_vision=False,
                            compare_candidates=1,
                        ),
                        timeout=30.0,
                    )
                    p_score = float(probe_res.get("score") or 0.0)
                except Exception:
                    p_score = 0.0
                if best_probe is None or p_score > best_probe[0]:
                    best_probe = (p_score, probe_ratio)
            eff_ratio = best_probe[1] if best_probe else eff_ratio
            if abs(eff_ratio - last_probe_ratio) > 0.01:
                _, total_dur = await download_sparse_clip_source(
                    client, storage_msg, raw_path, target_ratio=eff_ratio, chunk_mb=None
                )
                effective_dur = total_dur or effective_dur
        else:
            _, total_dur = await download_sparse_clip_source(
                client,
                storage_msg,
                raw_path,
                target_ratio=eff_ratio,
                chunk_mb=None,
            )
            effective_dur = total_dur or 120.0
        await _emit_progress(progress_cb, 45, "AI sahna va reklama tahlili...")
        if start_sec is not None:
            chosen_start, clip_dur = compute_clip_window(effective_dur, duration_sec=duration_sec, start_sec=start_sec)
            score_meta = {"start_sec": chosen_start, "has_ad_banner": False, "score": 0.0, "reason": "Manual start"}
        else:
            chunk_floor = effective_dur * eff_ratio
            chunk_ceil = min(effective_dur - 10.0, chunk_floor + duration_sec + 38.0)
            if scene_hint and scene_hint.get("peak_sec") and scene_hint.get("srt_end_sec") and not scene_hint.get("is_heuristic"):
                mapped_peak = effective_dur * (float(scene_hint["peak_sec"]) / float(scene_hint["srt_end_sec"]))
                max_start = max(chunk_floor, chunk_ceil - duration_sec)
                scan_start = min(max_start, max(chunk_floor, mapped_peak - 10.0))
                scan_end = min(chunk_ceil, max(scan_start + duration_sec + 12.0, mapped_peak + duration_sec + 10.0))
            else:
                scan_start = max(0.0, chunk_floor + 1.0)
                scan_end = min(chunk_ceil, chunk_floor + duration_sec + 35.0)
            try:
                score_meta = await asyncio.wait_for(
                    select_best_scene_start(
                        raw_path,
                        clip_duration=duration_sec,
                        scan_start_sec=scan_start,
                        scan_end_sec=scan_end,
                        check_vision=check_vision,
                        visual_cue=(scene_hint or {}).get("visual_cue") or None,
                        compare_candidates=3,
                    ),
                    timeout=120.0,
                )
            except asyncio.TimeoutError:
                score_meta = {
                    "start_sec": round(min(max(0.0, scan_start + 5.0), max(0.0, effective_dur - duration_sec)), 2),
                    "has_ad_banner": bool(check_vision),
                    "scene_rejected": bool(check_vision),
                    "blur_boxes": [],
                    "score": 0.0,
                    "reason": "Scorer timeout fallback",
                }
            if (score_meta.get("is_credits") and eff_ratio > 0.60) or (score_meta.get("scene_rejected") and abs(eff_ratio - 0.50) > 0.05):
                retry_ratio = float(scene_hint["backup_ratio"]) if scene_hint and scene_hint.get("backup_ratio") else 0.50
                await download_sparse_clip_source(client, storage_msg, raw_path, target_ratio=retry_ratio, chunk_mb=None)
                mid_start = max(0.0, effective_dur * retry_ratio)
                mid_end = min(effective_dur - 15.0, mid_start + duration_sec + 35.0)
                try:
                    score_meta = await asyncio.wait_for(
                        select_best_scene_start(
                            raw_path,
                            clip_duration=duration_sec,
                            scan_start_sec=mid_start,
                            scan_end_sec=mid_end,
                            check_vision=check_vision,
                            compare_candidates=2,
                        ),
                        timeout=60.0,
                    )
                except asyncio.TimeoutError:
                    score_meta = {
                        "start_sec": round(mid_start + 5.0, 2),
                        "has_ad_banner": bool(check_vision),
                        "scene_rejected": bool(check_vision),
                        "blur_boxes": [],
                        "score": 0.0,
                        "reason": "Midpoint credits fallback",
                    }
            if score_meta.get("scene_rejected"):
                raise RuntimeError(f"SMM Policy Gate: xavfsiz sahna topilmadi ({score_meta.get('reason') or 'NSFW/reklama'})")
            chosen_start, clip_dur = compute_clip_window(effective_dur, duration_sec=duration_sec, start_sec=score_meta["start_sec"])

        blur_ad = bool(score_meta.get("has_ad_banner", False))
        ai_boxes = list(score_meta.get("blur_boxes") or []) if check_vision else None
        low_ram = os.getenv("SMM_LOW_RAM", "true").strip().lower() in {"1", "true", "yes", "on"}
        if poster_url and cover_duration_sec > 0:
            poster_bytes = await _fetch_poster_bytes(poster_url)
            if poster_bytes:
                cfd, tmp_cov = tempfile.mkstemp(suffix=".png")
                os.close(cfd)
                cover_path = build_clip_cover_image(
                    poster_bytes=poster_bytes,
                    output_path=tmp_cov,
                    movie_code=movie_code,
                    imdb_rating=imdb_rating,
                    bot_username=bot_username,
                    low_ram=low_ram,
                )
        await _emit_progress(progress_cb, 70, "9:16 vertikal klipp render qilinmoqda...")

        async def _build_and_render(st_sec: float, c_dur: float, s_meta: Dict[str, Any]) -> Tuple[List[Tuple[float, float, str]], str]:
            nonlocal ass_path, hud_path
            phrases = await transcribe_clip_uz_subtitles(raw_path, st_sec, c_dur)
            if not phrases and (scene_hint or {}).get("srt_blocks") and (scene_hint or {}).get("srt_end_sec"):
                phrases = await translate_srt_window_to_uz(
                    blocks=scene_hint["srt_blocks"],
                    chosen_start=st_sec,
                    duration_sec=c_dur,
                    srt_end_sec=float(scene_hint["srt_end_sec"]),
                    effective_dur=effective_dur,
                )
            eff_hook = (
                sanitize_hook_text(hook_text or "", movie_title=original_title or "")
                or (scene_hint or {}).get("hook_uz")
                or await generate_scene_hook_uz(
                    title=original_title or "",
                    dialog_phrases=phrases,
                    scene_reason=str(s_meta.get("reason") or ""),
                    genres=genres,
                )
                or fallback_hook_for_genres(genres)
            )
            afd, tmp_ass = tempfile.mkstemp(suffix=".ass")
            os.close(afd)
            if ass_path and os.path.exists(ass_path):
                try:
                    os.remove(ass_path)
                except OSError:
                    pass
            hfd, tmp_hud = tempfile.mkstemp(suffix=".png")
            os.close(hfd)
            if hud_path and os.path.exists(hud_path):
                try:
                    os.remove(hud_path)
                except OSError:
                    pass
            w_hud, h_hud = (720, 1280) if low_ram else (1080, 1920)
            hud_title = (display_title or original_title or "MEDIAPLUS").strip()
            hud_path = render_scene_hud_png(
                title=hud_title,
                year=year,
                imdb_rating=imdb_rating,
                movie_code=movie_code,
                bot_username=bot_username,
                out_path=tmp_hud,
                hook_text=eff_hook,
                size=(w_hud, h_hud),
            )
            ass_path = build_scene_uz_ass(
                context_hook="",
                dialog_phrases=phrases,
                clip_dur=c_dur,
                out_ass=tmp_ass,
                cover_offset=cover_duration_sec,
                pts_scale=(0.98 if copyright_shield else 1.0),
            )
            await asyncio.to_thread(
                render_vertical_clip,
                input_path=raw_path,
                output_path=output_path,
                title=original_title,
                year=year,
                movie_code=movie_code,
                start_sec=st_sec,
                duration_sec=c_dur,
                imdb_rating=imdb_rating,
                bot_username=bot_username,
                copyright_shield=copyright_shield,
                blur_watermark=blur_watermark,
                blur_bottom_ad=bool(s_meta.get("has_ad_banner", False)),
                low_ram=low_ram,
                blur_boxes=(list(s_meta.get("blur_boxes") or []) if check_vision else None),
                cover_image_path=cover_path,
                cover_duration_sec=cover_duration_sec,
                hook_text=eff_hook,
                ass_path=ass_path,
                hud_image_path=hud_path,
                wide_framing=True,
            )
            return phrases, eff_hook

        dialog_phrases, effective_hook = await _build_and_render(chosen_start, clip_dur, score_meta)
        if start_sec is None and check_vision and os.path.exists(output_path):
            critic = await evaluate_rendered_clip_quality(
                resolve_ffmpeg_bin(),
                output_path,
                check_vision=True,
                visual_cue=(scene_hint or {}).get("visual_cue") or None,
            )
            if not critic.get("passed", True):
                replaced = False
                alt_ratio = float(scene_hint["backup_ratio"]) if (scene_hint and scene_hint.get("backup_ratio")) else (0.48 if abs(eff_ratio - 0.48) > 0.1 else 0.72)
                logger.info("Self-Critic retry on alternate ratio %.2f (%s)", alt_ratio, critic.get("reason"))
                _, alt_dur = await download_sparse_clip_source(client, storage_msg, raw_path, target_ratio=alt_ratio, chunk_mb=None)
                effective_dur = alt_dur or effective_dur
                a_start = max(0.0, effective_dur * alt_ratio)
                a_end = min(effective_dur - 12.0, a_start + duration_sec + 35.0)
                try:
                    alt_meta = await asyncio.wait_for(
                        select_best_scene_start(raw_path, clip_duration=duration_sec, scan_start_sec=a_start, scan_end_sec=a_end, check_vision=check_vision, compare_candidates=2),
                        timeout=60.0,
                    )
                    if not alt_meta.get("scene_rejected"):
                        score_meta = alt_meta
                        chosen_start, clip_dur = compute_clip_window(effective_dur, duration_sec=duration_sec, start_sec=score_meta["start_sec"])
                        blur_ad = bool(score_meta.get("has_ad_banner", False))
                        ai_boxes = list(score_meta.get("blur_boxes") or [])
                        dialog_phrases, effective_hook = await _build_and_render(chosen_start, clip_dur, score_meta)
                        recheck = await evaluate_rendered_clip_quality(resolve_ffmpeg_bin(), output_path, check_vision=True)
                        replaced = not bool(recheck.get("unsafe"))
                except Exception as retry_exc:
                    logger.debug("Self-Critic retry skipped: %s", retry_exc)
                if critic.get("unsafe") and not replaced:
                    if os.path.exists(output_path):
                        try:
                            os.remove(output_path)
                        except OSError:
                            pass
                    raise RuntimeError(f"SMM Policy Gate: tayyor klippda reklama/NSFW aniqlandi ({critic.get('reason') or 'unsafe'})")
        await _emit_progress(progress_cb, 95, "Telegram preview & bazaga saqlanmoqda...")
        return {
            "output_path": output_path,
            "start_sec": chosen_start,
            "duration_sec": clip_dur,
            "blur_bottom_ad": blur_ad,
            "ig_recommendable": bool(score_meta.get("ig_recommendable", True)),
            "blur_boxes": ai_boxes or [],
            "scene_score": score_meta.get("score", 0.0),
            "reason": score_meta.get("reason", ""),
            "hook_text": effective_hook,
            "yt_title": (scene_hint or {}).get("yt_title_uz") or effective_hook,
            "subtitle_count": len(dialog_phrases),
        }
    finally:
        for p in (raw_path, cover_path, ass_path, hud_path):
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass

