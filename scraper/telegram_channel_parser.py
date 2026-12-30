"""Universal Telegram Donor Channel Parser (Forward-Only, Zero-Download)."""
from __future__ import annotations

import html
import json
import logging
import os
import re
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Any

from scraper.smart_enricher import enrich_movie_smart
from scraper.title_cleaner import clean_scraped_title

logger = logging.getLogger(__name__)

_TRASH_RE = re.compile(
    r"\b(?:treyler|trailer|tizer|teaser|anons|tez\s+kunda|obuna\s+bo['ʻ`]ling|reklama|трейлер|тизер|анонс)\b",
    re.IGNORECASE,
)
_BAD_RIP_RE = re.compile(
    r"(?<![A-Za-z0-9'’ʻ`])(?:camrip|hdcam|hdts|telesync|telecine|dvdscr|screener|cam|ts)(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_UZ_SUPERLATIVE_ENG_RE = re.compile(
    r"\beng\s+(?:sara|yaxshi|yangi|zo['ʻ`’]?r|mashhur|so['ʻ`’]?nggi|katta|kulgili|qiziq|ko['ʻ`’]?p|baland|chiroyli)\b",
    re.IGNORECASE,
)
_LANG_LINE_RE = re.compile(r"(?:Til|Тил|Язык|Audio|Озвучка)\s*[:\-]\s*(.+)", re.IGNORECASE)
_SEASON_RE = re.compile(
    r"(?:(?<![A-Za-z0-9])(\d{1,2})[^\S\r\n]*[-_]?[^\S\r\n]*(?:mavsum|fasl|season|сезон)\b|"
    r"\b(?:mavsum|fasl|season|сезон)[^\S\r\n]*[:\-]?[^\S\r\n]*(\d{1,2})(?![A-Za-z0-9])|"
    r"(?<![A-Za-z0-9])S(\d{1,2})(?=[^\S\r\n]*E\d|[^A-Za-z0-9]|$)|"
    r"(?<![A-Za-z0-9])(\d{1,2})x\d{1,3}(?![A-Za-z0-9]))",
    re.IGNORECASE,
)
_EPISODE_PREFIX_RE = re.compile(
    r"(?:(?<![A-Za-z0-9])(?:S\d{1,2}[^\S\r\n]*)?E(?:p(?:isode)?)?\.?[^\S\r\n]*[:\-]?[^\S\r\n]*(\d{1,3})(?![A-Za-z0-9])|"
    r"\b(?:qism(?:i)?|seriya(?:si)?|серия|қисм|кисм)[^\S\r\n]*[:\-]?[^\S\r\n]*(\d{1,3})(?![A-Za-z0-9])|"
    r"(?<![A-Za-z0-9])\d{1,2}x(\d{1,3})(?![A-Za-z0-9]))",
    re.IGNORECASE,
)
_EPISODE_SUFFIX_RE = re.compile(
    r"(?<![A-Za-z0-9])(\d{1,3})[^\S\r\n]*[-_]?[^\S\r\n]*(?:qism(?:i)?|seriya(?:si)?|серия|қисм|кисм|ep(?:isode)?)(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_EPISODE_RE = re.compile(
    f"(?:{_EPISODE_PREFIX_RE.pattern}|{_EPISODE_SUFFIX_RE.pattern})",
    re.IGNORECASE,
)
_BARE_EP_FILE_RE = re.compile(r"(?:^|[\s\-_\[(/])(\d{1,3})(?:\s*[\[\(]|$)", re.IGNORECASE)
_PROMO_PREFIX_RE = re.compile(
    r"^(?:eng\s+(?:yaxshi|sara|zo['ʻ`’]?r|yangi|mashhur)\s*(?:koreys|xitoy|turk|hind)?\s*(?:dorama|serial|film|kino)?\s*[!:\-–—|]*\s*)+",
    re.IGNORECASE,
)
_QUALITY_RE = re.compile(r"(?<![A-Za-z0-9])(4K|2160p|1080p|720p|480p|360p|240p)(?![A-Za-z0-9])", re.IGNORECASE)
_NOMI_RE = re.compile(r"(?:🎬|🎥|🍿)?\s*(?:Nomi|Nomlanishi|Title)\s*[:\-]\s*(.+)", re.IGNORECASE)
_YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-3]\d)\b")
_ONLY_EP_RE = re.compile(
    r"^\s*(?:\d+\s*[-_,.\s]*(?:fasl|mavsum|season|сезон)\s*)?(?:\d+\s*[-_,.\s]*(?:qism|seriya|серия|қисм|кисм|ep(?:isode)?)|S\d+E\d+)\s*$",
    re.IGNORECASE,
)
_ANIME_TAG_RE = re.compile(r"(?:^|[\s#|/(\[])(?:anime|аниме)\b", re.IGNORECASE)
_DORAMA_TAG_RE = re.compile(
    r"(?:^|[\s#|/(\[])(?:dorama|дорама|kdrama|k-drama|cdrama|c-drama|koreys|xitoy)\b",
    re.IGNORECASE,
)
_CARTOON_TAG_RE = re.compile(
    r"(?:^|[\s#|/(\[])(?:multfilm|multserial|multik|мультфильм|мультсериал|animatsiya|анимация|cartoon)\b",
    re.IGNORECASE,
)
_CATEGORY_GENRE_HINTS: dict[str, str] = {
    "anime": "Anime",
    "multfilm": "Multfilm, Animatsiya",
    "dorama": "Dorama",
}


def _detect_category_hint(raw_text: str, media_type_hint: str) -> str | None:
    hint = (media_type_hint or "auto").strip().lower()
    if hint == "cartoon":
        return "multfilm"
    if hint in ("anime", "dorama", "multfilm"):
        return hint
    if _ANIME_TAG_RE.search(raw_text or ""):
        return "anime"
    if _DORAMA_TAG_RE.search(raw_text or ""):
        return "dorama"
    if _CARTOON_TAG_RE.search(raw_text or ""):
        return "multfilm"
    return None


def _strip_channel_noise(raw: str) -> str:
    txt = re.sub(r"@[A-Za-z0-9_]+", " ", raw or "")
    txt = re.sub(r"https?://\S+", " ", txt)
    txt = re.sub(r"#\S+", " ", txt)
    txt = re.sub(r'[\*\_\`\~\[\]\"«»„“”🎬🎥🍿📹❤️📂🎞🇺🇿🌍⚔📥🔍➺➜➤►▶]+|\'\'+', " ", txt)
    txt = re.sub(r"\((?:дублированный|озвучка|sub|uzb|rus|eng|\d+\s*(?:mavsum|fasl|season|сезон))[^)]*\)", " ", txt, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", txt).strip().strip("'\"")


def _detect_language(raw: str) -> str:
    cleaned = re.sub(r"@[A-Za-z0-9_]+|https?://\S+", " ", raw or "")
    m_line = _LANG_LINE_RE.search(cleaned)
    if m_line:
        line_val = m_line.group(1).lower()
        if re.search(r"\b(?:subtitr(?:li|da)?|subtitles?|sub|субтитр(?:ы|и)?|титр)\b", line_val):
            return "Subtitr"
        if re.search(r"\b(?:o['ʻ`’]?zbek(?:cha| tilida)?|uzbek(?:cha)?|uzb|ўзбек(?:ча)?|узб)\b", line_val):
            return "O'zbekcha"
        if re.search(r"\b(?:rus(?:cha| tilida|skiy)?|рус(?:ский|ская|ча)?|дубляж|russian)\b", line_val):
            return "Ruscha"
        if re.search(r"\b(?:ingliz(?:cha| tilida)?|english|eng|инглиз(?:ча)?)\b", line_val):
            return "Inglizcha"

    normalized = _UZ_SUPERLATIVE_ENG_RE.sub(" ", cleaned)
    normalized = re.sub(r"[_.\[\]()|/\\]+", " ", normalized).lower()
    if re.search(r"\b(?:subtitr(?:li|da)?|subtitles?|субтитр(?:ы|и)?)\b", normalized):
        return "Subtitr"
    if re.search(r"\b(?:o['ʻ`’]?zbek(?:cha| tilida)?|uzbek(?:cha)?|uzb|ўзбек(?:ча)?)\b", normalized):
        return "O'zbekcha"
    if re.search(r"\b(?:rus(?:cha| tilida|skiy)?|рус(?:ский|ская|ча)?|дубляж|озвучка)\b", normalized):
        return "Ruscha"
    if re.search(r"\b(?:ingliz(?:cha| tilida)?|english|eng|инглиз(?:ча)?)\b", normalized):
        return "Inglizcha"
    return "O'zbekcha"


def parse_channel_video_post(
    text: str = "",
    filename: str = "",
    duration_sec: int = 0,
    *,
    media_type_hint: str = "auto",
    min_year: int | None = None,
    file_size_bytes: int = 0,
) -> dict[str, Any]:
    """Parse caption + filename metadata from a Telegram channel video post."""
    raw_text = unicodedata.normalize("NFKC", text or "").strip()
    raw_file = unicodedata.normalize("NFKC", filename or "").strip()
    file_stem = re.sub(r"\.[A-Za-z0-9]{2,4}$", "", raw_file)
    combined = f"{raw_text}\n{raw_file}".strip()
    rip_check_text = re.sub(r"@[A-Za-z0-9_]+|https?://\S+", " ", f"{raw_text}\n{file_stem}")

    allow_ts = os.getenv("ALLOW_TS_LEAKS", "false").strip().lower() in {"1", "true", "yes", "on"}
    leak_quality: str | None = None
    bad_rip_m = _BAD_RIP_RE.search(rip_check_text)
    if bad_rip_m:
        if not allow_ts:
            return {"skip_reason": "camrip_or_ts"}
        tok = bad_rip_m.group(0).lower()
        leak_quality = "CAMRip" if "cam" in tok else "TS"
    if (duration_sec and duration_sec < 120) or (_TRASH_RE.search(combined) and (not duration_sec or duration_sec < 2400)):
        return {"skip_reason": "trash_or_trailer"}

    season_m = _SEASON_RE.search(combined)
    ep_m = _EPISODE_PREFIX_RE.search(combined) or _EPISODE_SUFFIX_RE.search(combined)
    season_num = int(next(g for g in season_m.groups() if g)) if season_m else None
    ep_num = int(next(g for g in ep_m.groups() if g)) if ep_m else None
    if ep_num is None and media_type_hint in ("dorama", "series", "anime") and file_stem:
        clean_stem = re.sub(r"\b(?:19\d{2}|20\d{2}|4k|2160p|1080p|720p|480p|360p|240p)\b", " ", file_stem, flags=re.I).strip()
        if re.fullmatch(r"\d{1,3}", clean_stem):
            cand_ep = int(clean_stem)
            if 1 <= cand_ep <= 200:
                ep_num = cand_ep
        else:
            bare_m = re.search(r"[-_]\s*(\d{1,3})(?:\s*[\[\(]|$)", clean_stem)
            if bare_m:
                cand_ep = int(bare_m.group(1))
                if 1 <= cand_ep <= 200:
                    ep_num = cand_ep

    is_episodic = season_num is not None or ep_num is not None
    if media_type_hint in ("movie", "series"):
        mtype = media_type_hint
    elif media_type_hint == "dorama" and not is_episodic and duration_sec and duration_sec < 2400:
        mtype = "series"
    else:
        mtype = "series" if is_episodic else "movie"
    category_hint = _detect_category_hint(combined, media_type_hint)

    if mtype == "movie" and duration_sec and duration_sec < 2400:
        return {"skip_reason": "too_short_for_movie"}

    nomi_m = _NOMI_RE.search(raw_text)
    if nomi_m:
        title_line = nomi_m.group(1).split("\n")[0].strip()
    else:
        lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip() and not re.match(r"^(?:@|#|http|davlat|sifat|til|janr|yil|hajm)", ln.strip(), re.I)]
        title_line = lines[0] if lines else raw_file.rsplit(".", 1)[0].replace("_", " ")

    stripped_line = _strip_channel_noise(title_line)
    stripped_line = _PROMO_PREFIX_RE.sub("", stripped_line).strip(" .,:;-–—!")
    extracted_orig_title: str | None = None
    paren_m = re.search(r"\(([^()]{2,80})\)", stripped_line)
    if paren_m:
        p_txt = paren_m.group(1).strip()
        p_low = p_txt.lower()
        is_meta_paren = bool(
            re.fullmatch(r"\d{1,4}(?:\s*[-–]\s*\d{1,4})?", p_txt)
            or re.search(
                r"\b(?:o'?zbek|uzbek|ozbek|tilida|professional|fasl|mavsum|sezon|season|qism|seriya|ep|1080p?|720p?|480p?|360p?|240p?|4k|2160p|hd|fhd|uhd|web-?dl|bluray|hdr|camrip|hdts|ts|subtitr|dublyaj|rus|ruscha|ingliz|inglizcha)\b",
                p_low,
            )
        )
        if not is_meta_paren and re.search(r"[A-Za-zА-Яа-яЁё]", p_txt):
            extracted_orig_title = p_txt
            stripped_line = (stripped_line[:paren_m.start()] + " " + stripped_line[paren_m.end():]).strip()
            stripped_line = re.sub(r"\s+", " ", stripped_line).strip(" .,:;-–—!")
    if mtype != "movie":
        stripped_line = _SEASON_RE.sub(" ", stripped_line)
        stripped_line = _EPISODE_PREFIX_RE.sub(" ", stripped_line)
        stripped_line = _EPISODE_SUFFIX_RE.sub(" ", stripped_line)
        stripped_line = re.sub(r"\s+", " ", stripped_line).strip(" .,:;-–—!")
    if _ONLY_EP_RE.match(_strip_channel_noise(title_line)) or not stripped_line:
        final_title = ""
        clean_res = {"title": "", "year": None}
    else:
        clean_res = clean_scraped_title(stripped_line, raw_file)
        cand = (clean_res.get("title") or stripped_line).strip(" .,:;-–—!")
        final_title = "" if (not cand or (ep_num is not None and cand.isdigit())) else cand
    year = clean_res.get("year")
    if year is None:
        ym = _YEAR_RE.search(combined)
        if ym:
            year = int(ym.group(1))

    max_yr = datetime.now(timezone.utc).year + 1
    if year and (year < 1950 or year > max_yr):
        year = None
    if min_year and year and year < int(min_year):
        return {"skip_reason": f"year_below_min:{year}"}

    qual_m = _QUALITY_RE.search(combined)
    quality = qual_m.group(1).upper() if qual_m else None
    if quality == "4K":
        quality = "4K"
    elif quality:
        quality = quality.lower()
    if leak_quality:
        quality = leak_quality

    janr_m = re.search(r"(?:^|\n)\s*[^\w\n]*(?:janr(?:i)?|жанр)\s*[:\-–—]\s*([^\n]+)", raw_text, re.IGNORECASE)
    parsed_genres = janr_m.group(1).strip(" .,:;") if janr_m else None
    source_genres = parsed_genres or (_CATEGORY_GENRE_HINTS.get(category_hint) if category_hint else None)

    return {
        "title": final_title,
        "original_title": extracted_orig_title,
        "year": year,
        "media_type": mtype,
        "category_hint": category_hint,
        "source_genres": source_genres,
        "raw_text": raw_text,
        "season_number": season_num or (1 if ep_num is not None else None),
        "season_explicit": bool(season_m),
        "episode_number": ep_num,
        "quality": quality,
        "language": _detect_language(combined),
        "duration_minutes": max(1, round(duration_sec / 60)) if duration_sec else None,
        "duration_seconds": int(duration_sec or 0) or None,
        "file_size_bytes": int(file_size_bytes or 0) or None,
        "skip_reason": None,
    }


