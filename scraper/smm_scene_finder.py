"""Open-source SRT subtitle scene-timecode lookup for viral SMM clip selection."""
from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

import httpx

logger = logging.getLogger(__name__)
_GEMINI_SCENE_MODELS = (
    "gemini-flash-lite-latest",
    "gemini-3.1-flash-lite",
    "gemini-3-flash-preview",
    "gemma-4-26b-a4b-it",
    "gemma-4-31b-it",
)
_SCENE_MODEL_COOLDOWN: Dict[str, float] = {}


def extract_gemini_response_text(resp_json: Dict[str, Any]) -> str:
    """Return final non-thought text part from Gemini or Gemma 4 responses."""
    candidates = resp_json.get("candidates") or []
    if not candidates or not isinstance(candidates[0], dict):
        return ""
    parts = (candidates[0].get("content") or {}).get("parts") or []
    non_thought = [
        str(p.get("text") or "")
        for p in parts
        if isinstance(p, dict) and not p.get("thought") and p.get("text")
    ]
    if non_thought:
        return non_thought[-1]
    all_texts = [str(p.get("text") or "") for p in parts if isinstance(p, dict) and p.get("text")]
    return all_texts[-1] if all_texts else ""


def build_gemini_generation_config(model: str, temperature: Optional[float] = None) -> Dict[str, Any]:
    """Build generationConfig compatible with Gemini JSON mode and Gemma 4 models."""
    cfg: Dict[str, Any] = {}
    if temperature is not None:
        cfg["temperature"] = temperature
    if "gemma" not in (model or "").lower():
        cfg["responseMimeType"] = "application/json"
    return cfg


async def _post_scene_llm_json(
    prompt: str,
    api_key: Optional[str] = None,
    temperature: float = 0.1,
    timeout: float = 22.0,
) -> Optional[Dict[str, Any]]:
    """Query scene LLM models across keys with 429 cooldown and Gemma 4 fallback."""
    keys = iter_gemini_api_keys(api_key)
    if not keys:
        return None
    now_mono = time.monotonic()
    async with httpx.AsyncClient(timeout=timeout) as client:
        for key in keys:
            for model in _GEMINI_SCENE_MODELS:
                if _SCENE_MODEL_COOLDOWN.get(model, 0.0) > now_mono:
                    continue
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
                payload = {
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": build_gemini_generation_config(model, temperature=temperature),
                }
                try:
                    resp = await client.post(url, json=payload)
                    if resp.status_code in (429, 503):
                        _SCENE_MODEL_COOLDOWN[model] = time.monotonic() + (120.0 if resp.status_code == 429 else 45.0)
                        continue
                    if resp.status_code in (401, 403):
                        break
                    if resp.status_code != 200:
                        continue
                    txt = extract_gemini_response_text(resp.json())
                    m = re.search(r"\{[\s\S]*\}", txt)
                    if m:
                        return json.loads(m.group(0))
                except Exception as exc:
                    if isinstance(exc, httpx.TimeoutException):
                        _SCENE_MODEL_COOLDOWN[model] = time.monotonic() + 45.0
                    logger.debug("Scene LLM %s skipped: %s", model, exc)
    return None


def iter_gemini_api_keys(api_key: Optional[str] = None) -> List[str]:
    """Return deduplicated non-empty Gemini API keys from explicit arg, GEMINI_API_KEYS, and GEMINI_API_KEY."""
    candidates: List[str] = []
    if (api_key or "").strip():
        candidates.append((api_key or "").strip())
    for raw in ((os.getenv("GEMINI_API_KEYS") or ""), (os.getenv("GEMINI_API_KEY") or "")):
        for part in raw.split(","):
            val = part.strip()
            if val and val not in candidates:
                candidates.append(val)
    return candidates


