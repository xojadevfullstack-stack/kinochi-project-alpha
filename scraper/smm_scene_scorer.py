"""Smart Scene Scorer & Gemini Vision Ad/NSFW Filter for SMM Clips (Slice 1.5)."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import subprocess
import time
from typing import Any, Dict, List, Optional, Tuple

try:
    import cv2  # type: ignore
except Exception:  # pragma: no cover - optional when OpenCV shared libs are unavailable
    cv2 = None
import httpx
import numpy as np

from scraper.smm_clipper import resolve_ffmpeg_bin
from scraper.video_verifier import is_frame_valid

logger = logging.getLogger(__name__)
_MODEL_COOLDOWN_UNTIL: Dict[str, float] = {}
_CORNER_ROIS: Tuple[Tuple[str, Tuple[float, float, float, float], Dict[str, Any]], ...] = (
    ("top_left", (0.00, 0.00, 0.28, 0.20), {"x": 0.01, "y": 0.02, "w": 0.24, "h": 0.16, "kind": "watermark"}),
    ("top_right", (0.68, 0.00, 0.32, 0.20), {"x": 0.74, "y": 0.02, "w": 0.25, "h": 0.16, "kind": "watermark"}),
    ("bottom_left", (0.00, 0.72, 0.30, 0.28), {"x": 0.01, "y": 0.78, "w": 0.26, "h": 0.18, "kind": "watermark"}),
    ("bottom_right", (0.58, 0.70, 0.42, 0.30), {"x": 0.62, "y": 0.72, "w": 0.37, "h": 0.26, "kind": "watermark"}),
)


def detect_static_corner_watermarks(frames_b64: List[str], min_static_ratio: float = 0.014) -> List[Dict[str, Any]]:
    """Detect persistent static corner logos/watermarks across >=2 frames via OpenCV Canny intersection."""
    if cv2 is None or len(frames_b64) < 2:
        return []
    imgs = []
    for b64 in frames_b64[:3]:
        try:
            arr = np.frombuffer(base64.b64decode(b64), dtype=np.uint8)
            im = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if im is not None and im.size > 0:
                imgs.append(im)
        except Exception:
            continue
    if len(imgs) < 2:
        return []
    h, w = imgs[0].shape[:2]
    f1, f2 = imgs[0], imgs[-1]
    if f2.shape[:2] != (h, w):
        f2 = cv2.resize(f2, (w, h))
    boxes: List[Dict[str, Any]] = []
    for _, (rx, ry, rw, rh), box in _CORNER_ROIS:
        x0, y0, x1, y1 = int(rx * w), int(ry * h), int((rx + rw) * w), int((ry + rh) * h)
        if x1 <= x0 + 8 or y1 <= y0 + 8:
            continue
        g1 = cv2.cvtColor(f1[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
        g2 = cv2.cvtColor(f2[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
        e1 = cv2.Canny(g1, 60, 160) > 0
        e2 = cv2.Canny(g2, 60, 160) > 0
        if float(np.mean(e1 & e2)) >= min_static_ratio:
            boxes.append(dict(box))
    return boxes


def parse_volumedetect_output(stderr_text: str) -> Tuple[float, float]:
    """Parse FFmpeg volumedetect stderr for (mean_volume_db, max_volume_db)."""
    mean_m = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", stderr_text or "")
    max_m = re.search(r"max_volume:\s*([-\d.]+)\s*dB", stderr_text or "")
    return (float(mean_m.group(1)) if mean_m else -90.0), (float(max_m.group(1)) if max_m else -90.0)


def _sanitize_blur_boxes(raw_boxes: Any) -> List[Dict[str, Any]]:
    """Clamp Gemini Vision normalized blur boxes to safe foreground coordinates."""
    if not isinstance(raw_boxes, list):
        return []
    safe: List[Dict[str, Any]] = []
    for item in raw_boxes[:4]:
        if not isinstance(item, dict):
            continue
        try:
            x = max(0.0, min(0.95, float(item.get("x", 0.0))))
            y = max(0.0, min(0.95, float(item.get("y", 0.0))))
            w = float(item.get("w", 0.0))
            h = float(item.get("h", 0.0))
        except (TypeError, ValueError):
            continue
        if w < 0.025 or h < 0.025:
            continue
        kind = str(item.get("kind", "watermark"))[:16]
        if kind == "watermark" and (w < 0.10 or h < 0.06):
            pad_x, pad_y = max(0.015, (0.14 - w) / 2.0), max(0.015, (0.09 - h) / 2.0)
            x = max(0.0, x - (pad_x if x > 0.05 else 0.0))
            y = max(0.0, y - (pad_y if y > 0.05 else 0.0))
            w = max(w + 2 * pad_x, 0.14)
            h = max(h + 2 * pad_y, 0.09)
        if kind == "watermark" and (x >= 0.75 or y >= 0.75):
            if x >= 0.75:
                shift_x = min(x, 0.035)
                x -= shift_x
                w += shift_x + 0.01
            if y >= 0.75:
                shift_y = min(y, 0.035)
                y -= shift_y
                h += shift_y + 0.01
        w = min(w, 0.85, 1.0 - x)
        h = min(h, 0.45, 1.0 - y)
        if w < 0.04 or h < 0.04:
            continue
        safe.append({"x": round(x, 3), "y": round(y, 3), "w": round(w, 3), "h": round(h, 3), "kind": kind})
    return safe


def _infer_corner_watermark_boxes(reason: str) -> List[Dict[str, Any]]:
    """Recover corner watermark box when Vision mentions a visible logo in prose but leaves blur_boxes empty."""
    low = (reason or "").lower()
    if not low or re.search(r"\b(no|without|none|free of)\s+(?:any\s+|visible\s+|corner\s+|site\s+)?(watermark|logo|overlay)", low):
        return []
    if not re.search(r"(watermark|logo|kinochilar|asilmedia|uzmovi|aslanbe)", low):
        return []
    if re.search(r"(bottom|lower)[- ]right", low):
        return [{"x": 0.78, "y": 0.80, "w": 0.22, "h": 0.20, "kind": "watermark"}]
    if re.search(r"(bottom|lower)[- ]left", low):
        return [{"x": 0.0, "y": 0.80, "w": 0.22, "h": 0.20, "kind": "watermark"}]
    if re.search(r"(top|upper)[- ]right", low):
        return [{"x": 0.77, "y": 0.0, "w": 0.23, "h": 0.18, "kind": "watermark"}]
    if re.search(r"(top|upper)[- ]left", low):
        return [{"x": 0.0, "y": 0.0, "w": 0.24, "h": 0.18, "kind": "watermark"}]
    return []


def parse_audio_profile_stderr(stderr_text: str, window_dur: float = 20.0) -> Dict[str, float]:
    """Extract mean_volume_db, max_volume_db, dynamic_range, and silence ratios."""
    mean_db, max_db = parse_volumedetect_output(stderr_text)
    durs = [float(x) for x in re.findall(r"silence_duration:\s*([\d.]+)", stderr_text or "")]
    starts = [float(x) for x in re.findall(r"silence_start:\s*([\d.]+)", stderr_text or "")]
    ends = [float(x) for x in re.findall(r"silence_end:\s*([\d.]+)", stderr_text or "")]
    # Handle open trailing silence if FFmpeg ended mid-silence
    if len(starts) > len(durs) and window_dur > starts[-1]:
        durs.append(round(window_dur - starts[-1], 3))
    leading = 0.0
    if starts and starts[0] <= 0.35:
        leading = durs[0] if durs else (ends[0] if ends else 0.0)
    total_sil = min(float(max(1.0, window_dur)), sum(durs))
    max_sil = max(durs) if durs else 0.0
    return {
        "mean_db": mean_db,
        "max_db": max_db,
        "dynamic_range": round(max(0.0, max_db - mean_db), 2),
        "total_silence_sec": round(total_sil, 2),
        "max_silence_sec": round(max_sil, 2),
        "silent_ratio": round(total_sil / float(max(1.0, window_dur)), 3),
        "leading_silence_sec": round(leading, 2),
    }


def score_audio_profile(profile: Dict[str, float]) -> float:
    """Reward loud continuous action/shouting peaks and heavily penalize long dead air."""
    mean_db = float(profile.get("mean_db", -90.0))
    max_db = float(profile.get("max_db", mean_db))
    base = max(0.0, min(42.0, mean_db + 56.0))
    peak_bonus = max(0.0, min(22.0, (max_db + 16.0) * 1.4)) if max_db > -80.0 else 0.0
    max_sil = float(profile.get("max_silence_sec", 0.0))
    sil_ratio = float(profile.get("silent_ratio", 0.0))
    lead_sil = float(profile.get("leading_silence_sec", 0.0))
    continuity_bonus = 6.0 if (max_sil <= 1.8 and sil_ratio <= 0.15 and mean_db >= -26.0) else 0.0
    penalty = 0.0
    if max_sil > 4.0:
        penalty += min(32.0, (max_sil - 4.0) * 5.5)
    if sil_ratio > 0.32:
        penalty += min(28.0, (sil_ratio - 0.32) * 55.0)
    if lead_sil > 1.2:
        penalty += min(14.0, (lead_sil - 1.2) * 7.5)
    return round(max(0.0, base + peak_bonus + continuity_bonus - penalty), 2)


def choose_dialogue_snap_start(base_start: float, probe_origin: float, silencedetect_stderr: str) -> float:
    """Snap clip start to nearby silence_end sentence onset so speech does not start mid-word."""
    ends = [float(x) for x in re.findall(r"silence_end:\s*([\d.]+)", silencedetect_stderr or "")]
    best = base_start
    best_dist = 999.0
    for end_off in ends:
        abs_ts = max(0.0, probe_origin + end_off - 0.12)
        if base_start - 1.5 <= abs_ts <= base_start + 3.2:
            dist = abs(abs_ts - base_start)
            if dist < best_dist:
                best_dist = dist
                best = abs_ts
    return round(max(0.0, best), 2)


def _snap_start_to_dialogue_sync(ffmpeg: str, video_path: str, base_start: float, total_dur: float, clip_dur: float) -> float:
    origin = max(0.0, base_start - 2.0)
    probe_dur = min(7.0, max(1.0, total_dur - origin))
    cmd = [ffmpeg, "-ss", f"{origin:.2f}", "-t", f"{probe_dur:.2f}", "-i", video_path, "-vn", "-af", "silencedetect=noise=-30dB:d=0.45", "-f", "null", "-"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=12)
        snapped = choose_dialogue_snap_start(base_start, origin, proc.stderr)
        max_valid = max(0.0, total_dur - clip_dur - 0.5) if total_dur > clip_dur else base_start
        return min(snapped, max_valid) if max_valid > 0 else snapped
    except Exception:
        return base_start


_AD_TERM_PAT = r"(?:mostbet|1xbet|melbet|pin-?up|linebet|betwinner|kazino|casino|bukmeker|gambling|betting|stavka|slot\s*machine|ad\s*banner|promokod|promo\s*-?\s*code)"
_NEGATED_AD_RE = re.compile(
    rf"\b(?:no|without|none|free of|clear of)\s+(?:any\s+|visible\s+)?{_AD_TERM_PAT}(?:\s*(?:or|and|/|,)\s*(?:any\s+|visible\s+)?{_AD_TERM_PAT})*",
    re.IGNORECASE,
)
_GAMBLING_AD_REASON_RE = re.compile(
    r"\b(?:mostbet|1xbet|melbet|pin-?up|linebet|betwinner|kazino|casino|bukmeker|gambling|betting|stavka|slot\s*machine|promokod|promo\s*-?\s*code)\b",
    re.IGNORECASE,
)


def _reason_mentions_gambling_ad(reason: str) -> bool:
    """Detect positive mentions of betting/casino ads or promo codes in Vision prose."""
    cleaned = _NEGATED_AD_RE.sub("", reason or "")
    return bool(_GAMBLING_AD_REASON_RE.search(cleaned))


def parse_scene_vision_response(raw_text: str) -> Dict[str, Any]:
    """Parse Gemini Vision scene safety JSON with graceful clean fallback."""
    cleaned = (raw_text or "").strip()
    m = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned) or re.search(r"(\[[\s\S]*\]|\{[\s\S]*\})", cleaned)
    if m:
        cleaned = m.group(1).strip()
    try:
        parsed_raw = json.loads(cleaned)
        items = [x for x in parsed_raw if isinstance(x, dict)] if isinstance(parsed_raw, list) else ([parsed_raw] if isinstance(parsed_raw, dict) else [])
        if not items:
            raise ValueError("Expected JSON object")
        reasons = [str(it.get("reason", "")) for it in items if it.get("reason")]
        reason_str = " | ".join(reasons)
        has_ad = any(bool(it.get("has_ad_banner", False)) or _reason_mentions_gambling_ad(str(it.get("reason", ""))) for it in items)
        is_nsfw = any(bool(it.get("is_nsfw_or_gore", False)) for it in items)
        is_credits = any(bool(it.get("is_credits", False)) for it in items)
        boxes: List[Dict[str, Any]] = []
        for it in items:
            for b in (_sanitize_blur_boxes(it.get("blur_boxes")) or _infer_corner_watermark_boxes(str(it.get("reason", "")))):
                if not any(abs(b["x"] - ex["x"]) < 0.12 and abs(b["y"] - ex["y"]) < 0.12 for ex in boxes):
                    boxes.append(b)
        boxes = boxes[:4]
        unsafe_scene = has_ad or is_nsfw or is_credits
        all_clean = all(bool(it.get("is_clean", True)) for it in items)
        # A corner source logo/watermark can be blurred safely, NEVER a gambling/betting banner
        is_clean = False if unsafe_scene else (True if (boxes and len(items) == 1) else all_clean)
        ig_rec = all(bool(it.get("ig_recommendable", True)) for it in items) and not is_nsfw and not has_ad
        first = items[0]
        return {
            "is_clean": is_clean,
            "has_ad_banner": has_ad,
            "is_nsfw_or_gore": is_nsfw,
            "is_credits": is_credits,
            "ig_recommendable": ig_rec,
            "excitement_score": max(int(it.get("excitement_score", 5)) for it in items),
            "cue_match": max(int(it.get("cue_match", 5)) for it in items),
            "blur_boxes": boxes,
            "vision_used": True,
            "reason": reason_str or str(first.get("reason", "")),
        }
    except Exception:
        return {
            "is_clean": True, "has_ad_banner": False, "is_nsfw_or_gore": False,
            "is_credits": False, "ig_recommendable": True, "excitement_score": 5, "cue_match": 5, "blur_boxes": [],
            "vision_used": False, "reason": "Fallback clean",
        }


def _measure_audio_profile(ffmpeg: str, video_path: str, start_sec: float, probe_dur: float) -> Dict[str, float]:
    cmd = [
        ffmpeg, "-ss", f"{start_sec:.2f}", "-t", f"{probe_dur:.2f}", "-i", video_path,
        "-vn", "-af", "volumedetect,silencedetect=noise=-30dB:d=0.6", "-f", "null", "-",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        return parse_audio_profile_stderr(proc.stderr, window_dur=probe_dur)
    except Exception as exc:
        logger.debug("Audio profile timeout/skip at %.1fs: %s", start_sec, exc)
        return {"mean_db": -90.0, "total_silence_sec": probe_dur, "max_silence_sec": probe_dur, "silent_ratio": 1.0, "leading_silence_sec": probe_dur}


def _measure_audio_db(ffmpeg: str, video_path: str, start_sec: float, probe_dur: float) -> Tuple[float, float]:
    prof = _measure_audio_profile(ffmpeg, video_path, start_sec, probe_dur)
    return float(prof.get("mean_db", -90.0)), float(prof.get("mean_db", -90.0))


def _sample_window_visuals(video_path: str, start_sec: float, duration_sec: float) -> Tuple[float, List[str]]:
    if cv2 is None:
        return 10.0, []
    cap = cv2.VideoCapture(video_path)
    try:
        try:
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass
        fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
        if fps <= 0 or fps > 120:
            fps = 24.0
        valid_count, motion_sum, steps, cut_count, frames_b64 = 0, 0.0, 0, 0, []
        prev_gray: Optional[np.ndarray] = None
        prev_hist: Optional[np.ndarray] = None

        ratios = (0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90)
        for idx, offset_ratio in enumerate(ratios):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int((start_sec + duration_sec * offset_ratio) * fps))
            ret, frame = cap.read()
            if not ret or frame is None:
                continue
            if is_frame_valid(frame, min_brightness=12.0, min_laplacian_var=12.0):
                valid_count += 1
            gray = cv2.cvtColor(cv2.resize(frame, (160, 90)), cv2.COLOR_BGR2GRAY)
            hist = cv2.calcHist([gray], [0], None, [32], [0, 256])
            cv2.normalize(hist, hist)
            if prev_gray is not None:
                diff = float(np.mean(cv2.absdiff(prev_gray, gray)))
                motion_sum += diff
                steps += 1
                hist_corr = float(cv2.compareHist(prev_hist, hist, cv2.HISTCMP_CORREL)) if prev_hist is not None else 1.0
                if diff >= 22.0 or hist_corr < 0.78:
                    cut_count += 1
            prev_gray = gray
            prev_hist = hist
            if idx in (0, 2, 4, 6, 8) and len(frames_b64) < 5:
                small = cv2.resize(frame, (640, int(frame.shape[0] * (640 / max(1, frame.shape[1])))))
                ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 75])
                if ok:
                    frames_b64.append(base64.b64encode(buf).decode("utf-8"))
                del small, buf
            del frame
    finally:
        from scraper.smm_clipper import _trim_os_memory

        cap.release()
        _trim_os_memory()
    mean_motion = motion_sum / max(1, steps)
    motion_score = min(45.0, mean_motion * 1.6)
    cut_score = min(35.0, cut_count * 6.0)
    visual_score = round(min(28.0, valid_count * 4.0) + motion_score + cut_score, 2)
    return visual_score, frames_b64


def _extract_frames_ffmpeg_b64(
    ffmpeg: str,
    video_path: str,
    start_sec: float,
    duration_sec: float,
    ratios: Tuple[float, ...] = (0.15, 0.40, 0.65, 0.88),
) -> List[str]:
    """Extract evenly spaced JPEG frames via ffmpeg for safety critic or sparse fallback."""
    frames: List[str] = []
    for offset_ratio in ratios:
        ts = max(0.0, float(start_sec) + max(1.0, float(duration_sec)) * offset_ratio)
        cmd = [
            ffmpeg, "-y", "-ss", f"{ts:.2f}", "-i", video_path,
            "-frames:v", "1", "-vf", "scale=640:-2", "-q:v", "4",
            "-f", "image2pipe", "-vcodec", "mjpeg", "-",
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, timeout=15)
            if proc.returncode == 0 and proc.stdout:
                frames.append(base64.b64encode(proc.stdout).decode("utf-8"))
        except Exception:
            continue
    return frames


async def check_frames_for_ads_or_nsfw(
    frames_b64: List[str],
    api_key: Optional[str] = None,
    visual_cue: Optional[str] = None,
) -> Dict[str, Any]:
    """Ask Gemini Vision to inspect safety, watermark boxes, excitement, and optional iconic cue match."""
    from scraper.smm_scene_finder import (
        build_gemini_generation_config,
        extract_gemini_response_text,
        iter_gemini_api_keys,
    )

    keys = iter_gemini_api_keys(api_key)
    if not keys or not frames_b64:
        return {
            "is_clean": True, "has_ad_banner": False, "is_nsfw_or_gore": False,
            "is_credits": False, "ig_recommendable": True, "excitement_score": 5, "cue_match": 5, "blur_boxes": [],
            "vision_used": False, "reason": "Vision skipped",
        }

    cue_note = f'Target iconic scene cue: "{visual_cue}". Rate cue_match (1-10) for how well frames match this scene. ' if visual_cue else ""
    prompt = (
        "Inspect these movie frames for social media (Reels/Shorts) safety, corner watermark/logo detection, and viral scene excitement. "
        f"{cue_note}"
        "1) Carefully check ALL FOUR CORNERS (top-left, top-right, bottom-left, bottom-right) — even dark or semi-transparent areas — for overlaid website/channel watermarks/logos "
        "(e.g. Kinochilar, ASILMEDIA.NET, UZMOVI, ASLANBE STUDIO, @channel) or betting ad banners (Mostbet, 1xBet, Melbet, Pin-Up, Linebet). "
        "2) CONSISTENCY RULE: Whenever ANY watermark/logo/ad is visible in ANY corner (even small or faint), you MUST include its normalized [0.0-1.0] box in blur_boxes with generous padding; NEVER mention a watermark/logo in reason while returning blur_boxes: []. Return [] ONLY if all four corners are genuinely clean. "
        "3) Set is_clean=true ONLY if there is no NSFW/gore, no end credits, and NO gambling/betting banner OR full-screen betting/casino commercial anywhere in ANY frame (even in just 1 frame: Mostbet/1xBet/Melbet/Pin-Up/Linebet, slot machine wheels, sports odds tables, VISA/MasterCard betting deposit UI, or promocode text MUST set has_ad_banner=true and is_clean=false). Even in ANIME or animation, visible blood splatters, severed limbs, gore, brutal torture, or explicit nudity MUST set is_nsfw_or_gore=true and is_clean=false. Ignore dialogue subtitles and normal movie props.\n"
        "4) For Instagram Recommendations, set ig_recommendable=false if frames depict suicide/self-harm/depression, fistfights/shootings/heavy violence, sexually provocative/revealing/sheer clothing, or alcohol/tobacco/vape/drugs/weapons.\n"
        "5) Score excitement_score STRICTLY: 8-10 ONLY for active fighting, battle clashes, explosions, superpower bursts, intense confrontation, or shocking twist reveal; 1-3 for calm talking, standing, sitting, or walking!\n"
        'Return STRICT JSON ONLY: {"is_clean": bool, "has_ad_banner": bool, "is_nsfw_or_gore": bool, "is_credits": bool, "ig_recommendable": bool, "excitement_score": 1-10, "cue_match": 1-10, "blur_boxes": [{"x": 0.0, "y": 0.0, "w": 0.2, "h": 0.1, "kind": "watermark"}], "reason": "short"}'
    )
    parts: List[Dict[str, Any]] = [{"text": prompt}] + [{"inline_data": {"mime_type": "image/jpeg", "data": b}} for b in frames_b64[:5]]
    now_mono = time.monotonic()
    vision_models = (
        "gemini-flash-lite-latest",
        "gemini-3-flash-preview",
        "gemini-3.1-flash-lite",
        "gemini-3.5-flash-lite",
        "gemma-4-26b-a4b-it",
        "gemma-4-31b-it",
    )
    for key in keys:
        for model in vision_models:
            if _MODEL_COOLDOWN_UNTIL.get(model, 0.0) > now_mono:
                continue
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
            payload = {"contents": [{"parts": parts}], "generationConfig": build_gemini_generation_config(model)}
            try:
                async with httpx.AsyncClient(timeout=15.0) as client:
                    resp = await client.post(url, json=payload)
                if resp.status_code == 200:
                    text = extract_gemini_response_text(resp.json())
                    parsed = parse_scene_vision_response(text)
                    if parsed.get("vision_used"):
                        return parsed
                    logger.warning("Gemini Vision %s unparseable JSON: %s", model, text[:180])
                    continue
                logger.warning("Gemini Vision %s HTTP %s: %s", model, resp.status_code, resp.text[:180])
                if resp.status_code in (429, 503):
                    _MODEL_COOLDOWN_UNTIL[model] = now_mono + (120.0 if resp.status_code == 429 else 45.0)
                if resp.status_code in (401, 403):
                    break
            except Exception as exc:
                if isinstance(exc, httpx.TimeoutException):
                    _MODEL_COOLDOWN_UNTIL[model] = now_mono + 45.0
                logger.warning("Gemini Vision %s error: %s", model, type(exc).__name__)
                continue
    return {
        "is_clean": False, "has_ad_banner": True, "is_nsfw_or_gore": False,
        "is_credits": False, "excitement_score": 1, "blur_boxes": [],
        "vision_used": False, "vision_failed": True, "reason": "Vision API failed (fail-closed)",
    }


async def select_best_scene_start(
    video_path: str,
    clip_duration: float = 45.0,
    scan_start_sec: float = 0.0,
    scan_end_sec: Optional[float] = None,
    check_vision: bool = True,
    api_key: Optional[str] = None,
    visual_cue: Optional[str] = None,
    compare_candidates: int = 1,
) -> Dict[str, Any]:
    """Score candidate windows by visual quality, motion, audio RMS, and Gemini Vision ad filter."""
    ffmpeg = resolve_ffmpeg_bin()
    import gc

    total_dur = 0.0
    if cv2 is not None:
        cap = cv2.VideoCapture(video_path)
        try:
            fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
            total_dur = (cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps) if fps > 0 else 0.0
        finally:
            cap.release()
    gc.collect()

    end_limit = min(total_dur, scan_end_sec) if scan_end_sec else total_dur
    usable_span = max(0.0, end_limit - scan_start_sec - clip_duration)
    step = max(1.0, usable_span / 4.0) if usable_span > 0 else 1.0
    candidates: List[Dict[str, Any]] = []

    curr = scan_start_sec
    import os
    max_cand = 4 if os.getenv("SMM_LOW_RAM", "true").strip().lower() in {"1", "true", "yes", "on"} else 6
    while curr <= scan_start_sec + usable_span + 0.01 and len(candidates) < max_cand:
        vis_score, frames_b64 = await asyncio.to_thread(_sample_window_visuals, video_path, curr, clip_duration)
        prof = await asyncio.to_thread(_measure_audio_profile, ffmpeg, video_path, curr, min(clip_duration, 20.0))
        audio_score = score_audio_profile(prof)
        candidates.append({"start_sec": round(curr, 2), "score": round(vis_score + audio_score, 2), "mean_volume_db": prof["mean_db"], "frames": frames_b64})
        curr += step

    candidates.sort(key=lambda c: c["score"], reverse=True)
    top_v_res: Optional[Dict[str, Any]] = None
    best_clean: Optional[Dict[str, Any]] = None
    best_frames: List[str] = []
    merged_boxes: List[Dict[str, Any]] = []
    evaluated_clean = 0
    best_excitement = 0
    any_nsfw = False
    for idx, cand in enumerate(candidates):
        if not check_vision:
            return {"start_sec": cand["start_sec"], "score": cand["score"], "mean_volume_db": cand["mean_volume_db"], "has_ad_banner": False, "blur_boxes": [], "vision_used": False, "reason": "Audio+Visual top score"}
        frames = cand.get("frames") or []
        if not frames:
            frames = await asyncio.to_thread(_extract_frames_ffmpeg_b64, ffmpeg, video_path, cand["start_sec"], clip_duration)
        v_res = (
            await check_frames_for_ads_or_nsfw(frames, api_key=api_key, visual_cue=visual_cue)
            if visual_cue
            else await check_frames_for_ads_or_nsfw(frames, api_key=api_key)
        )
        if idx == 0:
            top_v_res = v_res
        if v_res.get("is_nsfw_or_gore"):
            any_nsfw = True
        if v_res["is_clean"]:
            for box in list(v_res.get("blur_boxes") or []):
                if not any(abs(box["x"] - b["x"]) < 0.12 and abs(box["y"] - b["y"]) < 0.12 for b in merged_boxes):
                    merged_boxes.append(box)
            exc_val = int(v_res.get("excitement_score", 5))
            reason_low = str(v_res.get("reason") or "").lower()
            calm_pen = 35.0 if (exc_val <= 5 and any(k in reason_low for k in ("calm dialogue", "quiet conversation", "sitting calmly", "calm talk"))) else 0.0
            scored_cand = {
                "start_sec": cand["start_sec"],
                "score": round(cand["score"] + exc_val * 12 + int(v_res.get("cue_match", 5)) * (16 if visual_cue else 0) - calm_pen, 2),
                "excitement_score": exc_val,
                "mean_volume_db": cand["mean_volume_db"],
                "has_ad_banner": bool(v_res.get("has_ad_banner", False)),
                "ig_recommendable": bool(v_res.get("ig_recommendable", True)),
                "blur_boxes": list(merged_boxes[:4]),
                "vision_used": bool(v_res.get("vision_used", False)),
                "reason": v_res["reason"],
            }
            if best_clean is None or scored_cand["score"] > best_clean["score"]:
                best_clean = scored_cand
                best_frames = frames
            else:
                best_clean["blur_boxes"] = list(merged_boxes[:4])
            best_excitement = max(best_excitement, int(v_res.get("excitement_score", 5)))
            evaluated_clean += 1
            if evaluated_clean >= max(1, compare_candidates) and (
                compare_candidates > 1 or not v_res.get("vision_used") or best_excitement >= 6
            ):
                break
    if best_clean is not None:
        if total_dur > clip_duration + 2.0:
            best_clean["start_sec"] = await asyncio.to_thread(
                _snap_start_to_dialogue_sync, ffmpeg, video_path, float(best_clean["start_sec"]), total_dur, clip_duration
            )
        if not best_clean["blur_boxes"] and best_frames:
            best_clean["blur_boxes"] = detect_static_corner_watermarks(best_frames)[:4]
        return best_clean

    top = candidates[0] if candidates else {"start_sec": round(scan_start_sec, 2), "score": 0.0, "mean_volume_db": -90.0}
    top_v = top_v_res or {}
    is_nsfw = bool(top_v.get("is_nsfw_or_gore", False) or any_nsfw)
    has_unblurred_ad = bool(top_v.get("has_ad_banner", False))
    scene_rejected = bool(
        check_vision and (top_v.get("vision_failed") or (top_v.get("vision_used") and (is_nsfw or has_unblurred_ad)))
    )
    return {
        "start_sec": top["start_sec"],
        "score": top["score"],
        "mean_volume_db": top["mean_volume_db"],
        "has_ad_banner": bool(top_v.get("has_ad_banner", True)),
        "is_nsfw_or_gore": is_nsfw,
        "is_credits": bool(top_v.get("is_credits", False)),
        "scene_rejected": scene_rejected,
        "blur_boxes": top_v.get("blur_boxes", []),
        "vision_used": bool(top_v.get("vision_used", False)),
        "reason": top_v.get("reason") or "Fallback top window",
    }


async def evaluate_rendered_clip_quality(
    ffmpeg: str,
    video_path: str,
    check_vision: bool = True,
    api_key: Optional[str] = None,
    visual_cue: Optional[str] = None,
) -> Dict[str, Any]:
    """Post-render Self-Critic check: verify audio liveliness and frame excitement."""
    total_dur = 20.0
    if cv2 is not None:
        import gc

        cap = cv2.VideoCapture(video_path)
        try:
            fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
            cnt = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0
            if fps > 0 and cnt > 0:
                total_dur = cnt / fps
        finally:
            cap.release()
        gc.collect()
    probe_dur = max(1.5, min(20.0, total_dur - 0.3))
    prof = await asyncio.to_thread(_measure_audio_profile, ffmpeg, video_path, 0.0, probe_dur)
    sil_ratio = float(prof.get("silent_ratio", 0.0))
    if sil_ratio > 0.72:
        return {
            "passed": False,
            "excitement_score": 2,
            "silent_ratio": sil_ratio,
            "reason": f"Silent/dead audio ({sil_ratio:.0%})",
        }
    if not check_vision:
        return {"passed": True, "excitement_score": 6, "silent_ratio": sil_ratio, "reason": "Audio ok"}
    frames = await asyncio.to_thread(_extract_frames_ffmpeg_b64, ffmpeg, video_path, 0.2, max(1.0, probe_dur - 0.5))
    if not frames:
        return {"passed": True, "excitement_score": 5, "silent_ratio": sil_ratio, "reason": "No critic frames"}
    v_res = await check_frames_for_ads_or_nsfw(frames, api_key=api_key, visual_cue=visual_cue)
    exc = int(v_res.get("excitement_score", 5))
    vision_used = bool(v_res.get("vision_used", False))
    r_low = str(v_res.get("reason") or "").lower()
    is_calm_talk = exc <= 5 and any(k in r_low for k in ("calm dialogue", "quiet conversation", "sitting calmly"))
    unsafe = bool(v_res.get("has_ad_banner") or v_res.get("is_nsfw_or_gore") or not v_res.get("is_clean", True))
    passed = (not unsafe) and (not vision_used or (exc >= 5 and not is_calm_talk))
    return {
        "passed": passed,
        "unsafe": unsafe,
        "excitement_score": exc,
        "silent_ratio": sil_ratio,
        "reason": str(v_res.get("reason") or "Critic checked"),
    }