def classify_movie_runtime_fit(duration_min: float | None, tmdb_runtime_min: float | None) -> str:
    """Classify movie duration fit vs TMDb runtime: 'ok' (<=10%), 'vision_fallback' (10-30%, >=50m, >=65%), or 'mismatch'."""
    if not duration_min or not tmdb_runtime_min or duration_min <= 0 or tmdb_runtime_min <= 0:
        return "ok"
    dur = float(duration_min)
    rt = float(tmdb_runtime_min)
    diff = abs(dur - rt)
    if diff <= max(rt * 0.10, 5.0):
        return "ok"
    if dur >= 50.0 and dur >= rt * 0.65 and diff <= max(rt * 0.30, 5.0):
        return "vision_fallback"
    return "mismatch"


def _is_movie_runtime_compatible(duration_min: int | None, tmdb_runtime_min: int | None) -> bool:
    return classify_movie_runtime_fit(duration_min, tmdb_runtime_min) == "ok"


def resolve_series_post_context(parsed: dict[str, Any], prev_series_ctx: dict[str, Any] | None) -> dict[str, Any]:
    """Carry title/year/season across sequential adjacent episode posts with strict progression checks."""
    if not prev_series_ctx or parsed.get("skip_reason"):
        return parsed
    title = (parsed.get("title") or "").strip()
    if title or parsed.get("episode_number") is None:
        return parsed

    cur_mid = parsed.get("msg_id")
    prev_mid = prev_series_ctx.get("msg_id")
    if cur_mid is not None and prev_mid is not None and abs(int(cur_mid) - int(prev_mid)) > 5:
        return parsed

    cur_s = int(parsed.get("season_number") or prev_series_ctx.get("season_number") or 1)
    prev_s = int(prev_series_ctx.get("season_number") or 1)
    cur_ep = int(parsed["episode_number"])
    prev_ep = prev_series_ctx.get("episode_number")
    if prev_ep is not None:
        prev_ep_int = int(prev_ep)
        same_season_next = cur_s == prev_s and prev_ep_int <= cur_ep <= prev_ep_int + 2
        next_season_ep1 = cur_s == prev_s + 1 and cur_ep == 1
        if not (same_season_next or next_season_ep1):
            return parsed

    merged = dict(parsed)
    merged["title"] = prev_series_ctx.get("title") or title
    merged["year"] = merged.get("year") or prev_series_ctx.get("year")
    merged["season_number"] = cur_s
    merged["media_type"] = "series"
    return merged


async def _resolve_telethon_entity(client: Any, channel_ref: str) -> Any:
    invite_m = re.search(r"(?:\+|joinchat/)([A-Za-z0-9_-]+)$", str(channel_ref or "").strip(), re.I)
    if invite_m:
        from telethon.tl.functions.messages import CheckChatInviteRequest, ImportChatInviteRequest
        from telethon.tl.types import ChatInviteAlready

        inv_hash = invite_m.group(1)
        checked = await client(CheckChatInviteRequest(inv_hash))
        if isinstance(checked, ChatInviteAlready):
            return checked.chat
        res = await client(ImportChatInviteRequest(inv_hash))
        return res.chats[0]
    target = int(channel_ref) if re.match(r"^-?\d+$", str(channel_ref).strip()) else str(channel_ref).strip().lstrip("@")
    return await client.get_entity(target)


def _is_video_msg(msg: Any) -> bool:
    if getattr(msg, "video", None):
        return True
    f = getattr(msg, "file", None)
    if not f:
        return False
    mime = (getattr(f, "mime_type", None) or "").lower()
    name = (getattr(f, "name", None) or "").lower()
    return mime.startswith("video/") or name.endswith((".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v"))


async def probe_donor_channel(channel_ref: str) -> dict[str, Any]:
    """Connect via catalog Telethon session, inspect noforwards policy and recent video count."""
    from scraper.catalog_worker import _build_telethon_client

    client = _build_telethon_client()
    await client.connect()
    try:
        if not await client.is_user_authorized():
            raise RuntimeError("Catalog Telethon session avtorizatsiyadan o'tmagan")
        entity = await _resolve_telethon_entity(client, channel_ref)
        forwards_allowed = not bool(getattr(entity, "noforwards", False))
        raw_id = int(getattr(entity, "id", 0) or 0)
        chat_id = raw_id if raw_id < 0 else (int(f"-100{raw_id}") if raw_id else None)
        sample_videos = 0
        async for msg in client.iter_messages(entity, limit=25):
            if _is_video_msg(msg):
                sample_videos += 1
        return {
            "telegram_chat_id": chat_id,
            "title": getattr(entity, "title", None) or str(channel_ref),
            "forwards_allowed": forwards_allowed,
            "sample_videos": sample_videos,
            "last_status": "ready" if forwards_allowed else "noforwards",
        }
    finally:
        await client.disconnect()


async def _safe_delete_storage(client: Any, storage_id: int, msg_id: int | None) -> None:
    if not msg_id:
        return
    try:
        await client.delete_messages(storage_id, [int(msg_id)])
    except Exception:
        pass


async def _verify_vision_match(
    client: Any,
    storage_msg: Any,
    title: str,
    *,
    kind: str,
    season_number: int | None = None,
    episode_number: int | None = None,
    original_title: str | None = None,
    title_en: str | None = None,
    release_year: int | None = None,
    strict_identity: bool = False,
) -> None:
    from app.core.gemini_keys import resolve_gemini_keys

    if os.getenv("APP_ENV") == "testing" or not resolve_gemini_keys("vision"):
        return
    from scraper.autopilot_vision_gate import verify_autopilot_media_vision
    from scraper.video_verifier import VideoVerifier

    v_kind = "series" if kind == "episode" else "movie"
    alt_eng = str(original_title or title_en or "").strip()
    base_t = str(title or "").strip()
    if alt_eng and alt_eng.lower() != base_t.lower():
        vision_title = f"{base_t} ({alt_eng}, {int(release_year)})" if release_year else f"{base_t} ({alt_eng})"
    elif release_year:
        vision_title = f"{base_t} ({int(release_year)})"
    else:
        vision_title = base_t
    aliases = list(dict.fromkeys(str(x).strip() for x in (base_t, original_title, title_en) if x and str(x).strip()))
    v_ok, v_err = await verify_autopilot_media_vision(
        client=client,
        verifier=VideoVerifier(),
        storage_msg=storage_msg,
        title=vision_title,
        kind=v_kind,
        season_number=season_number,
        episode_number=episode_number,
        num_frames=4,
        chunk_size_mb=18,
        expected_aliases=aliases,
        strict_identity=strict_identity,
    )
    if not v_ok:
        err_str = str(v_err or "vision_mismatch")
        if err_str.startswith("vision_unavailable:"):
            raise ValueError(err_str)
        raise ValueError(f"vision_mismatch:{err_str}")


async def _probe_duration_with_ffprobe(client: Any, msg: Any) -> int | None:
    """Read real duration from the first 4MB via ffprobe when Telegram omits document duration."""
    if client is None or msg is None or not getattr(msg, "media", None):
        return None
    import asyncio
    import shutil
    import tempfile

    if not shutil.which("ffprobe"):
        return None
    media = getattr(msg.media, "document", msg.media)
    tmp_path = None
    try:
        fd, tmp_path = tempfile.mkstemp(prefix="donor_dur_", suffix=".mkv")
        written = 0
        with os.fdopen(fd, "wb") as fp:
            async for chunk in client.iter_download(media, limit=4 * 1024 * 1024):
                fp.write(chunk)
                written += len(chunk)
                if written >= 4 * 1024 * 1024:
                    break
        if written < 1024:
            return None
        proc = await asyncio.create_subprocess_exec(
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            tmp_path,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=8.0)
        val = float((out or b"").decode("utf-8", errors="ignore").strip() or "0")
        return int(round(val)) if val > 0 else None
    except Exception:
        return None
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


async def _extract_video_duration_sec(
    client: Any,
    msg: Any,
    sent_msg: Any,
    *,
    parsed: dict[str, Any],
    meta: dict[str, Any],
    kind: str,
) -> int | None:
    """Resolve video duration from Telegram attributes, ffprobe header probe, or verified episode runtime."""
    from scraper.telethon_moderator_pipeline import extract_message_duration

    for cand in (sent_msg, msg):
        dur = extract_message_duration(cand)
        if dur and int(dur) > 0:
            return int(dur)
    existing = parsed.get("duration_seconds")
    if existing and int(existing) > 0:
        return int(existing)
    probed = await _probe_duration_with_ffprobe(client, sent_msg or msg)
    if probed and int(probed) > 0:
        return int(probed)
    fsize = int(parsed.get("file_size_bytes") or 0)
    rt_min = meta.get("runtime")
    if kind == "episode" and fsize >= 25_000_000 and rt_min and int(rt_min) > 0:
        return int(rt_min) * 60
    return None


async def _run_post_upload_gates(
    db: Any,
    *,
    kind: str,
    bot_file_id: str,
    storage_msg_id: int,
    parsed: dict[str, Any],
    meta: dict[str, Any],
    allow_replace: bool = False,
) -> None:
    from app.core.admission_gate import check_file_belongs_to_multiple_titles, final_check

    multi_defect = await check_file_belongs_to_multiple_titles(
        session=db, telegram_file_id=bot_file_id, storage_channel_message_id=storage_msg_id
    )
    if multi_defect:
        raise ValueError(multi_defect.get("message") or "duplicate_storage_file")

    dur_val = parsed.get("duration_seconds") or ((parsed.get("duration_minutes") or 0) * 60) or None
    if not dur_val:
        dur_val = None
    payload = {
        "telegram_file_id": bot_file_id,
        "storage_channel_message_id": storage_msg_id,
        "language": parsed["language"],
        "duration": dur_val,
        "file_size": parsed.get("file_size_bytes"),
        "season_number": parsed.get("season_number"),
        "episode_number": parsed.get("episode_number"),
    }
    meta_for_gate: dict[str, Any] = {"runtime": meta.get("runtime"), "duration": dur_val}
    if meta.get("runtime_tolerance_percent"):
        meta_for_gate["runtime_tolerance_percent"] = int(meta["runtime_tolerance_percent"])
    sc = _build_season_counts_map(meta.get("tmdb_seasons") or meta.get("season_counts"))
    s_cur = parsed.get("season_number")
    if kind == "episode" and s_cur is not None and int(s_cur) in sc:
        meta_for_gate["tmdb_season_episode_count"] = sc[int(s_cur)]
    ok, defects = final_check(kind, payload, meta_for_gate, allow_replace=allow_replace)
    if not ok:
        raise ValueError("; ".join(d.get("code", "invalid") for d in defects))


def _format_dur_uz(seconds: int | None) -> str:
    if not seconds or int(seconds) <= 0:
        return ""
    total_min = int(round(int(seconds) / 60))
    hours, mins = divmod(total_min, 60)
    return f"{hours}s {mins}d" if hours else f"{mins}d"


def _build_donor_indexed_reply(
    *,
    title: str,
    year: int | None = None,
    is_series: bool = False,
    season_number: int | None = None,
    episode_number: int | None = None,
    code_label: str = "",
    primary_code: str = "",
    series_id: int | None = None,
    language: str = "O'zbekcha",
    duration_sec: int | None = None,
    storage_msg_id: int | None = None,
    media_id: int | None = None,
    bot_username: str = "MediaPlusOfficialBot",
    website_url: str = "https://kinochi-project-alpha.vercel.app",
) -> str:
    esc_title = html.escape(str(title or "Noma'lum"))
    esc_lang = html.escape(str(language or "O'zbekcha"))
    uname = (bot_username or "MediaPlusOfficialBot").strip().lstrip("@")
    if uname == "kinochi_mvp_bot":
        uname = "MediaPlusOfficialBot"
    site_base = (website_url or "https://kinochi-project-alpha.vercel.app").rstrip("/")
    dur_txt = _format_dur_uz(duration_sec)

    if is_series:
        ep_num = int(episode_number or 1)
        s_num = int(season_number or 1)
        ep_code = str(primary_code or code_label or "")
        meta_parts = []
        if dur_txt:
            meta_parts.append(f"⏱ <b>Davomiyligi:</b> {dur_txt}")
        meta_parts.append(f"💾 <b>Til:</b> {esc_lang}")
        if storage_msg_id:
            meta_parts.append(f"📦 <b>Storage:</b> #{storage_msg_id}")
        links = [f'<a href="https://t.me/{html.escape(uname)}?start={html.escape(ep_code)}">Botda ochish</a>']
        if series_id:
            links.append(f'<a href="{html.escape(site_base)}/series/{series_id}">Saytda ko\'rish</a>')
        return "\n".join([
            f"✅ <b>{ep_num}-qism</b> saqlandi va indekslandi.",
            f"📺 <b>{esc_title}</b> ({s_num}-mavsum)",
            f"🔑 <b>Qism kodi:</b> <code>{html.escape(ep_code)}</code>  •  <b>Serial:</b> <code>s_{series_id}</code>",
            "  •  ".join(meta_parts),
            "🔗 " + "  •  ".join(links),
        ])

    year_part = f" ({int(year)})" if year else ""
    short_p = str(primary_code or "").strip()
    full_c = str(code_label or short_p).strip()
    if "(" in full_c:
        code_html = html.escape(full_c)
    elif short_p and full_c and short_p != full_c:
        code_html = f"<code>{html.escape(short_p)}</code> (<code>{html.escape(full_c)}</code>)"
    else:
        code_html = f"<code>{html.escape(short_p or full_c)}</code>"
    meta_parts = []
    if dur_txt:
        meta_parts.append(f"⏱ <b>Davomiyligi:</b> {dur_txt}")
    meta_parts.append(f"💾 <b>Til:</b> {esc_lang}")
    storage_parts = []
    if storage_msg_id:
        storage_parts.append(f"📦 <b>Storage:</b> #{storage_msg_id}")
    if media_id:
        storage_parts.append(f"🆔 <b>ID:</b> #{media_id}")
    links = [f'<a href="https://t.me/{html.escape(uname)}?start={html.escape(short_p or full_c)}">Botda ochish</a>']
    if short_p or full_c:
        links.append(f'<a href="{html.escape(site_base)}/movie/{html.escape(short_p or full_c)}">Saytda ko\'rish</a>')
    lines = [
        "✅ <b>Kino videosi saqlandi va indekslandi.</b>",
        f"🎬 <b>{esc_title}</b>{year_part}",
        f"🔑 <b>Kod:</b> {code_html}",
        "  •  ".join(meta_parts),
    ]
    if storage_parts:
        lines.append("  •  ".join(storage_parts))
    lines.append("🔗 " + "  •  ".join(links))
    return "\n".join(lines)