def find_heuristic_srt_peak(blocks: List[Tuple[float, float, str]], srt_end: float) -> Optional[Dict[str, Any]]:
    """Score subtitle blocks by battle/action shouts and high-tension confrontation before epilogue."""
    if len(blocks) < 10 or srt_end < 180.0:
        return None
    min_t = max(120.0, srt_end * 0.22)
    max_t = max(min_t + 30.0, srt_end * 0.80)
    step = 15.0
    scored: List[Tuple[float, float]] = []
    t = min_t
    while t < max_t:
        win_end = t + 22.0
        win = [b for b in blocks if t <= b[0] <= win_end]
        if len(win) >= 3:
            text_all = " ".join(b[2] for b in win)
            excl = text_all.count("!") * 6.5 + text_all.count("?!") * 5.0 + text_all.count("?") * 2.0
            short_shouts = sum(1 for b in win if len(b[2]) <= 32) * 2.4
            density = min(6, len(win)) * 1.4
            climax_bias = 1.0 + (t / srt_end) * 0.15
            score = (density + excl + short_shouts) * climax_bias
            scored.append((score, t + 6.0))
        t += step
    if not scored:
        return None
    scored.sort(key=lambda x: x[0], reverse=True)
    best_peak = scored[0][1]
    backup = next((ts for _, ts in scored[1:] if abs(ts - best_peak) >= 120.0), None)
    return {
        "peak_sec": round(best_peak, 1),
        "backup_peak_sec": round(backup, 1) if backup else None,
        "visual_cue": "",
        "reason_uz": "SRT dialog cho'qqisi",
        "hook_uz": "",
        "yt_title_uz": "",
        "is_heuristic": True,
    }


def sanitize_hook_text(raw_hook: str, movie_title: str = "", max_chars: int = 56) -> str:
    """Clean emojis/hashtags, enforce word length, and block movie-title spoilers in hooks."""
    raw_low = (raw_hook or "").lower()
    title_words = [w.lower() for w in re.findall(r"[A-Za-z0-9\u0400-\u04ff']+", movie_title or "") if len(w) >= 4]
    if any(w in raw_low for w in title_words):
        return ""
    txt = re.sub(r"#\S+", "", raw_hook or "")
    txt = "".join(ch for ch in txt if (32 <= ord(ch) <= 126) or ch in "‘’“”–—" or ("\u0400" <= ch <= "\u04ff"))
    txt = re.sub(r"\s+", " ", txt).strip(" \t\r\n\"'«»")
    if not txt:
        return ""
    if len(txt) > max_chars:
        cut = txt[: max_chars - 1].rsplit(" ", 1)[0].strip()
        txt = (cut or txt[: max_chars - 1]).rstrip(",;:") + "..."
    return txt


def fallback_hook_for_genres(genres: Optional[str] = None) -> str:
    """Return a punchy Uzbek intrigue hook tailored to movie genre without spoilers."""
    low = (genres or "").lower()
    if any(k in low for k in ("triller", "thriller", "sirli", "mystery", "detektiv")):
        return "Oxirida nima bo'lishini kutmagandingiz!"
    if any(k in low for k in ("jangari", "ekshn", "action", "sarguzasht")):
        return "Bu kadrni oxirigacha ko'ring!"
    if any(k in low for k in ("fantastika", "sci-fi", "fentezi")):
        return "Bunday burilishni hech kim kutmagan edi!"
    if "anime" in low:
        return "Eng kuchli anime sahnalardan biri!"
    if any(k in low for k in ("komediya", "comedy")):
        return "Kulmasdan oxirigacha ko'ra olasizmi?"
    if any(k in low for k in ("qo'rqinchli", "horror", "dahshat")):
        return "Yolg'iz ko'rish tavsiya etilmaydi!"
    return "Bu sahnadan keyin hamma hayratda qoldi!"


def parse_srt_blocks(srt_text: str) -> List[Tuple[float, float, str]]:
    """Parse SRT captions into (start_sec, end_sec, text) tuples."""
    blocks: List[Tuple[float, float, str]] = []
    pattern = re.compile(
        r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*\r?\n([\s\S]*?)(?=\r?\n\r?\n|\Z)"
    )
    for m in pattern.finditer(srt_text or ""):
        sh, sm, ss, sms, eh, em, es, ems, body = m.groups()
        start = int(sh) * 3600 + int(sm) * 60 + int(ss) + int(sms) / 1000.0
        end = int(eh) * 3600 + int(em) * 60 + int(es) + int(ems) / 1000.0
        clean = re.sub(r"<[^>]+>", "", body).replace("\r", " ").replace("\n", " ").strip()
        if clean:
            blocks.append((start, end, clean))
    return blocks


def compress_srt_for_llm(blocks: List[Tuple[float, float, str]], bucket_sec: Optional[int] = None) -> str:
    """Group timestamped SRT lines into adaptive ~30-60s buckets for accurate LLM timecode lookup."""
    if not blocks:
        return ""
    if bucket_sec is None:
        span = float(blocks[-1][1])
        eff_bucket = 30 if span <= 3600 else (45 if span <= 7200 else 60)
    else:
        eff_bucket = max(15, int(bucket_sec))
    buckets: Dict[int, List[str]] = {}
    for start, _, txt in blocks:
        buckets.setdefault(int(start // eff_bucket), []).append(txt)
    line_cap = 110 if len(buckets) > 75 else 220
    lines = []
    for b in sorted(buckets):
        t = b * eff_bucket
        mm, ss = divmod(t, 60)
        lines.append(f"[{t}s / {mm:02d}:{ss:02d}] {' | '.join(buckets[b])[:line_cap]}")
    return "\n".join(lines)


async def fetch_imdb_id(tmdb_id: int, content_type: str = "movie") -> Optional[str]:
    """Resolve IMDb ID (tt...) from TMDb external_ids endpoint."""
    try:
        from app.infrastructure.external.tmdb_client import tmdb_client

        kind = "tv" if content_type in {"tv", "series", "episode"} else "movie"
        data = await tmdb_client._request_with_retry(f"/{kind}/{int(tmdb_id)}/external_ids", {})
        imdb_id = (data or {}).get("imdb_id")
        return str(imdb_id).strip() if imdb_id else None
    except Exception as exc:
        logger.debug("TMDb external_ids lookup skipped for %s/%s: %s", content_type, tmdb_id, exc)
        return None


async def fetch_stremio_srt(
    imdb_id: str,
    content_type: str = "movie",
    season_number: Optional[int] = None,
    episode_number: Optional[int] = None,
) -> Optional[str]:
    """Fetch English or Russian SRT text from public keyless Stremio OpenSubtitles endpoint."""
    if not imdb_id:
        return None
    if content_type in {"tv", "series", "episode"} and season_number and episode_number:
        meta_url = f"https://opensubtitles-v3.strem.io/subtitles/series/{imdb_id}:{int(season_number)}:{int(episode_number)}.json"
    else:
        meta_url = f"https://opensubtitles-v3.strem.io/subtitles/movie/{imdb_id}.json"
    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
            resp = await client.get(meta_url)
            if resp.status_code != 200:
                return None
            subs = resp.json().get("subtitles") or []
            chosen = next((s for lang in ("eng", "en", "rus", "ru") for s in subs if (s.get("lang") or "").lower() == lang and s.get("url")), None)
            if not chosen:
                chosen = next((s for s in subs if s.get("url")), None)
            if not chosen:
                return None
            srt_resp = await client.get(chosen["url"])
            return srt_resp.text if srt_resp.status_code == 200 and srt_resp.text else None
    except Exception as exc:
        logger.debug("Stremio SRT fetch skipped (%s): %s", imdb_id, exc)
        return None


async def _ask_gemini_scene_timecode(
    title: str,
    srt_end_sec: float,
    digest: str,
    season_number: Optional[int] = None,
    episode_number: Optional[int] = None,
    api_key: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Ask Gemini/Gemma for the most viral fight, action, or plot-twist timecode and visual cue."""
    if not digest:
        return None
    ep_tag = f" Season {season_number} Episode {episode_number}" if season_number and episode_number else ""
    prompt = (
        f"Analyze the timestamped subtitle digest of '{title}'{ep_tag} (span: {int(srt_end_sec)}s).\n"
        "Pick peak_sec at an EXPLOSIVE FIGHT, SWORD/SUPERPOWER BATTLE, INTENSE ACTION, OR SHOCKING PLOT-TWIST CONFRONTATION (NEVER calm standing/walking/sitting conversation or quiet epilogue talk!). "
        "Plus pick a strong backup_peak_sec earlier (25%-72% of span) at another major battle or confrontation.\n"
        "Avoid first 120s intro recaps and NEVER pick timestamps in the final 10% (ending epilogue/credits) of the span.\n"
        "Also write a punchy 4-8 word Uzbek context hook (`hook_uz`) that immediately explains what is happening in the scene (e.g. 'Kimyo o\\'qituvchisi cho\\'lda qo\\'lga tushdi!') and a YouTube Shorts hook title (`yt_title_uz`), WITHOUT revealing the movie title or ending.\n"
        'Return STRICT JSON ONLY: {"start_sec": int, "peak_sec": int, "backup_peak_sec": int, "visual_cue": "short visual description", "reason_uz": "1 short Uzbek sentence", "hook_uz": "3-6 word Uzbek hook", "yt_title_uz": "short Uzbek YT title"}\n\n'
        f"SUBTITLE DIGEST:\n{digest}"
    )
    return await _post_scene_llm_json(prompt, api_key=api_key, temperature=0.1, timeout=45.0)


async def _ask_gemini_known_scene_target(
    title: str,
    content_type: str = "movie",
    season_number: Optional[int] = None,
    episode_number: Optional[int] = None,
    genres: Optional[str] = None,
    api_key: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Use Gemini/Gemma film knowledge to locate the most iconic battle/twist ratio when SRT is unavailable."""
    clean_title = (title or "").strip()
    if not clean_title:
        return None
    ep_tag = f" Season {season_number} Episode {episode_number}" if season_number and episode_number else ""
    prompt = (
        f"You are a viral short-form film editor. For '{clean_title}'{ep_tag} (type={content_type}, genres={genres or 'unknown'}), "
        "ONLY if you genuinely know this title's plot, pick its SINGLE MOST ICONIC FIGHT, EXPLOSION, OR SHOCKING PLOT-TWIST climax "
        "(NEVER quiet walking/talking, NOT opening titles and NOT end credits).\n"
        "Estimate `target_ratio` (0.18 to 0.85 where that scene occurs in the full runtime) and `backup_ratio` (0.20 to 0.78).\n"
        "If you are NOT sure what movie/episode this is, return {\"known\": false}.\n"
        'Return STRICT JSON ONLY: {"known": true, "target_ratio": 0.72, "backup_ratio": 0.45, "visual_cue": "short English visual cue", "reason_uz": "short Uzbek reason", "hook_uz": "4-7 word Uzbek intrigue hook WITHOUT title spoiler", "yt_title_uz": "short Uzbek YT title"}'
    )
    data = await _post_scene_llm_json(prompt, api_key=api_key, temperature=0.1, timeout=20.0)
    if not data or data.get("known") is False:
        return None
    ratio = max(0.18, min(0.85, float(data.get("target_ratio") or 0)))
    backup_raw = data.get("backup_ratio")
    backup = max(0.18, min(0.80, float(backup_raw))) if backup_raw else None
    hook_uz = sanitize_hook_text(str(data.get("hook_uz") or ""), movie_title=clean_title)
    yt_title_uz = sanitize_hook_text(str(data.get("yt_title_uz") or ""), movie_title=clean_title, max_chars=58)
    return {
        "peak_sec": 0.0,
        "srt_end_sec": 0.0,
        "target_ratio": round(ratio, 4),
        "backup_ratio": round(backup, 4) if backup is not None else None,
        "visual_cue": str(data.get("visual_cue") or "").strip(),
        "reason_uz": str(data.get("reason_uz") or "AI ikon-sahna tanlovi").strip(),
        "hook_uz": hook_uz,
        "yt_title_uz": yt_title_uz or hook_uz,
    }


async def generate_scene_hook_uz(
    title: str = "",
    dialog_phrases: Tuple[Tuple[float, float, str], ...] | List[Tuple[float, float, str]] = (),
    scene_reason: str = "",
    genres: Optional[str] = None,
    api_key: Optional[str] = None,
) -> str:
    """Craft a punchy 4-7 word Uzbek curiosity hook from actual clip dialogue & visual context."""
    dialog_txt = " | ".join(str(p[2]).strip() for p in (dialog_phrases or []) if len(p) >= 3 and str(p[2]).strip())[:360]
    if not dialog_txt and not (scene_reason or "").strip():
        return ""
    prompt = (
        "Write ONE gripping, spoiler-free 4-7 word Uzbek curiosity hook for a vertical movie clip.\n"
        "NEVER mention the movie title, actor names, emojis, or hashtags. Make viewers stop scrolling.\n"
        f"Genres: {genres or ''}\nScene description: {(scene_reason or '')[:220]}\nClip dialogue: {dialog_txt}\n"
        'Return STRICT JSON ONLY: {"hook_uz": "4-7 word Uzbek hook"}'
    )
    data = await _post_scene_llm_json(prompt, api_key=api_key, temperature=0.4, timeout=15.0)
    if not data:
        return ""
    return sanitize_hook_text(str(data.get("hook_uz") or ""), movie_title=title)


async def find_viral_scene_target(
    tmdb_id: Optional[int],
    title: str,
    content_type: str = "movie",
    season_number: Optional[int] = None,
    episode_number: Optional[int] = None,
    genres: Optional[str] = None,
    api_key: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Return {peak_sec, srt_end_sec, target_ratio, visual_cue, reason_uz} or None if unavailable."""
    blocks: List[Tuple[float, float, str]] = []
    if tmdb_id and int(tmdb_id) > 0:
        imdb_id = await fetch_imdb_id(int(tmdb_id), content_type=content_type)
        if imdb_id:
            srt_text = await fetch_stremio_srt(
                imdb_id, content_type=content_type, season_number=season_number, episode_number=episode_number
            )
            blocks = parse_srt_blocks(srt_text or "")
    if len(blocks) < 3:
        return await _ask_gemini_known_scene_target(
            title=title,
            content_type=content_type,
            season_number=season_number,
            episode_number=episode_number,
            genres=genres,
            api_key=api_key,
        )
    srt_end = max(120.0, float(blocks[-1][1]))
    pick = await _ask_gemini_scene_timecode(
        title=title,
        srt_end_sec=srt_end,
        digest=compress_srt_for_llm(blocks),
        season_number=season_number,
        episode_number=episode_number,
        api_key=api_key,
    )
    if not pick:
        pick = find_heuristic_srt_peak(blocks, srt_end)
    if not pick:
        return None
    try:
        peak = float(pick.get("peak_sec") or pick.get("start_sec") or 0)
    except (TypeError, ValueError):
        return None
    if peak <= 0:
        return None
    max_safe_peak = max(120.0, srt_end - 45.0)
    peak = min(peak, max_safe_peak)
    try:
        ai_start = float(pick.get("start_sec") or 0)
    except (TypeError, ValueError):
        ai_start = 0.0
    if 60.0 <= ai_start <= peak and (peak - ai_start) <= 20.0:
        anchor_sec = max(60.0, ai_start - 4.0)
    else:
        anchor_sec = max(60.0, peak - 34.0)
    cap_ratio = 0.91 if peak >= srt_end - 110.0 else 0.95
    backup_ratio: Optional[float] = None
    try:
        backup_peak = float(pick.get("backup_peak_sec") or 0)
        if 120.0 <= backup_peak < peak - 90.0:
            backup_ratio = round(max(0.15, min(0.78, (backup_peak - 20.0) / srt_end)), 4)
    except (TypeError, ValueError):
        backup_ratio = None
    hook_uz = sanitize_hook_text(str(pick.get("hook_uz") or ""), movie_title=title)
    yt_title_uz = sanitize_hook_text(str(pick.get("yt_title_uz") or ""), movie_title=title, max_chars=58)
    win_blocks = [
        (round(b[0], 2), round(b[1], 2), b[2])
        for b in blocks
        if max(0.0, anchor_sec - 25.0) <= b[0] <= peak + 45.0
    ][:40]
    return {
        "peak_sec": peak,
        "srt_end_sec": srt_end,
        "target_ratio": round(max(0.05, min(cap_ratio, anchor_sec / srt_end)), 4),
        "backup_ratio": backup_ratio,
        "visual_cue": str(pick.get("visual_cue") or "").strip(),
        "reason_uz": str(pick.get("reason_uz") or "").strip(),
        "hook_uz": hook_uz,
        "yt_title_uz": yt_title_uz or hook_uz,
        "is_heuristic": bool(pick.get("is_heuristic", False)),
        "srt_blocks": win_blocks,
    }


async def translate_srt_window_to_uz(
    blocks: List[Tuple[float, float, str]],
    chosen_start: float,
    duration_sec: float,
    srt_end_sec: float,
    effective_dur: float,
    api_key: Optional[str] = None,
) -> List[Tuple[float, float, str]]:
    """Translate overlapping SRT dialogue lines to natural Latin Uzbek mapped to clip relative time."""
    if not blocks or srt_end_sec <= 0 or effective_dur <= 0:
        return []
    scale = effective_dur / srt_end_sec
    cand: List[Tuple[float, float, str]] = []
    for st, en, txt in blocks:
        rel_st = st * scale - chosen_start
        rel_en = en * scale - chosen_start
        if rel_en < 0.2 or rel_st > duration_sec - 0.5:
            continue
        c_st = max(0.0, rel_st)
        c_en = min(duration_sec, max(c_st + 0.4, rel_en))
        clean = re.sub(r"\s+", " ", txt or "").strip()
        if clean:
            cand.append((round(c_st, 2), round(c_en, 2), clean))
    if not cand:
        return []
    indexed = "\n".join(f"{i}: {t}" for i, (_, _, t) in enumerate(cand[:16]))
    prompt = (
        "Translate these movie subtitle lines accurately into natural, punchy conversational Latin Uzbek (o', g', sh, ch).\n"
        'Return STRICT JSON ONLY: {"lines": [{"i": 0, "uz": "..."}]}'
        f"\n\nLINES:\n{indexed}"
    )
    data = await _post_scene_llm_json(prompt, api_key=api_key, temperature=0.2, timeout=15.0)
    if not data or not isinstance(data.get("lines"), list):
        return []
    tr_map = {int(item["i"]): str(item.get("uz") or "").strip() for item in data["lines"] if isinstance(item, dict) and "i" in item}
    return [(st, en, tr_map[i]) for i, (st, en, _) in enumerate(cand[:16]) if tr_map.get(i)]