async def _send_topic_indexed_via_bot(chat_id: int, topic_id: int | None, reply_to_msg_id: int, text_html: str) -> bool:
    try:
        from app.core.config import settings as _cfg

        token = (getattr(_cfg, "BOT_TOKEN", "") or os.getenv("BOT_TOKEN", "") or "").strip()
        if not token:
            logger.warning("Donor topic Bot API reply skipped: BOT_TOKEN empty")
            return False
        import httpx

        base_payload: dict[str, Any] = {
            "chat_id": int(chat_id),
            "text": text_html,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if topic_id:
            base_payload["message_thread_id"] = int(topic_id)
        async with httpx.AsyncClient(timeout=10.0) as http:
            r = await http.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={**base_payload, "reply_to_message_id": int(reply_to_msg_id)},
            )
            if r.status_code == 200 and bool((r.json() or {}).get("ok")):
                return True
            if r.status_code == 400 and topic_id:
                r2 = await http.post(f"https://api.telegram.org/bot{token}/sendMessage", json=base_payload)
                if r2.status_code == 200 and bool((r2.json() or {}).get("ok")):
                    return True
                logger.warning("Donor topic Bot API fallback failed (%s): %s", r2.status_code, r2.text[:200])
                return False
            logger.warning("Donor topic Bot API reply failed (%s): %s", r.status_code, r.text[:200])
            return False
    except Exception as exc:
        logger.warning("Donor topic Bot API reply error: %s", exc)
        return False


async def _ensure_and_send_topic(
    client: Any,
    title: str,
    year: int | None,
    media_to_send: Any,
    caption: str,
    *,
    existing_chat_id: int | None = None,
    existing_topic_id: int | None = None,
    is_series: bool = False,
    code_label: str | None = None,
    reply_html: str | None = None,
) -> tuple[int | None, int | None]:
    from scraper.config import AUTO_TOPIC_CHAT_ID

    topic_chat = int(existing_chat_id or os.getenv("AUTO_TOPIC_CHAT_ID") or AUTO_TOPIC_CHAT_ID or "0")
    if not topic_chat:
        return None, None
    try:
        topic_id = existing_topic_id
        if not topic_id:
            from telethon.tl.functions.messages import CreateForumTopicRequest

            icon_prefix = "📺" if is_series else "🎬"
            t_name = f"{icon_prefix} {title}" + (f" ({year})" if year else "")
            res = await client(CreateForumTopicRequest(peer=topic_chat, title=t_name[:120]))
            topic_id = getattr(getattr(res, "updates", [None])[0], "id", None)
            for upd in getattr(res, "updates", []) or []:
                if hasattr(upd, "id") and upd.__class__.__name__.startswith("UpdateMessageID"):
                    topic_id = upd.id
                    break
        if topic_id:
            peer = await client.get_input_entity(topic_chat)
            topic_caption = caption if "bazaga avtomatik indekslandi" in (caption or "").lower() else f"{caption}\n✅ <i>Bazaga avtomatik indekslandi</i>"
            sent_topic = await client.send_file(peer, file=media_to_send, caption=topic_caption, reply_to=topic_id, supports_streaming=True, parse_mode="html")
            if (reply_html or code_label) and getattr(sent_topic, "id", None):
                msg_text = reply_html or f"✅ <b>Bazaga va saytga indekslandi!</b>\n🔑 <b>Kod:</b> <code>{code_label}</code>"
                sent_ok = await _send_topic_indexed_via_bot(topic_chat, int(topic_id), int(sent_topic.id), msg_text)
                if not sent_ok:
                    try:
                        await client.send_message(peer, msg_text, reply_to=sent_topic.id, parse_mode="html", link_preview=False)
                    except Exception as fb_err:
                        logger.warning("Donor topic Telethon fallback reply failed (topic=%s): %s", topic_id, fb_err)
            return topic_chat, int(topic_id)
    except Exception as exc:
        logger.debug("Donor topic forward skipped: %s", exc)
    return None, None


def _donor_display_label(donor: Any) -> str:
    """Return readable donor channel title or @username fallback (rejecting placeholder '-' titles)."""
    t = str(getattr(donor, "title", None) or "").strip()
    ref = str(getattr(donor, "channel_ref", None) or "").strip()
    if t and re.search(r"[A-Za-z0-9\u0400-\u04FF]", t):
        return t
    if ref:
        return ref if ref.startswith(("http", "@", "-")) else f"@{ref}"
    return "Donor kanal"


_SKIP_REASON_LABELS: dict[str, str] = {
    "already_exists": "dublikat",
    "already_exists_in_batch": "dublikat",
    "possible_duplicate": "dublikat",
    "skipped_over_2gb": ">2GB",
    "camrip_or_ts": "sifatsiz/TS",
    "trailer_or_ad": "treyler",
    "missing_tmdb": "TMDb topilmadi",
    "year_below_min": "yil mos emas",
    "no_title": "nom yo'q",
    "runtime_mismatch": "davomiylik mos emas",
    "tmdb_type_mismatch": "tur mos emas",
    "series_no_episode_number": "qism raqami yo'q",
    "episode_count_exceeds_tmdb": "qism raqami xato",
    "low_quality_240p": "past sifat (240p)",
    "lower_quality": "past sifat",
    "waiting_for_ep1": "1-qism kutilmoqda",
    "waiting_for_s1e1": "1-mavsum 1-qism kutilmoqda",
}


async def _find_duplicate_movie_by_size_and_duration(
    db: Any, file_size_bytes: int | None, duration_minutes: int | None
) -> int | None:
    """Catch cross-channel identical movie files even when TMDb queries diverge."""
    if db is None or not file_size_bytes or int(file_size_bytes) < 100_000_000:
        return None
    from sqlalchemy import select as sa_select
    from app.infrastructure.db.models.movie import MovieModel
    from app.infrastructure.db.models.translation import MovieTranslationModel

    rows = (
        await db.execute(
            sa_select(MovieModel.id, MovieModel.runtime)
            .join(MovieTranslationModel, MovieTranslationModel.movie_id == MovieModel.id)
            .where(MovieTranslationModel.file_size_bytes == int(file_size_bytes))
            .limit(5)
        )
    ).all()
    for mid, rt in rows:
        if duration_minutes and rt and abs(int(duration_minutes) - int(rt)) > 3:
            continue
        return int(mid)
    return None


def _format_skip_summary(ch_label: str, scanned: int, forwarded: int, skipped: int, items_out: list[dict[str, Any]]) -> str:
    if scanned == 0:
        return f"Oxirgi tik ({ch_label}): yangi video topilmadi"
    reason_counts: dict[str, int] = {}
    for it in items_out:
        st = str(it.get("status") or "")
        if st in ("forwarded", "dry_run_ready") or st.startswith("error:"):
            continue
        lbl = _SKIP_REASON_LABELS.get(st, st or "boshqa")
        reason_counts[lbl] = reason_counts.get(lbl, 0) + 1
    reasons_str = ", ".join(f"{k}: {v}" for k, v in list(reason_counts.items())[:3])
    base = f"Oxirgi tik ({ch_label}): {scanned} tekshirildi, {forwarded} yuklandi, {skipped} o'tkazildi"
    return f"{base} ({reasons_str})" if reasons_str else base


async def report_donor_live_activity(
    *,
    state: str,
    donor: Any = None,
    title: str | None = None,
    media_type: str | None = None,
    stage: str | None = None,
    progress_pct: int = 0,
    started_at: float | None = None,
    last_summary: str | None = None,
) -> None:
    """Publish ephemeral live progress of the donor worker to Redis and Postgres donor_channels.live_activity."""
    try:
        from app.core.cache import set_cache

        now_ts = time.time()
        donor_id = getattr(donor, "id", None)
        payload = {
            "state": state,
            "donor_id": donor_id,
            "channel_ref": getattr(donor, "channel_ref", None),
            "channel_title": _donor_display_label(donor) if donor is not None else None,
            "title": title,
            "media_type": media_type,
            "stage": stage,
            "progress_pct": max(0, min(100, int(progress_pct))),
            "started_at": started_at or now_ts,
            "updated_at": now_ts,
            "last_summary": last_summary,
        }
        await set_cache("donor:live_activity", payload, ttl_seconds=180)
        if donor_id:
            from sqlalchemy import update as sa_update
            from app.infrastructure.db.models.donor_channel import DonorChannelModel
            from app.infrastructure.db.session import async_session_factory

            async with async_session_factory() as s_act:
                await s_act.execute(
                    sa_update(DonorChannelModel)
                    .where(DonorChannelModel.id == int(donor_id))
                    .values(live_activity=json.dumps(payload, ensure_ascii=False))
                )
                await s_act.commit()
    except Exception:
        pass


def _resolve_translation_cascade(
    existing_rows: list[Any],
    parsed: dict[str, Any],
) -> tuple[str, str, int | None]:
    """Return (action, target_language, old_storage_msg_id) using media_cascade ranking."""
    from scraper.media_cascade import decide_translation_action, normalize_language

    raw_lang = str(parsed.get("language") or "O'zbekcha").strip() or "O'zbekcha"
    if not existing_rows:
        return "create", raw_lang, None
    payload = [
        {
            "language": getattr(tr, "language", None),
            "quality": getattr(tr, "quality", None),
            "file_size_bytes": getattr(tr, "file_size_bytes", None),
            "storage_channel_message_id": getattr(tr, "storage_channel_message_id", None),
        }
        for tr in existing_rows
    ]
    action = decide_translation_action(
        payload,
        raw_lang,
        parsed.get("quality"),
        parsed.get("file_size_bytes"),
    )
    if action != "upgrade_quality":
        return action, raw_lang, None
    norm_target = normalize_language(raw_lang)
    match = next((tr for tr in existing_rows if normalize_language(getattr(tr, "language", None)) == norm_target), None)
    if match is None:
        return "add_language", raw_lang, None
    return "upgrade_quality", str(getattr(match, "language", None) or raw_lang), getattr(match, "storage_channel_message_id", None)


async def _publish_forwarded_movie(
    client: Any, msg: Any, parsed: dict[str, Any], meta: dict[str, Any], source_name: str, progress_cb: Any = None
) -> int:
    from telethon.utils import pack_bot_file_id
    from app.application.movies.service import MovieService
    from app.core.admission_gate import promote_to_published
    from app.core.cache import invalidate_media_cache
    from app.core.channel_announcer import maybe_enqueue_channel_announcement
    from app.core.channel_digest import maybe_enqueue_channel_digest
    from app.infrastructure.db.models.movie import MovieModel
    from app.infrastructure.db.repositories.movie_repo import MovieRepositoryImpl
    from app.infrastructure.db.session import async_session_factory
    from scraper.config import STORAGE_CHANNEL_ID

    storage_id = int(os.getenv("STORAGE_CHANNEL_ID") or STORAGE_CHANNEL_ID or "0")
    if not storage_id:
        raise RuntimeError("STORAGE_CHANNEL_ID sozlanmagan")

    media_to_send = getattr(msg.media, "document", msg.media) if hasattr(msg, "media") and msg.media else msg
    title = meta.get("title") or parsed["title"]
    year = meta.get("release_year") or parsed.get("year")
    caption = f"🎬 <b>{title}</b>" + (f" ({year})" if year else "")
    dur_resolved = await _extract_video_duration_sec(client, msg, None, parsed=parsed, meta=meta, kind="movie")
    if dur_resolved:
        parsed["duration_seconds"] = dur_resolved
        parsed["duration_minutes"] = max(1, round(dur_resolved / 60))
    rt_fit = classify_movie_runtime_fit(parsed.get("duration_minutes"), meta.get("runtime"))
    if rt_fit == "mismatch":
        raise ValueError("runtime_mismatch")
    if rt_fit == "vision_fallback":
        meta = {**meta, "require_strict_vision": True, "runtime_tolerance_percent": 30}
    if not parsed.get("duration_seconds"):
        raise ValueError("duration_missing")
    peer = await client.get_input_entity(storage_id)
    if progress_cb:
        await progress_cb("Storage ga uzatilmoqda", 55, title, "movie")
    sent = await client.send_file(peer, file=media_to_send, caption=caption, supports_streaming=True, parse_mode="html")
    bot_file_id = pack_bot_file_id(sent.media)

    async with async_session_factory() as db:
        from sqlalchemy import select as sa_select
        from app.infrastructure.db.models.translation import MovieTranslationModel

        existing_movie_id = meta.get("existing_movie_id")
        cascade_action = str(meta.get("cascade_action") or "create")
        target_lang = parsed["language"]
        old_storage_msg_id: int | None = None
        if existing_movie_id:
            ex_trs = (
                await db.execute(sa_select(MovieTranslationModel).where(MovieTranslationModel.movie_id == int(existing_movie_id)))
            ).scalars().all()
            cascade_action, target_lang, old_storage_msg_id = _resolve_translation_cascade(list(ex_trs), parsed)
            if cascade_action in ("skip_duplicate", "skip_lower_quality"):
                await _safe_delete_storage(client, storage_id, getattr(sent, "id", None))
                return int(existing_movie_id)
        allow_replace = cascade_action == "upgrade_quality"
        try:
            await _run_post_upload_gates(
                db,
                kind="movie",
                bot_file_id=bot_file_id,
                storage_msg_id=sent.id,
                parsed={**parsed, "language": target_lang},
                meta=meta,
                allow_replace=allow_replace,
            )
            if progress_cb:
                await progress_cb("Vision kadr tekshiruvi", 78, title, "movie")
            await _verify_vision_match(
                client,
                sent,
                title,
                kind="movie",
                original_title=meta.get("original_title"),
                title_en=meta.get("title_en"),
                release_year=year,
                strict_identity=bool(meta.get("require_strict_vision")),
            )
        except Exception:
            await _safe_delete_storage(client, storage_id, getattr(sent, "id", None))
            raise
        repo = MovieRepositoryImpl(db)
        svc = MovieService(repo)
        if existing_movie_id:
            movie_id = int(existing_movie_id)
            m_obj = await db.get(MovieModel, movie_id)
        else:
            movie = await svc.create_movie(
                title=title,
                original_title=meta.get("original_title"),
                title_ru=meta.get("title_ru"),
                title_en=meta.get("title_en"),
                search_aliases=meta.get("search_aliases"),
                description=meta.get("description"),
                imdb_rating=meta.get("imdb_rating"),
                tmdb_rating=meta.get("tmdb_rating"),
                tmdb_id=meta.get("tmdb_id"),
                genres=meta.get("genres"),
                cast=meta.get("cast"),
                director=meta.get("director"),
                release_year=year,
                runtime=meta.get("runtime") or parsed.get("duration_minutes"),
                poster_url=meta.get("poster_url"),
                trailer_url=meta.get("trailer_url"),
                category_ids=meta.get("category_ids"),
                page_ids=meta.get("page_ids"),
                source_type=source_name,
                publish_status="pending",
            )
            movie_id = int(movie.id)
            m_obj = await db.get(MovieModel, movie_id)
        await repo.add_translation(
            movie_id=movie_id,
            language=target_lang,
            telegram_file_id=bot_file_id,
            storage_channel_message_id=sent.id,
            allow_replace=allow_replace,
            file_size_bytes=parsed.get("file_size_bytes"),
            quality=parsed.get("quality"),
        )
        if m_obj and not existing_movie_id:
            await promote_to_published(db, m_obj, source="donor_channel", source_key=f"{source_name}:{msg.id}")
            await maybe_enqueue_channel_announcement(db, media_type="movie", media_id=movie_id)
            await maybe_enqueue_channel_digest(db, media_type="movie", media_id=movie_id)
        await db.commit()
        if allow_replace and old_storage_msg_id and int(old_storage_msg_id) != int(sent.id):
            await _safe_delete_storage(client, storage_id, int(old_storage_msg_id))

        if existing_movie_id:
            await invalidate_media_cache("movie")
            await _notify_backend_cache_invalidate()
            return movie_id

        from app.core.config import settings as _cfg

        m_code = getattr(m_obj, "code", None) or ""
        m_short = getattr(m_obj, "short_code", None) or ""
        primary_code = str(m_short or m_code or movie_id)
        dur_sec = parsed.get("duration_seconds") or ((parsed.get("duration_minutes") or 0) * 60)
        reply_html = _build_donor_indexed_reply(
            title=title,
            year=year,
            is_series=False,
            code_label=str(m_code or primary_code),
            primary_code=primary_code,
            language=target_lang,
            duration_sec=dur_sec,
            storage_msg_id=sent.id,
            media_id=movie_id,
            bot_username=getattr(_cfg, "BOT_USERNAME", "MediaPlusOfficialBot"),
            website_url=getattr(_cfg, "WEBSITE_URL", "https://kinochi-project-alpha.vercel.app"),
        )
        if progress_cb:
            await progress_cb("Topic va saytga saqlanmoqda", 94, title, "movie")
        t_chat_id, t_topic_id = await _ensure_and_send_topic(
            client, title, year, media_to_send, caption, code_label=primary_code, reply_html=reply_html
        )
        if t_chat_id and t_topic_id:
            m_upd = await db.get(MovieModel, movie_id)
            if m_upd:
                m_upd.source_chat_id = t_chat_id
                m_upd.source_topic_id = t_topic_id
                await db.commit()
    await invalidate_media_cache("movie")
    await _notify_backend_cache_invalidate()
    return movie_id


async def _notify_backend_cache_invalidate() -> None:
    backend_url = (os.getenv("BACKEND_URL") or os.getenv("NEXT_PUBLIC_API_URL") or "").strip().rstrip("/")
    bot_secret = (os.getenv("BOT_API_SECRET") or "").strip()
    if not backend_url or not bot_secret:
        return
    base = backend_url[:-7] if backend_url.endswith("/api/v1") else backend_url
    try:
        import httpx

        async with httpx.AsyncClient(timeout=4.0) as http:
            await http.post(
                f"{base}/api/v1/pages/internal/invalidate-cache",
                headers={"X-Bot-Secret": bot_secret},
            )
    except Exception:
        pass


async def _publish_forwarded_series_episode(
    client: Any,
    msg: Any,
    parsed: dict[str, Any],
    meta: dict[str, Any],
    source_name: str,
    progress_cb: Any = None,
) -> tuple[int, bool]:
    """Publish a forwarded episode into existing or newly created Series + Season; returns (series_id, created_ep)."""
    from sqlalchemy import select as sa_select
    from telethon.utils import pack_bot_file_id
    from app.application.series.series_service import SeriesService
    from app.core.admission_gate import promote_to_published
    from app.core.cache import invalidate_media_cache
    from app.core.channel_announcer import maybe_enqueue_channel_announcement
    from app.core.channel_digest import maybe_enqueue_channel_digest
    from app.domain.series.entities import EpisodeCreate, SeasonCreate, SeriesCreate
    from app.infrastructure.db.models.series import EpisodeModel, SeasonModel, SeriesModel
    from app.infrastructure.db.models.translation import EpisodeTranslationModel
    from app.infrastructure.db.repositories.series_repository import SeriesRepository
    from app.infrastructure.db.session import async_session_factory
    from app.infrastructure.telegram.telegram_client import telegram_client
    from scraper.config import STORAGE_CHANNEL_ID

    storage_id = int(os.getenv("STORAGE_CHANNEL_ID") or STORAGE_CHANNEL_ID or "0")
    if not storage_id:
        raise RuntimeError("STORAGE_CHANNEL_ID sozlanmagan")

    s_num = int(parsed.get("season_number") or 1)
    ep_num = int(parsed.get("episode_number") or 1)
    tmdb_id = meta.get("tmdb_id")
    title = meta.get("title") or parsed["title"]
    year = meta.get("release_year") or parsed.get("year")

    async with async_session_factory() as db:
        repo = SeriesRepository(db)
        svc = SeriesService(repo, telegram_client)
        series_row = None
        existing_sid = meta.get("existing_series_id")
        if existing_sid:
            series_row = await db.get(SeriesModel, int(existing_sid))
        if series_row is None and tmdb_id:
            series_row = (await db.execute(sa_select(SeriesModel).where(SeriesModel.tmdb_id == tmdb_id).limit(1))).scalar_one_or_none()
        if series_row is None:
            created = await svc.create_series(
                SeriesCreate(
                    title=title,
                    original_title=meta.get("original_title"),
                    title_ru=meta.get("title_ru"),
                    title_en=meta.get("title_en"),
                    search_aliases=meta.get("search_aliases"),
                    description=meta.get("description"),
                    poster_url=meta.get("poster_url"),
                    trailer_url=meta.get("trailer_url"),
                    release_year=year,
                    imdb_rating=meta.get("imdb_rating"),
                    tmdb_rating=meta.get("tmdb_rating"),
                    genres=meta.get("genres"),
                    cast=meta.get("cast"),
                    director=meta.get("director"),
                    tmdb_id=tmdb_id,
                    publish_status="pending",
                    source_type=source_name,
                    category_ids=meta.get("category_ids"),
                    page_ids=meta.get("page_ids"),
                )
            )
            series_id = int(created.id)
        else:
            series_id = int(series_row.id)
            title = series_row.title or title

        season = (
            await db.execute(
                sa_select(SeasonModel).where(SeasonModel.series_id == series_id, SeasonModel.season_number == s_num).limit(1)
            )
        ).scalar_one_or_none()
        if season is None:
            s_ent = await svc.create_season(SeasonCreate(series_id=series_id, season_number=s_num, title=f"{s_num}-mavsum"))
            season_id = int(s_ent.id)
        else:
            season_id = int(season.id)

        ep = (
            await db.execute(
                sa_select(EpisodeModel).where(EpisodeModel.season_id == season_id, EpisodeModel.episode_number == ep_num).limit(1)
            )
        ).scalar_one_or_none()
        ep_id = int(ep.id) if ep is not None else None
        cascade_action = "create"
        target_lang = parsed["language"]
        old_storage_msg_id: int | None = None
        if ep_id is not None:
            ex_trs = (
                await db.execute(sa_select(EpisodeTranslationModel).where(EpisodeTranslationModel.episode_id == ep_id))
            ).scalars().all()
            cascade_action, target_lang, old_storage_msg_id = _resolve_translation_cascade(list(ex_trs), parsed)
            if cascade_action in ("skip_duplicate", "skip_lower_quality"):
                return series_id, False
        allow_replace = cascade_action == "upgrade_quality"

        media_to_send = getattr(msg.media, "document", msg.media) if hasattr(msg, "media") and msg.media else msg
        caption = f"📺 <b>{title}</b> ({s_num}-mavsum, {ep_num}-qism)"
        ep_label = f"{title} ({s_num}-mavsum, {ep_num}-qism)"
        dur_resolved = await _extract_video_duration_sec(client, msg, None, parsed=parsed, meta=meta, kind="episode")
        if dur_resolved:
            parsed["duration_seconds"] = dur_resolved
            parsed["duration_minutes"] = max(1, round(dur_resolved / 60))
        if not parsed.get("duration_seconds"):
            raise ValueError("duration_missing")
        if progress_cb:
            await progress_cb("Storage ga uzatilmoqda", 55, ep_label, "series")
        peer = await client.get_input_entity(storage_id)
        sent = await client.send_file(peer, file=media_to_send, caption=caption, supports_streaming=True, parse_mode="html")
        bot_file_id = pack_bot_file_id(sent.media)

        orig_t = (getattr(series_row, "original_title", None) if series_row else None) or meta.get("original_title")
        en_t = (getattr(series_row, "title_en", None) if series_row else None) or meta.get("title_en")
        rel_yr = (getattr(series_row, "release_year", None) if series_row else None) or year
        try:
            await _run_post_upload_gates(
                db,
                kind="episode",
                bot_file_id=bot_file_id,
                storage_msg_id=sent.id,
                parsed={**parsed, "language": target_lang},
                meta=meta,
                allow_replace=allow_replace,
            )
            if progress_cb:
                await progress_cb("Vision kadr tekshiruvi", 78, ep_label, "series")
            await _verify_vision_match(
                client,
                sent,
                title,
                kind="episode",
                season_number=s_num,
                episode_number=ep_num,
                original_title=orig_t,
                title_en=en_t,
                release_year=rel_yr,
                strict_identity=bool(meta.get("require_strict_vision")),
            )
        except Exception:
            await _safe_delete_storage(client, storage_id, getattr(sent, "id", None))
            raise
        if ep_id is None:
            ep_ent = await svc.create_episode(EpisodeCreate(season_id=season_id, episode_number=ep_num, title=f"{ep_num}-qism"))
            ep_id = int(ep_ent.id)

        await repo.add_episode_translation(
            episode_id=ep_id,
            language=target_lang,
            telegram_file_id=bot_file_id,
            storage_channel_message_id=sent.id,
            allow_replace=allow_replace,
            file_size_bytes=parsed.get("file_size_bytes"),
            quality=parsed.get("quality"),
        )
        series_obj = await db.get(SeriesModel, series_id)
        if series_obj is not None and cascade_action == "create":
            await promote_to_published(db, series_obj, source="donor_channel", source_key=f"{source_name}:{msg.id}")
        if cascade_action == "create":
            ep_row_ann = await db.get(EpisodeModel, ep_id)
            ep_code_ann = str(getattr(ep_row_ann, "short_code", None) or getattr(ep_row_ann, "code", None) or f"s_{series_id}")
            await maybe_enqueue_channel_announcement(
                db,
                media_type="series",
                media_id=series_id,
                season_number=s_num,
                episode_number=ep_num,
                episode_code=ep_code_ann,
                tmdb_meta={
                    "tmdb_status": meta.get("tmdb_status"),
                    "in_production": bool(meta.get("in_production", False)),
                    "last_air_date": meta.get("last_air_date"),
                },
            )
            await maybe_enqueue_channel_digest(
                db, media_type="series", media_id=series_id, season_number=s_num, episode_number=ep_num
            )
        await db.commit()
        if allow_replace and old_storage_msg_id and int(old_storage_msg_id) != int(sent.id):
            await _safe_delete_storage(client, storage_id, int(old_storage_msg_id))

        from app.core.config import settings as _cfg
        from app.infrastructure.db.models.source import SourceModel

        ep_row = await db.get(EpisodeModel, ep_id)
        ep_code = str(getattr(ep_row, "short_code", None) or getattr(ep_row, "code", None) or f"s_{series_id}")
        dur_sec = parsed.get("duration_seconds") or ((parsed.get("duration_minutes") or 0) * 60)
        series_obj = await db.get(SeriesModel, series_id)
        src_id = getattr(series_obj, "source_id", None)
        src_obj = await db.get(SourceModel, src_id) if src_id else None
        reply_html = _build_donor_indexed_reply(
            title=title,
            year=year,
            is_series=True,
            season_number=s_num,
            episode_number=ep_num,
            code_label=ep_code,
            primary_code=ep_code,
            series_id=series_id,
            language=parsed["language"],
            duration_sec=dur_sec,
            storage_msg_id=sent.id,
            bot_username=getattr(_cfg, "BOT_USERNAME", "MediaPlusOfficialBot"),
            website_url=getattr(_cfg, "WEBSITE_URL", "https://kinochi-project-alpha.vercel.app"),
        )
        if progress_cb:
            await progress_cb("Topic va saytga saqlanmoqda", 94, ep_label, "series")
        t_chat, t_tid = await _ensure_and_send_topic(
            client,
            title,
            year,
            media_to_send,
            caption,
            existing_chat_id=getattr(src_obj, "chat_id", None),
            existing_topic_id=getattr(src_obj, "topic_id", None),
            is_series=True,
            code_label=ep_code,
            reply_html=reply_html,
        )
        if t_chat and t_tid and src_obj is None and series_obj is not None:
            src_obj = SourceModel(name=title, type="superguruh", chat_id=t_chat, topic_id=t_tid)
            db.add(src_obj)
            await db.flush()
            series_obj.source_id = src_obj.id
            await db.commit()
    await invalidate_media_cache("series")
    await _notify_backend_cache_invalidate()
    return series_id, True


def _record_donor_msg_failure(
    donor_key: int, mid: int, first_error_mid: int | None, max_err_retries: int
) -> int | None:
    """Hold cursor for up to max_err_retries - 1 transient attempts, then advance to avoid endless loops."""
    fkey = (donor_key, mid)
    fcnt = _DONOR_MSG_FAIL_COUNTS.get(fkey, 0) + 1
    _DONOR_MSG_FAIL_COUNTS[fkey] = fcnt
    if fcnt < max_err_retries:
        return mid if first_error_mid is None else first_error_mid
    _DONOR_MSG_FAIL_COUNTS.pop(fkey, None)
    return first_error_mid


_CYR_TO_LAT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "j",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "x", "ц": "s",
    "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "", "ы": "i", "ь": "", "э": "e", "ю": "yu",
    "я": "ya", "ў": "o", "қ": "q", "ғ": "g", "ҳ": "h",
}


def _norm_phonetic_title(s: str) -> str:
    low = (s or "").lower().strip()
    out = "".join(_CYR_TO_LAT.get(ch, ch) for ch in low)
    out = re.sub(r"[^a-z0-9\s]", " ", out)
    out = re.sub(r"\s+", " ", out).strip()
    return out.replace("y", "i").replace("oo", "u").replace("ee", "i").replace("ll", "l")


def _titles_match_cross_script(a: str, b: str) -> bool:
    """Return True when two titles match across Cyrillic/Latin scripts or minor spelling variants."""
    na = _norm_phonetic_title(a)
    nb = _norm_phonetic_title(b)
    if not na or not nb:
        return False
    if na == nb or (len(na) >= 5 and len(nb) >= 5 and (na in nb or nb in na)):
        return True
    from difflib import SequenceMatcher

    return SequenceMatcher(None, na, nb).ratio() >= 0.70


def _extract_msg_topic_id(msg: Any) -> int | None:
    rep = getattr(msg, "reply_to", None)
    if rep is None:
        return None
    tid = getattr(rep, "reply_to_top_id", None) or getattr(rep, "reply_to_msg_id", None)
    return int(tid) if tid else None


async def _fetch_forum_topic_titles(client: Any, entity: Any) -> dict[int, str]:
    """Fetch {topic_id: title} for Telegram Forum Supergroups (fail-open empty dict)."""
    if not bool(getattr(entity, "forum", False)):
        return {}
    try:
        from telethon.tl.functions.channels import GetForumTopicsRequest

        res = await client(GetForumTopicsRequest(channel=entity, offset_date=0, offset_id=0, offset_topic=0, limit=100))
        return {int(t.id): str(t.title) for t in (getattr(res, "topics", None) or []) if getattr(t, "id", None) and getattr(t, "title", None)}
    except Exception:
        return {}


def _build_season_counts_map(seasons_raw: Any) -> dict[int, int]:
    """Normalize list/dict TMDb season metadata into {season_number: episode_count}."""
    if isinstance(seasons_raw, dict):
        return {int(k): int(v) for k, v in seasons_raw.items() if str(k).isdigit() and int(v or 0) > 0}
    out: dict[int, int] = {}
    for s in seasons_raw or []:
        if isinstance(s, dict):
            sn, cnt = s.get("season_number"), s.get("episode_count")
            if sn is not None and int(sn) > 0 and int(cnt or 0) > 0:
                out[int(sn)] = int(cnt)
    return out


def normalize_series_episode_number(
    season_number: int,
    episode_number: int,
    season_ep_counts: dict[int, int],
    *,
    season_explicit: bool = True,
) -> tuple[int, int, str | None]:
    """Convert cumulative episode numbers (with or without season label) or reject impossible bounds."""
    s = int(season_number or 1)
    ep = int(episode_number)
    s_count = int(season_ep_counts.get(s) or 0)
    if s_count <= 0 or ep <= s_count:
        return s, ep, None
    if not season_explicit and len(season_ep_counts) > 1:
        rem = ep
        for sn in sorted(season_ep_counts):
            cnt = int(season_ep_counts[sn] or 0)
            if cnt <= 0:
                break
            if rem <= cnt:
                return sn, rem, None
            rem -= cnt
    if s > 1 and all(int(season_ep_counts.get(k) or 0) > 0 for k in range(1, s)):
        cum_before = sum(int(season_ep_counts[k]) for k in range(1, s))
        if cum_before < ep <= cum_before + s_count:
            return s, ep - cum_before, None
    return s, ep, "episode_count_exceeds_tmdb"


async def _resolve_existing_series_tmdb_and_seasons(db: Any, series_id: int) -> tuple[int | None, dict[int, int]]:
    """Fetch real SeriesModel.tmdb_id and TMDb (or non-ongoing DB fallback) season episode counts."""
    real_tmdb_id: int | None = None
    is_ongoing: bool = False
    db_counts: dict[int, int] = {}
    try:
        from sqlalchemy import func as sa_func, select as sa_select
        from app.infrastructure.db.models.series import EpisodeModel, SeasonModel, SeriesModel
        from app.infrastructure.db.session import async_session_factory

        async def _load(sess: Any) -> None:
            nonlocal real_tmdb_id, is_ongoing
            row = await sess.get(SeriesModel, int(series_id))
            if row:
                if getattr(row, "tmdb_id", None):
                    real_tmdb_id = int(row.tmdb_id)
                if (getattr(row, "status", None) or "").strip().lower() in ("ongoing", "returning series"):
                    is_ongoing = True
            ep_rows = (
                await sess.execute(
                    sa_select(SeasonModel.season_number, sa_func.max(EpisodeModel.episode_number))
                    .join(EpisodeModel, EpisodeModel.season_id == SeasonModel.id)
                    .where(SeasonModel.series_id == int(series_id), SeasonModel.season_number > 0)
                    .group_by(SeasonModel.season_number)
                )
            ).all()
            for sn, mx in ep_rows:
                if sn is not None and mx is not None and int(mx) > 0 and int(mx) <= 60:
                    db_counts[int(sn)] = int(mx)

        if db is not None:
            await _load(db)
        else:
            async with async_session_factory() as sess:
                await _load(sess)
    except Exception:
        pass

    tmdb_counts: dict[int, int] = {}
    if real_tmdb_id:
        try:
            from app.infrastructure.external.tmdb_client import tmdb_client

            details = await tmdb_client.get_details(tmdb_id=int(real_tmdb_id), content_type="tv")
            tmdb_counts = _build_season_counts_map((details or {}).get("seasons"))
        except Exception:
            pass
    return real_tmdb_id, (tmdb_counts if is_ongoing else (tmdb_counts or db_counts))


async def _get_existing_season_episodes(db: Any, title: str, season_number: int) -> set[int]:
    """Return episode numbers with stored translations across multilingual title aliases."""
    clean_t = (title or "").strip()
    if not clean_t:
        return set()
    try:
        from sqlalchemy import or_, select as sa_select
        from app.infrastructure.db.models.series import EpisodeModel, SeasonModel, SeriesModel
        from app.infrastructure.db.models.translation import EpisodeTranslationModel
        from app.infrastructure.db.query_filters import build_multilingual_title_conditions
        from app.infrastructure.db.session import async_session_factory

        conds = build_multilingual_title_conditions(SeriesModel, clean_t)
        async def _query(sess: Any) -> set[int]:
            rows = (
                await sess.execute(
                    sa_select(EpisodeModel.episode_number)
                    .join(SeasonModel, EpisodeModel.season_id == SeasonModel.id)
                    .join(SeriesModel, SeasonModel.series_id == SeriesModel.id)
                    .join(EpisodeTranslationModel, EpisodeTranslationModel.episode_id == EpisodeModel.id)
                    .where(
                        or_(*conds) if conds else SeriesModel.title.ilike(clean_t),
                        SeasonModel.season_number == int(season_number),
                    )
                )
            ).scalars().all()
            return {int(x) for x in rows if x is not None}

        if db is not None:
            return await _query(db)
        async with async_session_factory() as sess:
            return await _query(sess)
    except Exception:
        return set()


async def _peek_deeper_backfill_if_needed(
    client: Any,
    entity: Any,
    donor: Any,
    msgs: list[Any],
    db: Any,
    *,
    topic_titles: dict[int, str] | None = None,
) -> tuple[list[Any], bool]:
    """If scan lands mid-series (ep > 1), peek deeper (up to 5 pages) for missing earlier episodes (ep 1 first)."""
    first_v = next((m for m in msgs if _is_video_msg(m)), None)
    if first_v is None:
        return msgs, False
    f0 = getattr(first_v, "file", None)
    p0 = parse_channel_video_post(
        text=getattr(first_v, "text", None) or getattr(first_v, "message", None) or "",
        filename=getattr(f0, "name", "") or "",
        duration_sec=int(getattr(f0, "duration", 0) or 0),
        media_type_hint=getattr(donor, "media_type_hint", "auto") or "auto",
        min_year=getattr(donor, "min_year", None),
        file_size_bytes=int(getattr(f0, "size", 0) or 0),
    )
    if not p0.get("title") and topic_titles:
        t_id0 = _extract_msg_topic_id(first_v)
        if t_id0 and t_id0 in topic_titles:
            p0["title"] = (clean_scraped_title(_strip_channel_noise(topic_titles[t_id0])).get("title") or "").strip()
    ep0 = p0.get("episode_number")
    t0 = (p0.get("title") or "").strip()
    s0 = int(p0.get("season_number") or 1)
    if p0.get("media_type") != "series" or not ep0 or int(ep0) <= 1 or not t0:
        return msgs, False

    existing = await _get_existing_season_episodes(db, t0, s0)
    if all(ep in existing for ep in range(1, int(ep0))):
        return msgs, False

    cur_min_id = min(int(getattr(m, "id", 0) or 0) for m in msgs if int(getattr(m, "id", 0) or 0) > 0)
    collected_earlier: list[Any] = []
    t0_topic = _extract_msg_topic_id(first_v) if topic_titles else None
    for _hop in range(5):
        if cur_min_id <= 1:
            break
        batch: list[Any] = []
        peek_kwargs: dict[str, Any] = {"limit": 15, "max_id": cur_min_id}
        if t0_topic is not None:
            peek_kwargs["reply_to"] = t0_topic
        async for pm in client.iter_messages(entity, **peek_kwargs):
            batch.append(pm)
        if not batch:
            break
        batch.sort(key=lambda m: int(getattr(m, "id", 0)))
        next_min = min(int(getattr(m, "id", 0) or 0) for m in batch if int(getattr(m, "id", 0) or 0) > 0)
        matched_batch = []
        found_ep1 = False
        for bm in batch:
            if not _is_video_msg(bm):
                continue
            if t0_topic is not None and _extract_msg_topic_id(bm) != t0_topic:
                continue
            bf = getattr(bm, "file", None)
            bp = parse_channel_video_post(
                text=getattr(bm, "text", None) or getattr(bm, "message", None) or "",
                filename=getattr(bf, "name", "") or "",
                duration_sec=int(getattr(bf, "duration", 0) or 0),
                media_type_hint=getattr(donor, "media_type_hint", "auto") or "auto",
                min_year=getattr(donor, "min_year", None),
                file_size_bytes=int(getattr(bf, "size", 0) or 0),
            )
            bt = (bp.get("title") or "").strip()
            if not bt and t0_topic is not None and topic_titles and t0_topic in topic_titles:
                bt = (clean_scraped_title(_strip_channel_noise(topic_titles[t0_topic])).get("title") or "").strip()
            bs = int(bp.get("season_number") or 1)
            bep = bp.get("episode_number")
            if bp.get("skip_reason") or bp.get("media_type") != "series" or not bep or bs != s0:
                continue
            if bt and not _titles_match_cross_script(bt, t0):
                continue
            if int(bep) < int(ep0) and int(bep) not in existing:
                matched_batch.append(bm)
                if int(bep) == 1:
                    found_ep1 = True
        collected_earlier = matched_batch + collected_earlier
        if found_ep1 or next_min >= cur_min_id:
            break
        cur_min_id = next_min

    if collected_earlier:
        collected_earlier.sort(key=lambda m: int(getattr(m, "id", 0)))
        return collected_earlier, True
    return msgs, False


async def scan_donor_channel_with_client(
    client: Any,
    donor: Any,
    *,
    db: Any = None,
    dup_checker: Any = None,
    limit: int = 15,
    max_forward: int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Scan one donor channel via Telethon client and forward-ingest new valid media."""
    entity = await _resolve_telethon_entity(client, donor.channel_ref)
    if bool(getattr(entity, "noforwards", False)):
        donor.forwards_allowed = False
        donor.last_status = "noforwards"
        donor.last_error = "Kanalda forward/saqlash taqiqlangan (noforwards=True)"
        if db is not None:
            await db.commit()
        return {"forwards_allowed": False, "status": "noforwards", "scanned": 0, "forwarded": 0, "skipped": 0, "errors": 0, "items": []}

    donor.forwards_allowed = True
    raw_id = int(getattr(entity, "id", 0) or 0)
    if raw_id:
        donor.telegram_chat_id = raw_id if raw_id < 0 else int(f"-100{raw_id}")
    if getattr(entity, "title", None):
        donor.title = entity.title

    if dup_checker is None:
        from scraper.duplicate_checker import DuplicateChecker
        dup_checker = DuplicateChecker()
        await dup_checker.refresh_cache()

    is_forum = bool(getattr(entity, "forum", False))
    topic_titles = await _fetch_forum_topic_titles(client, entity) if is_forum else {}
    initial_tail = (donor.newest_message_id or 0) == 0

    iter_kwargs: dict[str, Any] = {"limit": max(1, min(50, limit))}
    if not initial_tail:
        iter_kwargs["min_id"] = int(donor.newest_message_id)
        iter_kwargs["reverse"] = True

    msgs: list[Any] = []
    async for m in client.iter_messages(entity, **iter_kwargs):
        msgs.append(m)
    max_msg_id = int(donor.newest_message_id or 0)
    min_msg_id = int(donor.oldest_message_id or 0)
    is_backfill = False
    if not any(_is_video_msg(m) for m in msgs) and (donor.oldest_message_id or 0) > 1:
        for fm in msgs:
            fmid = int(getattr(fm, "id", 0) or 0)
            if fmid > max_msg_id:
                max_msg_id = fmid
        msgs = []
        is_backfill = True
        async for m in client.iter_messages(entity, limit=max(1, min(50, limit)), max_id=int(donor.oldest_message_id)):
            msgs.append(m)
    msgs.sort(key=lambda m: int(getattr(m, "id", 0)))
    tail_top_mid = max((int(getattr(m, "id", 0) or 0) for m in msgs), default=0) if initial_tail else 0
    peeked = False
    if (is_backfill or initial_tail or is_forum) and msgs:
        msgs, peeked = await _peek_deeper_backfill_if_needed(
            client, entity, donor, msgs, db, topic_titles=topic_titles if is_forum else None
        )

    scanned = forwarded = skipped = errors = 0
    broke_early = False
    items_out: list[dict[str, Any]] = []
    prev_series_by_topic: dict[int | None, dict[str, Any]] = {}
    meta_cache: dict[tuple[str, int | None, str], dict[str, Any]] = {}
    season_eps_cache: dict[tuple[str, int], set[int]] = {}
    seen_movie_tmdb_ids: set[int] = set()
    seen_movie_ids: dict[int, int] = {}
    first_error_mid: int | None = None
    donor_key = int(getattr(donor, "id", 0) or 0)
    max_err_retries = max(1, int(os.getenv("DONOR_ERROR_MAX_RETRIES", "2") or "2"))
    scan_started_ts = time.time()

    async def _progress(stage: str, pct: int, title: str | None = None, mtype: str | None = None) -> None:
        if dry_run:
            return
        await report_donor_live_activity(
            state="running",
            donor=donor,
            title=title or _donor_display_label(donor),
            media_type=mtype or getattr(donor, "media_type_hint", "auto"),
            stage=stage,
            progress_pct=pct,
            started_at=scan_started_ts,
        )

    await _progress("Kanal o'qilmoqda...", 15)

    from scraper.media_cascade import get_donor_max_file_bytes
    _is_premium = False
    if hasattr(client, "get_me"):
        try:
            _me = await client.get_me()
            _prem = getattr(_me, "premium", False)
            _is_premium = _prem if isinstance(_prem, bool) else False
        except Exception:
            _is_premium = False
    max_donor_bytes = get_donor_max_file_bytes(is_premium=_is_premium)

    for m in msgs:
        if max_forward is not None and forwarded >= max_forward:
            broke_early = True
            break
        mid = int(getattr(m, "id", 0) or 0)
        if mid > max_msg_id:
            max_msg_id = mid
        if mid > 0 and (min_msg_id == 0 or mid < min_msg_id):
            min_msg_id = mid
        if not _is_video_msg(m):
            continue
        scanned += 1
        f = getattr(m, "file", None)
        fsize = int(getattr(f, "size", 0) or 0)
        if fsize > max_donor_bytes:
            skipped += 1
            items_out.append({"msg_id": mid, "status": "skipped_over_2gb"})
            continue

        parsed = parse_channel_video_post(
            text=getattr(m, "text", None) or getattr(m, "message", None) or "",
            filename=getattr(f, "name", "") or "",
            duration_sec=int(getattr(f, "duration", 0) or 0),
            media_type_hint=donor.media_type_hint or "auto",
            min_year=donor.min_year,
            file_size_bytes=fsize,
        )
        parsed["msg_id"] = mid
        topic_key = _extract_msg_topic_id(m) if is_forum else None
        if is_forum and not parsed.get("title") and topic_key and topic_key in topic_titles:
            topic_clean = clean_scraped_title(_strip_channel_noise(topic_titles[topic_key]))
            t_title = (topic_clean.get("title") or "").strip()
            if t_title:
                parsed["title"] = t_title
                parsed["year"] = parsed.get("year") or topic_clean.get("year")
                if parsed.get("episode_number") is not None:
                    parsed["media_type"] = "series"
        parsed = resolve_series_post_context(parsed, prev_series_by_topic.get(topic_key))
        if parsed.get("media_type") == "series" and parsed.get("title") and not parsed.get("skip_reason"):
            prev_series_by_topic[topic_key] = parsed

        if parsed.get("skip_reason") or not parsed.get("title"):
            skipped += 1
            items_out.append({"msg_id": mid, "status": parsed.get("skip_reason") or "no_title"})
            continue

        if str(parsed.get("quality") or "").lower() == "240p":
            skipped += 1
            items_out.append({"msg_id": mid, "title": parsed["title"], "status": "low_quality_240p"})
            continue

        tmdb_kind = "tv" if parsed["media_type"] == "series" else "movie"
        await _progress("TMDb ma'lumot qidirilmoqda", 35, parsed["title"], parsed.get("category_hint") or parsed["media_type"])
        cat_hint = parsed.get("category_hint")
        enrich_media_type = (
            (cat_hint if cat_hint in ("anime", "dorama") else "series")
            if tmdb_kind == "tv"
            else ("multfilm" if cat_hint == "multfilm" else "movie")
        )
        cache_key = (parsed["title"].strip().lower(), parsed.get("year"), tmdb_kind, cat_hint or "")
        if cache_key in meta_cache:
            meta = meta_cache[cache_key]
        else:
            meta = None
            if tmdb_kind == "tv":
                pre_dup = await dup_checker.check(
                    title=parsed["title"],
                    year=parsed.get("year"),
                    media_type="tv",
                )
                matched_id = getattr(pre_dup, "matched_id", None)
                parsed_yr = parsed.get("year")
                matched_yr = getattr(pre_dup, "matched_year", None)
                yr_compatible = not (parsed_yr and matched_yr and abs(int(parsed_yr) - int(matched_yr)) > 1)
                pre_matched = bool(getattr(pre_dup, "is_duplicate", False) or getattr(pre_dup, "is_incomplete", False))
                pre_is_not_movie = getattr(pre_dup, "matched_type", None) != "movie"
                if yr_compatible and pre_matched and pre_is_not_movie and matched_id and getattr(pre_dup, "match_type", None) in ("tmdb_id", "exact_slug"):
                    real_tid, s_counts = await _resolve_existing_series_tmdb_and_seasons(db, int(matched_id))
                    meta = {
                        "existing_series_id": int(matched_id),
                        "tmdb_id": real_tid,
                        "title": getattr(pre_dup, "matched_title", None) or parsed["title"],
                        "release_year": matched_yr or parsed_yr,
                        "tmdb_content_type": "series",
                        "season_counts": s_counts,
                        "require_strict_vision": bool(not parsed_yr and len(parsed["title"].split()) <= 1),
                    }
            if meta is None:
                _d_title = (getattr(donor, "title", None) or "").strip()
                _enrich_caption = (parsed.get("raw_text") or "").strip()
                if _d_title and _d_title != "-" and _d_title.lower() not in _enrich_caption.lower():
                    _enrich_caption = f"Kanal: {_d_title}\n{_enrich_caption}".strip()
                meta = await enrich_movie_smart(
                    parsed["title"],
                    parsed.get("year"),
                    caption=_enrich_caption or None,
                    media_type=enrich_media_type,
                    source_genres=parsed.get("source_genres"),
                    original_title=parsed.get("original_title"),
                )
            if meta:
                meta_cache[cache_key] = meta
        tmdb_id = (meta or {}).get("tmdb_id")
        if not tmdb_id and not (meta or {}).get("existing_series_id"):
            skipped += 1
            items_out.append({"msg_id": mid, "title": parsed["title"], "status": "missing_tmdb"})
            continue

        if (tmdb_kind == "tv" and meta.get("tmdb_content_type") == "movie") or (
            tmdb_kind == "movie" and meta.get("tmdb_content_type") == "series"
        ):
            skipped += 1
            items_out.append({"msg_id": mid, "title": parsed["title"], "tmdb_id": tmdb_id, "status": "tmdb_type_mismatch"})
            continue

        if tmdb_kind == "movie" and db is not None:
            from sqlalchemy import select
            from app.infrastructure.db.models.series import SeriesModel
            series_tmdb_hit = (
                await db.execute(select(SeriesModel.id).where(SeriesModel.tmdb_id == int(tmdb_id)).limit(1))
            ).scalar_one_or_none()
            if series_tmdb_hit is not None:
                skipped += 1
                items_out.append({"msg_id": mid, "title": parsed["title"], "tmdb_id": tmdb_id, "status": "tmdb_type_mismatch"})
                continue

        if tmdb_kind == "movie" and int(tmdb_id) in seen_movie_tmdb_ids:
            batch_mid = seen_movie_ids.get(int(tmdb_id))
            batch_action = "skip_duplicate"
            if db is not None and batch_mid:
                from sqlalchemy import select as sa_select
                from app.infrastructure.db.models.translation import MovieTranslationModel

                ex_b_trs = (
                    await db.execute(
                        sa_select(MovieTranslationModel)
                        .where(MovieTranslationModel.movie_id == int(batch_mid))
                        .execution_options(populate_existing=True)
                    )
                ).scalars().all()
                batch_action, _, _ = _resolve_translation_cascade(list(ex_b_trs), parsed)
            if batch_action not in ("upgrade_quality", "add_language"):
                skipped += 1
                items_out.append({"msg_id": mid, "title": meta.get("title") or parsed["title"], "status": "already_exists_in_batch"})
                continue
            meta = {**meta, "existing_movie_id": int(batch_mid), "cascade_action": batch_action}

        if tmdb_kind == "movie":
            rt_fit = classify_movie_runtime_fit(parsed.get("duration_minutes"), meta.get("runtime"))
            if rt_fit == "mismatch":
                skipped += 1
                items_out.append({"msg_id": mid, "title": meta.get("title") or parsed["title"], "status": "runtime_mismatch"})
                continue
            if rt_fit == "vision_fallback":
                meta = {**meta, "require_strict_vision": True, "runtime_tolerance_percent": 30}

        from types import SimpleNamespace
        from scraper.telethon_moderator_pipeline import resolve_page_ids

        if not meta.get("page_ids"):
            p_ids = resolve_page_ids(
                SimpleNamespace(media_type=cat_hint or parsed.get("media_type"), title=meta.get("title") or parsed["title"]),
                meta,
            )
            if p_ids:
                meta["page_ids"] = p_ids
        if not parsed.get("year") and meta.get("tmdb_vote_count") is not None and int(meta["tmdb_vote_count"]) < 50:
            meta["require_strict_vision"] = True

        if tmdb_kind == "movie":
            dup_size_id = await _find_duplicate_movie_by_size_and_duration(
                db, parsed.get("file_size_bytes"), parsed.get("duration_minutes")
            )
            if dup_size_id:
                seen_movie_tmdb_ids.add(int(tmdb_id))
                seen_movie_ids[int(tmdb_id)] = int(dup_size_id)
                skipped += 1
                items_out.append({"msg_id": mid, "title": meta.get("title") or parsed["title"], "status": "already_exists"})
                continue

        dup = await dup_checker.check(
            title=meta.get("title") or parsed["title"],
            year=meta.get("release_year") or parsed.get("year"),
            original_title=meta.get("original_title"),
            media_type=tmdb_kind,
            tmdb_id=tmdb_id,
        )
        if getattr(dup, "match_type", None) == "possible_duplicate":
            skipped += 1
            items_out.append({"msg_id": mid, "title": meta.get("title") or parsed["title"], "status": "possible_duplicate"})
            continue
        if getattr(dup, "is_duplicate", False) and tmdb_kind == "movie":
            matched_mid = getattr(dup, "matched_id", None)
            movie_cascade_action = "skip_duplicate"
            if db is not None and matched_mid:
                from sqlalchemy import select as sa_select
                from app.infrastructure.db.models.translation import MovieTranslationModel

                ex_m_trs = (
                    await db.execute(
                        sa_select(MovieTranslationModel)
                        .where(MovieTranslationModel.movie_id == int(matched_mid))
                        .execution_options(populate_existing=True)
                    )
                ).scalars().all()
                movie_cascade_action, _, _ = _resolve_translation_cascade(list(ex_m_trs), parsed)
            if movie_cascade_action not in ("upgrade_quality", "add_language"):
                seen_movie_tmdb_ids.add(int(tmdb_id))
                if matched_mid:
                    seen_movie_ids[int(tmdb_id)] = int(matched_mid)
                skipped += 1
                status_lbl = "lower_quality" if movie_cascade_action == "skip_lower_quality" else "already_exists"
                items_out.append({"msg_id": mid, "title": meta.get("title") or parsed["title"], "status": status_lbl})
                continue
            meta = {**meta, "existing_movie_id": int(matched_mid), "cascade_action": movie_cascade_action}

        if tmdb_kind == "tv":
            if parsed.get("episode_number") is None:
                skipped += 1
                items_out.append({"msg_id": mid, "title": meta.get("title") or parsed["title"], "tmdb_id": tmdb_id, "status": "series_no_episode_number"})
                continue
            season_counts = _build_season_counts_map(meta.get("season_counts") or meta.get("tmdb_seasons"))
            if season_counts:
                norm_s, norm_ep, ep_err = normalize_series_episode_number(
                    int(parsed.get("season_number") or 1),
                    int(parsed["episode_number"]),
                    season_counts,
                    season_explicit=bool(parsed.get("season_explicit", True)),
                )
                if ep_err:
                    skipped += 1
                    items_out.append({"msg_id": mid, "title": meta.get("title") or parsed["title"], "tmdb_id": tmdb_id, "status": ep_err})
                    continue
                parsed["season_number"] = norm_s
                parsed["episode_number"] = norm_ep
            ep_num_cur = int(parsed["episode_number"])
            s_num_cur = int(parsed.get("season_number") or 1)
            meta_title_cur = str(meta.get("title") or parsed["title"]).strip()
            s_key = (meta_title_cur.lower(), s_num_cur)
            if not dry_run and (db is not None or is_forum):
                if s_num_cur > 1:
                    s1_key = (meta_title_cur.lower(), 1)
                    if s1_key not in season_eps_cache:
                        season_eps_cache[s1_key] = await _get_existing_season_episodes(db, meta_title_cur, 1)
                    if not season_eps_cache[s1_key]:
                        skipped += 1
                        items_out.append({"msg_id": mid, "title": meta_title_cur, "tmdb_id": tmdb_id, "season": s_num_cur, "episode": ep_num_cur, "status": "waiting_for_s1e1"})
                        continue
                if ep_num_cur > 1:
                    if s_key not in season_eps_cache:
                        season_eps_cache[s_key] = await _get_existing_season_episodes(db, meta_title_cur, s_num_cur)
                    if not season_eps_cache[s_key]:
                        skipped += 1
                        items_out.append({"msg_id": mid, "title": meta_title_cur, "tmdb_id": tmdb_id, "episode": ep_num_cur, "status": "waiting_for_ep1"})
                        continue
            if dry_run:
                forwarded += 1
                items_out.append({"msg_id": mid, "title": meta.get("title") or parsed["title"], "tmdb_id": tmdb_id, "episode": parsed["episode_number"], "status": "dry_run_ready"})
                continue
            try:
                series_id, created_ep = await _publish_forwarded_series_episode(
                    client, m, parsed, meta, f"tg:{donor.channel_ref}", progress_cb=_progress
                )
                if created_ep:
                    _DONOR_MSG_FAIL_COUNTS.pop((donor_key, mid), None)
                    season_eps_cache.setdefault(s_key, set()).add(ep_num_cur)
                    forwarded += 1
                    donor.total_forwarded = int(donor.total_forwarded or 0) + 1
                    items_out.append({"msg_id": mid, "title": meta.get("title") or parsed["title"], "series_id": series_id, "status": "forwarded"})
                else:
                    _DONOR_MSG_FAIL_COUNTS.pop((donor_key, mid), None)
                    skipped += 1
                    items_out.append({"msg_id": mid, "title": meta.get("title") or parsed["title"], "series_id": series_id, "status": "already_exists"})
            except Exception as exc:
                errors += 1
                first_error_mid = _record_donor_msg_failure(donor_key, mid, first_error_mid, max_err_retries)
                items_out.append({"msg_id": mid, "title": parsed["title"], "status": f"error:{str(exc)[:120]}"})
            continue

        if dry_run:
            forwarded += 1
            items_out.append({"msg_id": mid, "title": meta.get("title") or parsed["title"], "tmdb_id": tmdb_id, "status": "dry_run_ready"})
            continue

        try:
            movie_id = await _publish_forwarded_movie(
                client, m, parsed, meta, f"tg:{donor.channel_ref}", progress_cb=_progress
            )
            _DONOR_MSG_FAIL_COUNTS.pop((donor_key, mid), None)
            seen_movie_tmdb_ids.add(int(tmdb_id))
            seen_movie_ids[int(tmdb_id)] = int(movie_id)
            forwarded += 1
            donor.total_forwarded = int(donor.total_forwarded or 0) + 1
            items_out.append({"msg_id": mid, "title": meta.get("title") or parsed["title"], "movie_id": movie_id, "status": "forwarded"})
        except Exception as exc:
            errors += 1
            first_error_mid = _record_donor_msg_failure(donor_key, mid, first_error_mid, max_err_retries)
            items_out.append({"msg_id": mid, "title": parsed["title"], "status": f"error:{str(exc)[:120]}"})

    if not dry_run:
        if initial_tail and peeked and tail_top_mid > 0:
            if tail_top_mid > int(donor.newest_message_id or 0):
                donor.newest_message_id = tail_top_mid
            if int(donor.oldest_message_id or 0) == 0:
                donor.oldest_message_id = tail_top_mid + 1
        else:
            commit_max_id = (first_error_mid - 1) if (first_error_mid is not None and not is_backfill) else max_msg_id
            if commit_max_id > int(donor.newest_message_id or 0):
                donor.newest_message_id = commit_max_id
            if (
                min_msg_id > 0
                and (not peeked or (is_backfill and forwarded == 0))
                and (not is_backfill or (not broke_early and first_error_mid is None))
                and (int(donor.oldest_message_id or 0) == 0 or min_msg_id < int(donor.oldest_message_id or 0))
            ):
                donor.oldest_message_id = min_msg_id
    donor.last_status = "ready"
    err_msgs = [str(it.get("status")) for it in items_out if str(it.get("status") or "").startswith("error:")]
    donor.last_error = ("; ".join(err_msgs)[:500] if err_msgs else None)
    donor.last_scanned_at = datetime.now(timezone.utc)
    if db is not None:
        await db.commit()
    ch_label = _donor_display_label(donor)
    summary_text = _format_skip_summary(ch_label, scanned, forwarded, skipped, items_out)
    if dry_run:
        summary_text = f"Dry-Run — {summary_text}"
    await report_donor_live_activity(
        state="idle",
        donor=donor,
        stage="Keyingi avtomatik tik kutilmoqda",
        progress_pct=0,
        last_summary=summary_text,
    )

    return {"forwards_allowed": True, "status": "ready", "scanned": scanned, "forwarded": forwarded, "skipped": skipped, "errors": errors, "items": items_out}


async def scan_donor_channel_by_id(donor_id: int, *, limit: int = 15, dry_run: bool = False) -> dict[str, Any]:
    """Load DonorChannelModel by ID, connect Telethon session, and execute forward-only scan."""
    from app.infrastructure.db.models.donor_channel import DonorChannelModel
    from app.infrastructure.db.session import async_session_factory
    from scraper.catalog_worker import _build_telethon_client

    async with async_session_factory() as db:
        donor = await db.get(DonorChannelModel, donor_id)
        if not donor:
            raise ValueError(f"Donor channel #{donor_id} topilmadi")
        client = _build_telethon_client()
        await client.connect()
        try:
            if not await client.is_user_authorized():
                raise RuntimeError("Catalog Telethon session avtorizatsiyadan o'tmagan")
            return await scan_donor_channel_with_client(client, donor, db=db, limit=limit, dry_run=dry_run)
        finally:
            await client.disconnect()


_DONOR_COOLDOWN_UNTIL: dict[int, float] = {}
_DONOR_MSG_FAIL_COUNTS: dict[tuple[int, int], int] = {}
_TASHKENT_TZ = timezone(timedelta(hours=5))


def is_render_donor_auto_enabled() -> bool:
    """Return True only when Render background auto-polling of donor channels is explicitly enabled."""
    raw = os.getenv("RENDER_DONOR_AUTO_ENABLED", "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


async def _count_today_donor_published(db: Any) -> int:
    from sqlalchemy import func as sa_func, select as sa_select
    from app.infrastructure.db.models.movie import MovieModel
    from app.infrastructure.db.models.series import EpisodeModel, SeasonModel, SeriesModel

    now_uz = datetime.now(_TASHKENT_TZ)
    day_start_naive = now_uz.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc).replace(tzinfo=None)
    m_cnt = (
        await db.scalar(
            sa_select(sa_func.count(MovieModel.id)).where(
                MovieModel.source_type.like("tg:%"),
                MovieModel.created_at >= day_start_naive,
            )
        )
    ) or 0
    ep_cnt = (
        await db.scalar(
            sa_select(sa_func.count(EpisodeModel.id))
            .join(SeasonModel, EpisodeModel.season_id == SeasonModel.id)
            .join(SeriesModel, SeasonModel.series_id == SeriesModel.id)
            .where(SeriesModel.source_type.like("tg:%"), EpisodeModel.created_at >= day_start_naive)
        )
    ) or 0
    return int(m_cnt) + int(ep_cnt)


async def _load_series_restore_context(db: Any, series_id: int) -> tuple[Any, Any, set[tuple[int, int]]]:
    from sqlalchemy import select as sa_select
    from app.infrastructure.db.models.series import EpisodeModel, SeasonModel, SeriesModel
    from app.infrastructure.db.models.source import SourceModel
    from app.infrastructure.db.models.translation import EpisodeTranslationModel

    s_row = await db.get(SeriesModel, int(series_id))
    if not s_row or not getattr(s_row, "source_id", None):
        return s_row, None, set()
    src_row = await db.get(SourceModel, int(s_row.source_id))
    ep_rows = (
        await db.execute(
            sa_select(SeasonModel.season_number, EpisodeModel.episode_number)
            .join(EpisodeModel, EpisodeModel.season_id == SeasonModel.id)
            .join(EpisodeTranslationModel, EpisodeTranslationModel.episode_id == EpisodeModel.id)
            .where(SeasonModel.series_id == int(series_id))
        )
    ).all()
    existing = {(int(sn), int(ep)) for sn, ep in ep_rows if sn is not None and ep is not None}
    return s_row, src_row, existing


async def _restore_one_topic_episode(
    client: Any,
    db: Any,
    series_row: Any,
    msg: Any,
    parsed: dict[str, Any],
    tmdb_seasons: dict[int, int] | None = None,
    src_row: Any = None,
) -> bool:
    from sqlalchemy import select as sa_select
    from telethon.utils import pack_bot_file_id
    from app.application.series.series_service import SeriesService
    from app.core.admission_gate import promote_to_published
    from app.core.cache import invalidate_media_cache
    from app.core.config import settings as _cfg
    from app.domain.series.entities import EpisodeCreate, SeasonCreate
    from app.infrastructure.db.models.series import EpisodeModel, SeasonModel
    from app.infrastructure.db.models.translation import EpisodeTranslationModel
    from app.infrastructure.db.repositories.series_repository import SeriesRepository
    from app.infrastructure.telegram.telegram_client import telegram_client
    from scraper.config import STORAGE_CHANNEL_ID

    storage_id = int(os.getenv("STORAGE_CHANNEL_ID") or STORAGE_CHANNEL_ID or "0")
    if not storage_id:
        raise RuntimeError("STORAGE_CHANNEL_ID sozlanmagan")
    dur_sec = await _extract_video_duration_sec(client, msg, None, parsed=parsed, meta={}, kind="episode")
    if not dur_sec:
        raise ValueError("duration_missing")
    parsed["duration_seconds"] = dur_sec
    parsed["duration_minutes"] = max(1, round(dur_sec / 60))

    s_num, ep_num = int(parsed.get("season_number") or 1), int(parsed.get("episode_number") or 1)
    title = str(series_row.title or "Serial")
    media_to_send = getattr(msg.media, "document", msg.media) if hasattr(msg, "media") and msg.media else msg
    caption = f"📺 <b>{title}</b> ({s_num}-mavsum, {ep_num}-qism)"
    sent = await client.send_file(await client.get_input_entity(storage_id), file=media_to_send, caption=caption, supports_streaming=True, parse_mode="html")
    bot_file_id = pack_bot_file_id(sent.media)

    try:
        meta_gate = {"tmdb_seasons": tmdb_seasons} if tmdb_seasons else {}
        await _run_post_upload_gates(db, kind="episode", bot_file_id=bot_file_id, storage_msg_id=sent.id, parsed=parsed, meta=meta_gate)
        try:
            await _verify_vision_match(
                client, sent, title, kind="episode", season_number=s_num, episode_number=ep_num,
                original_title=getattr(series_row, "original_title", None), title_en=getattr(series_row, "title_en", None), release_year=getattr(series_row, "release_year", None),
            )
        except ValueError as v_err:
            if not str(v_err).startswith("vision_unavailable:"):
                raise
            logger.warning("Topic restore continuing fail-open on %s S%sE%s: %s", title, s_num, ep_num, v_err)
    except Exception:
        await _safe_delete_storage(client, storage_id, getattr(sent, "id", None))
        raise

    repo = SeriesRepository(db)
    svc = SeriesService(repo, telegram_client)
    season = (await db.execute(sa_select(SeasonModel).where(SeasonModel.series_id == int(series_row.id), SeasonModel.season_number == s_num).limit(1))).scalar_one_or_none()
    season_id = int(season.id) if season else int((await svc.create_season(SeasonCreate(series_id=int(series_row.id), season_number=s_num, title=f"{s_num}-mavsum"))).id)
    ep = (await db.execute(sa_select(EpisodeModel).where(EpisodeModel.season_id == season_id, EpisodeModel.episode_number == ep_num).limit(1))).scalar_one_or_none()
    ep_id = int(ep.id) if ep else int((await svc.create_episode(EpisodeCreate(season_id=season_id, episode_number=ep_num, title=f"{ep_num}-qism"))).id)
    if ep and (await db.execute(sa_select(EpisodeTranslationModel.id).where(EpisodeTranslationModel.episode_id == ep_id).limit(1))).scalar_one_or_none():
        await _safe_delete_storage(client, storage_id, getattr(sent, "id", None))
        return False

    await repo.add_episode_translation(
        episode_id=ep_id, language=parsed.get("language") or "O'zbekcha", telegram_file_id=bot_file_id,
        storage_channel_message_id=sent.id, file_size_bytes=parsed.get("file_size_bytes"), quality=parsed.get("quality"),
    )
    from app.infrastructure.db.models.series import SeriesModel

    live_series = (await db.get(SeriesModel, int(series_row.id))) or series_row
    await promote_to_published(db, live_series, source="topic_restore", source_key=f"series:{series_row.id}:S{s_num}E{ep_num}")
    await db.commit()

    ep_row = await db.get(EpisodeModel, ep_id)
    ep_code = str(getattr(ep_row, "short_code", None) or getattr(ep_row, "code", None) or f"s_{series_row.id}")
    reply_html = _build_donor_indexed_reply(
        title=title, year=getattr(series_row, "release_year", None), is_series=True, season_number=s_num, episode_number=ep_num,
        code_label=ep_code, primary_code=ep_code, series_id=int(series_row.id), language=parsed.get("language") or "O'zbekcha",
        duration_sec=dur_sec, storage_msg_id=sent.id, bot_username=getattr(_cfg, "BOT_USERNAME", "MediaPlusOfficialBot"),
        website_url=getattr(_cfg, "WEBSITE_URL", "https://kinochi-project-alpha.vercel.app"),
    )
    if getattr(src_row, "chat_id", None) and getattr(src_row, "topic_id", None):
        await _send_topic_indexed_via_bot(int(src_row.chat_id), int(src_row.topic_id), int(msg.id), reply_html)
    await invalidate_media_cache("series")
    await _notify_backend_cache_invalidate()
    return True


async def restore_series_from_topic_with_client(
    client: Any,
    db: Any,
    *,
    series_id: int,
    max_forward: int | None = 4,
    progress_cb: Any = None,
) -> dict[str, Any]:
    """Chronologically scan a series forum topic and restore missing episodes sorted by (season, episode)."""
    from types import SimpleNamespace
    from app.core.quota_budget import trim_process_memory

    series_row, src_row, existing = await _load_series_restore_context(db, series_id)
    if not series_row or not src_row or not getattr(src_row, "chat_id", None) or not getattr(src_row, "topic_id", None):
        return {"restored": 0, "remaining": 0, "skipped": 0, "errors": 0, "last_error": None}

    series_title = str(getattr(series_row, "title", None) or f"Serial #{series_id}")
    series_snap = SimpleNamespace(
        id=int(getattr(series_row, "id", series_id)),
        title=series_title,
        original_title=getattr(series_row, "original_title", None),
        title_en=getattr(series_row, "title_en", None),
        release_year=getattr(series_row, "release_year", None),
        source_id=getattr(series_row, "source_id", None),
    )
    src_snap = SimpleNamespace(
        id=getattr(src_row, "id", None),
        chat_id=int(src_row.chat_id),
        topic_id=int(src_row.topic_id),
    )

    peer = await client.get_input_entity(src_snap.chat_id)
    cur_season = 1
    candidates: dict[tuple[int, int], tuple[int, Any, dict[str, Any]]] = {}
    async for m in client.iter_messages(peer, reply_to=src_snap.topic_id, reverse=True, limit=250):
        if not _is_video_msg(m):
            continue
        raw_text = (getattr(m, "text", None) or getattr(m, "message", None) or "").strip()
        if "bazaga avtomatik indekslandi" in raw_text.lower():
            continue
        f = getattr(m, "file", None)
        parsed = parse_channel_video_post(
            text=raw_text, filename=getattr(f, "name", "") or "", duration_sec=int(getattr(f, "duration", 0) or 0),
            media_type_hint="series", file_size_bytes=int(getattr(f, "size", 0) or 0),
        )
        if parsed.get("season_explicit") and parsed.get("season_number"):
            cur_season = int(parsed["season_number"])
        elif parsed.get("episode_number") is not None:
            parsed["season_number"] = cur_season
        ep_num, s_num = parsed.get("episode_number"), parsed.get("season_number")
        if not s_num or not ep_num:
            continue
        key = (int(s_num), int(ep_num))
        if key not in existing and key not in candidates:
            candidates[key] = (int(getattr(m, "id", 0) or 0), m, parsed)

    ordered = [candidates[k] for k in sorted(candidates)]
    _, tmdb_seasons = await _resolve_existing_series_tmdb_and_seasons(db, series_id) if db is not None else (None, {})
    restored = skipped = errors = 0
    last_err: str | None = None
    processed_keys: set[tuple[int, int]] = set()
    for _mid, m, parsed in ordered:
        if max_forward is not None and (restored >= int(max_forward) or errors >= int(max_forward)):
            break
        key = (int(parsed["season_number"]), int(parsed["episode_number"]))
        if progress_cb:
            await progress_cb(f"{series_title} ({key[0]}-mavsum, {key[1]}-qism)", 60)
        try:
            ok = await _restore_one_topic_episode(client, db, series_snap, m, parsed, tmdb_seasons=tmdb_seasons, src_row=src_snap)
            restored += 1 if ok else 0
            skipped += 0 if ok else 1
        except Exception as ep_err:
            errors += 1
            last_err = f"S{key[0]}E{key[1]}: {str(ep_err)[:220]}"
            logger.warning("Topic restore failed series=%s %s", series_id, last_err)
            if db is not None:
                try:
                    await db.rollback()
                except Exception:
                    pass
        finally:
            trim_process_memory()
        processed_keys.add(key)

    return {
        "restored": restored,
        "remaining": max(0, len(ordered) - len(processed_keys)),
        "skipped": skipped,
        "errors": errors,
        "last_error": last_err,
    }


async def restore_movie_from_topic_with_client(
    client: Any,
    db: Any,
    *,
    movie_id: int,
) -> dict[str, Any]:
    """Attach & publish the uploaded video from an existing movie's Telegram forum topic using 25% manual tolerance."""
    from sqlalchemy import select as sa_select
    from telethon.utils import pack_bot_file_id
    from app.core.admission_gate import promote_to_published
    from app.core.cache import invalidate_media_cache
    from app.core.channel_announcer import maybe_enqueue_channel_announcement
    from app.core.channel_digest import maybe_enqueue_channel_digest
    from app.core.config import settings as _cfg
    from app.infrastructure.db.models.movie import MovieModel
    from app.infrastructure.db.models.translation import MovieTranslationModel
    from app.infrastructure.db.repositories.movie_repo import MovieRepositoryImpl
    from scraper.config import STORAGE_CHANNEL_ID

    m_row = await db.get(MovieModel, int(movie_id))
    if not m_row or not getattr(m_row, "source_chat_id", None) or not getattr(m_row, "source_topic_id", None):
        return {"restored": 0, "skipped": 1, "errors": 0, "last_error": "movie_or_topic_missing"}

    has_tr = (await db.execute(sa_select(MovieTranslationModel.id).where(MovieTranslationModel.movie_id == int(movie_id)).limit(1))).scalar_one_or_none()
    if has_tr is not None:
        return {"restored": 0, "skipped": 1, "errors": 0, "last_error": None}

    storage_id = int(os.getenv("STORAGE_CHANNEL_ID") or STORAGE_CHANNEL_ID or "0")
    if not storage_id:
        raise RuntimeError("STORAGE_CHANNEL_ID sozlanmagan")

    peer = await client.get_input_entity(int(m_row.source_chat_id))
    video_msg = None
    async for m in client.iter_messages(peer, reply_to=int(m_row.source_topic_id), reverse=True, limit=30):
        if _is_video_msg(m):
            video_msg = m
            break
    if not video_msg:
        return {"restored": 0, "skipped": 1, "errors": 0, "last_error": "no_video_in_topic"}

    raw_text = (getattr(video_msg, "text", None) or getattr(video_msg, "message", None) or "").strip()
    f = getattr(video_msg, "file", None)
    parsed = parse_channel_video_post(
        text=raw_text,
        filename=getattr(f, "name", "") or "",
        duration_sec=int(getattr(f, "duration", 0) or 0),
        media_type_hint="movie",
        file_size_bytes=int(getattr(f, "size", 0) or 0),
    )
    dur_sec = await _extract_video_duration_sec(client, video_msg, None, parsed=parsed, meta={"runtime": getattr(m_row, "runtime", None)}, kind="movie")
    if dur_sec:
        parsed["duration_seconds"] = dur_sec
        parsed["duration_minutes"] = max(1, round(dur_sec / 60))

    title = str(getattr(m_row, "title", None) or f"Kino #{movie_id}")
    year = getattr(m_row, "release_year", None)
    media_to_send = getattr(video_msg.media, "document", video_msg.media) if hasattr(video_msg, "media") and video_msg.media else video_msg
    cap = f"🍿 <b>{html.escape(title)}</b>" + (f"\n📅 <b>Yili:</b> {year}" if year else "")
    sent = await client.send_file(await client.get_input_entity(storage_id), file=media_to_send, caption=cap, supports_streaming=True, parse_mode="html")
    bot_file_id = pack_bot_file_id(sent.media)

    try:
        meta_gate = {"runtime": getattr(m_row, "runtime", None), "runtime_tolerance_percent": 25}
        await _run_post_upload_gates(db, kind="movie", bot_file_id=bot_file_id, storage_msg_id=sent.id, parsed=parsed, meta=meta_gate)
    except Exception:
        await _safe_delete_storage(client, storage_id, getattr(sent, "id", None))
        raise

    repo = MovieRepositoryImpl(db)
    await repo.add_translation(
        movie_id=int(movie_id),
        language=parsed.get("language") or "O'zbekcha",
        telegram_file_id=bot_file_id,
        storage_channel_message_id=sent.id,
        file_size_bytes=parsed.get("file_size_bytes"),
        quality=parsed.get("quality"),
    )
    await promote_to_published(db, m_row, source="topic_restore", source_key=f"movie:{movie_id}")
    await maybe_enqueue_channel_announcement(db, media_type="movie", media_id=int(movie_id))
    await maybe_enqueue_channel_digest(db, media_type="movie", media_id=int(movie_id))
    await db.commit()

    m_code = str(getattr(m_row, "short_code", None) or getattr(m_row, "code", None) or movie_id)
    reply_html = _build_donor_indexed_reply(
        title=title, year=year, is_series=False, code_label=str(getattr(m_row, "code", None) or m_code),
        primary_code=m_code, language=parsed.get("language") or "O'zbekcha", duration_sec=dur_sec,
        storage_msg_id=sent.id, media_id=int(movie_id), bot_username=getattr(_cfg, "BOT_USERNAME", "MediaPlusOfficialBot"),
        website_url=getattr(_cfg, "WEBSITE_URL", "https://kinochi-project-alpha.vercel.app"),
    )
    await _send_topic_indexed_via_bot(int(m_row.source_chat_id), int(m_row.source_topic_id), int(video_msg.id), reply_html)
    await invalidate_media_cache("movie")
    await _notify_backend_cache_invalidate()
    return {"restored": 1, "skipped": 0, "errors": 0, "last_error": None}


async def process_donor_channel_requests() -> int:
    """Execute explicit admin UI probe/scan/topic-restore requests queued in DB on Render B worker."""
    from sqlalchemy import select as sa_select
    from app.core.quota_budget import ensure_render_memory_headroom, get_render_media_lock, trim_process_memory
    from app.infrastructure.db.models.donor_channel import DonorChannelModel
    from app.infrastructure.db.session import async_session_factory
    from scraper.catalog_worker import _build_telethon_client

    async with async_session_factory() as db:
        req_rows = (
            await db.execute(
                sa_select(DonorChannelModel)
                .where(DonorChannelModel.last_status.in_(("probe_requested", "scan_requested", "dry_run_requested", "restore_topic_requested", "inventory_requested")))
                .order_by(DonorChannelModel.updated_at.asc())
                .limit(2)
            )
        ).scalars().all()
        if not req_rows:
            return 0
        mem_ok, _ = ensure_render_memory_headroom()
        if not mem_ok:
            return 0
        client = _build_telethon_client()
        await client.connect()
        done = 0
        try:
            if not await client.is_user_authorized():
                return 0
            for d in req_rows:
                mode = d.last_status
                try:
                    if mode == "restore_topic_requested" and str(d.channel_ref or "").startswith("restore:series:"):
                        from types import SimpleNamespace

                        sid = int(str(d.channel_ref).split(":")[-1])
                        d_snap = SimpleNamespace(id=d.id, channel_ref=d.channel_ref, title=d.title)
                        async def _rest_cb(lbl: str, pct: int) -> None:
                            await report_donor_live_activity(state="running", donor=d_snap, title=lbl, media_type="series", stage="Topicdan qism tiklanmoqda", progress_pct=pct)

                        async with get_render_media_lock(), async_session_factory() as restore_db:
                            r_res = await restore_series_from_topic_with_client(client, restore_db, series_id=sid, max_forward=4, progress_cb=_rest_cb)
                        d.total_forwarded = int(d.total_forwarded or 0) + int(r_res["restored"])
                        d.last_scanned_at = datetime.now(timezone.utc)
                        d.last_status = "restore_topic_requested" if (r_res["remaining"] > 0 and r_res["restored"] > 0) else ("ready" if r_res["errors"] == 0 else "error")
                        d.last_error = None if r_res["errors"] == 0 else (r_res.get("last_error") or f"restore_errors:{r_res['errors']}")
                        await db.commit()
                        await report_donor_live_activity(
                            state="idle",
                            donor=d,
                            stage="Topic tiklash",
                            progress_pct=0,
                            last_summary=f"{d.title or sid}: {r_res['restored']} ta qo'shildi, qoldi: {r_res['remaining']}",
                        )
                    elif mode == "restore_topic_requested" and str(d.channel_ref or "").startswith("restore:movie:"):
                        mid = int(str(d.channel_ref).split(":")[-1])
                        async with get_render_media_lock(), async_session_factory() as restore_db:
                            m_res = await restore_movie_from_topic_with_client(client, restore_db, movie_id=mid)
                        d.total_forwarded = int(d.total_forwarded or 0) + int(m_res["restored"])
                        d.last_scanned_at = datetime.now(timezone.utc)
                        d.last_status = "ready" if m_res["errors"] == 0 else "error"
                        d.last_error = m_res.get("last_error")
                        await db.commit()
                    elif mode == "inventory_requested":
                        from scraper.donor_inventory import collect_donor_2026_inventory, format_inventory_summary, load_db_match_index, send_inventory_report_to_admin

                        ent = await _resolve_telethon_entity(client, d.channel_ref)
                        db_idx = await load_db_match_index(db)
                        inv = await collect_donor_2026_inventory(client, d, entity=ent, db_index=db_idx)
                        sent = await send_inventory_report_to_admin(inv, db)
                        d.telegram_chat_id = inv.get("telegram_chat_id") or d.telegram_chat_id
                        d.forwards_allowed = inv.get("forwards_allowed")
                        d.last_status = "ready"
                        d.last_error = None if sent else "inventory_telegram_delivery_failed"
                        await db.commit()
                        await report_donor_live_activity(
                            state="idle", donor=d, stage="2026 Inventar", progress_pct=0,
                            last_summary=format_inventory_summary(inv).replace("\n", " | "),
                        )
                    elif mode == "probe_requested":
                        ent = await _resolve_telethon_entity(client, d.channel_ref)
                        d.forwards_allowed = not bool(getattr(ent, "noforwards", False))
                        raw_id = int(getattr(ent, "id", 0) or 0)
                        if raw_id:
                            d.telegram_chat_id = raw_id if raw_id < 0 else int(f"-100{raw_id}")
                        if getattr(ent, "title", None):
                            d.title = ent.title
                        d.last_status = "ready" if d.forwards_allowed else "noforwards"
                        d.last_probed_at = datetime.now(timezone.utc)
                        await db.commit()
                    else:
                        async with get_render_media_lock():
                            await scan_donor_channel_with_client(
                                client, d, db=db, limit=3, dry_run=(mode == "dry_run_requested")
                            )
                    done += 1
                except Exception as req_err:
                    d.last_status = "error"
                    d.last_error = str(req_err)[:500]
                    await db.commit()
            return done
        finally:
            await client.disconnect()
            trim_process_memory()


async def run_donor_channels_tick(*, limit_per_channel: int = 2) -> dict[str, Any]:
    """Render-safe bounded donor channel tick with memory lock, headroom, daily cap, and FloodWait cooldown."""
    if not is_render_donor_auto_enabled():
        return {"channels": 0, "skipped": "donor_auto_disabled"}

    from app.core.quota_budget import ensure_render_memory_headroom, get_render_media_lock, trim_process_memory

    mem_ok, free_mb = ensure_render_memory_headroom()
    if not mem_ok:
        return {"channels": 0, "skipped": "low_memory", "free_mb": free_mb}

    from sqlalchemy import select as sa_select
    from telethon.errors import FloodWaitError
    from app.infrastructure.db.models.donor_channel import DonorChannelModel
    from app.infrastructure.db.session import async_session_factory
    from scraper.catalog_worker import _build_telethon_client

    raw_cap = (os.getenv("RENDER_DONOR_DAILY_LIMIT", "0") or "0").strip()
    daily_cap = max(0, int(raw_cap)) if raw_cap.lstrip("-").isdigit() else 0
    bounded_lim = max(1, min(2, int(limit_per_channel or 2)))

    async with async_session_factory() as db:
        if daily_cap > 0 and await _count_today_donor_published(db) >= daily_cap:
            return {"channels": 0, "skipped": "donor_daily_limit"}

        now_ts = time.time()
        rows = (
            await db.execute(
                sa_select(DonorChannelModel)
                .where(DonorChannelModel.is_active.is_(True), DonorChannelModel.auto_poll.is_(True))
                .order_by(DonorChannelModel.last_scanned_at.asc().nullsfirst(), DonorChannelModel.id.asc())
                .limit(5)
            )
        ).scalars().all()
        target = next((r for r in rows if r.forwards_allowed is not False and _DONOR_COOLDOWN_UNTIL.get(r.id, 0) <= now_ts), None)
        if not target:
            return {"channels": 0, "forwarded": 0}

        client = _build_telethon_client()
        await client.connect()
        try:
            if not await client.is_user_authorized():
                return {"channels": 0, "skipped": "unauthorized"}
            async with get_render_media_lock():
                res = await scan_donor_channel_with_client(
                    client, target, db=db, limit=10, max_forward=bounded_lim, dry_run=False
                )
            return {"channels": 1, "forwarded": int(res.get("forwarded") or 0), "channel": target.channel_ref}
        except FloodWaitError as fw:
            wait_sec = min(3600, max(60, int(getattr(fw, "seconds", 300) or 300)))
            _DONOR_COOLDOWN_UNTIL[target.id] = time.time() + wait_sec
            target.last_status = f"flood_wait:{wait_sec}s"
            target.last_error = f"Telegram FloodWait: {wait_sec}s"
            await db.commit()
            return {"channels": 1, "forwarded": 0, "flood_wait": wait_sec}
        finally:
            await client.disconnect()
            trim_process_memory()
