import re
import os
import base64
import asyncio
import logging
from typing import Optional, Dict, Any, Tuple

logger = logging.getLogger(__name__)

def classify_vision_outcome(ok: bool, err_msg: str | None) -> str:
    """Classify Vision Gate result into 'publish', 'retry_later' (outage/429/unconfirmed), or 'reject'."""
    if ok:
        return "publish"
    low = str(err_msg or "").lower()
    if any(
        tok in low
        for tok in (
            "vision_unavailable",
            "429",
            "resource_exhausted",
            "timeout",
            "unconfirmed",
            "inconclusive",
        )
    ):
        return "retry_later"
    return "reject"


def detect_filename_episode_anomaly(filename: Optional[str], expected_season: int, expected_episode: int) -> Optional[str]:
    """
    Fayl nomida qism raqami ko'rsatilgan bo'lsa, u kutilgan qism raqamiga
    mos keladimi-yo'qligini tekshiradi.
    Masalan:
      'mob psixo(1s) 6.mp4' -> ep=6, expected=1 -> Anomaliya!
      'ARRA-ODAM {6-qism}.mp4' -> ep=6, expected=1 -> Anomaliya!
      'ko'k zindon {5-qism}.mp4' -> ep=5, expected=1 -> Anomaliya!
      '6.mp4' -> ep=6, expected=1 -> Anomaliya!
    """
    if not filename:
        return None

    fn = str(filename).strip()
    # Strip extension, resolution, fps and codec tokens so they never mimic S/E codes
    base_name = os.path.splitext(fn)[0].strip()
    clean_name = re.sub(
        r"(?:^|[\W_])(?:\d{3,4}[xх](?:240|360|480|720|1080|1440|2160)|(?:240|360|480|720|1080|1440|2160)p|4k|60fps|x264|x265|hevc2?|10bit)(?=$|[\W_])",
        " ",
        base_name,
        flags=re.IGNORECASE,
    ).strip()

    # 1. Exact number filename like '6.mp4' or '06.mp4'
    if clean_name.isdigit():
        num = int(clean_name)
        if num != expected_episode:
            return f"Filename is purely episode number '{num}', but expected episode is '{expected_episode}'"
        return None

    # 1b. Combined multi-episode pack like '17-18 qism' or '1-2 ep'
    range_match = re.search(
        r"\b(\d{1,3})\s*[-–]\s*(\d{1,3})\s*(?:-?\s*qism|-?\s*seriya|серия|\bep(?:isode)?)\b",
        clean_name,
        re.IGNORECASE,
    )
    if range_match:
        lo, hi = int(range_match.group(1)), int(range_match.group(2))
        if lo < hi <= lo + 25:
            return f"Filename is a multi-episode range ({lo}-{hi}), expected single episode '{expected_episode}'"

    # 2. Uzbek/Russian/English suffix or prefix pattern ('6-qism', 'Qism 6', 'Episode 18', 'Ep06', 'Серия 17')
    qism_match = re.search(
        r"(\d{1,3})\s*(?:-?\s*qism|-?\s*seriya|серия|\bep\b|\be\b)|(?:\bqism|\bseriya|серия|\bepisode|\bep)\s*[-:.# ]*\s*(\d{1,3})\b",
        clean_name,
        re.IGNORECASE,
    )
    if qism_match:
        detected_ep = int(qism_match.group(1) or qism_match.group(2))
        if detected_ep != expected_episode:
            return f"Filename indicates episode '{detected_ep}' ({qism_match.group(0)}), but expected episode is '{expected_episode}'"
        return None

    # 3. Standard S01E06 / S2_12 / 1x06 / Title_1_2_1080 patterns
    se_match = re.search(
        r"s(\d+)[\s_-]*e(\d+)|(?:^|[\W_])s(\d+)[_-](\d{1,3})(?=$|[\W_])|(?:^|[\W_])(\d{1,2})x(\d{1,3})(?=$|[\W_])",
        clean_name,
        re.IGNORECASE,
    )
    if se_match:
        if se_match.group(2):
            ep_found = int(se_match.group(2))
        elif se_match.group(4):
            ep_found = int(se_match.group(4))
        else:
            ep_found = int(se_match.group(6))
        if ep_found != expected_episode:
            return f"Filename S/E code indicates episode '{ep_found}', but expected episode is '{expected_episode}'"
        return None

    pair_match = re.search(r"(?:^|[\s_-])(\d{1,2})_(\d{1,3})(?=[\s_-]|$)", clean_name)
    if pair_match:
        s_found, ep_found = int(pair_match.group(1)), int(pair_match.group(2))
        if s_found == expected_season:
            if ep_found == expected_episode:
                return None
            return f"Filename contains number '{ep_found}', mismatching expected episode '{expected_episode}'"

    # 3b. Trailing Telegram duplicate counter '(1)' when expected episode is already in stem (e.g. '115(1)', 'Hunter22(1)')
    dup_stripped = re.sub(r"\s*\(\d{1,2}\)\s*$", "", clean_name).strip()
    if dup_stripped != clean_name and re.search(rf"(?<!\d)0*{expected_episode}(?!\d)", dup_stripped):
        return None

    # 4. Trailing number like 'mob psixo(1s) 6' or 'Кибер 6 Тг(1)' or 'Oshi_no_ko_06'
    # Match number separated by space, underscore, or parenthesis
    trailing_match = re.search(r"(?:[\s_\(\[\{]|^)(\d{1,3})(?:[\s_\)\]\}]|$)", clean_name)
    if trailing_match:
        detected_num = int(trailing_match.group(1))
        # Ignore release years (1900-2099)
        if not (1900 <= detected_num <= 2099):
            if detected_num != expected_episode:
                # If expected is 1 and detected is e.g. 6
                if expected_episode == 1 and detected_num > 1:
                    return f"Filename contains suspicious number '{detected_num}', while expected is episode 1"
                elif detected_num != expected_episode and detected_num > 0:
                    return f"Filename contains number '{detected_num}', mismatching expected episode '{expected_episode}'"

    return None


def detect_text_episode_anomaly(
    filename: Optional[str],
    caption: Optional[str],
    expected_season: int,
    expected_episode: int,
) -> Optional[str]:
    """Check both media filename and message caption for mismatched episode numbers across all sources."""
    for label, raw in (("filename", filename), ("caption", caption)):
        if not raw:
            continue
        err = detect_filename_episode_anomaly(raw, expected_season=expected_season, expected_episode=expected_episode)
        if err:
            return f"[{label}] {err}" if label == "caption" else err
    return None


def detect_duplicate_episode_signature(
    seen_sigs: Dict[Tuple[int, int], int],
    file_size: Optional[int],
    duration: Optional[int],
    episode_number: int,
) -> Optional[str]:
    """Reject identical donor MP4 (file_size + duration) uploaded twice under different episode slots."""
    try:
        sz = int(file_size or 0)
        dur = int(duration or 0)
        ep = int(episode_number)
    except (ValueError, TypeError):
        return None
    if sz < 100_000 or dur < 60:
        return None
    sig = (sz, dur)
    prev_ep = seen_sigs.get(sig)
    if prev_ep is not None and prev_ep != ep:
        return f"Duplicate episode media: ({sz} bytes, {dur}s) matches Episode {prev_ep}, rejected for Episode {ep}"
    seen_sigs[sig] = ep
    return None


def should_trigger_vision_check(kind: str, payload: Optional[Dict[str, Any]] = None) -> bool:
    """
    Universal Vision Gate: Har bir yuklanayotgan media fayli
    (har bir kino va barcha serial qismlari) 100% holatda AI Vision orqali
    haqiqiy kontentga mosligi tekshiriladi.
    """
    return True


def _compact_title(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def _is_detected_title_alias(expected_title: str, detected_title: str, extra_aliases: Optional[list[str]] = None) -> bool:
    det_c = _compact_title(detected_title)
    if len(det_c) < 3:
        return False
    candidates = [expected_title, *(extra_aliases or [])]
    try:
        from scraper.smart_enricher import ANIME_TITLE_MAP
        exp_c = _compact_title(expected_title)
        for k, entry in ANIME_TITLE_MAP.items():
            pool = [k, entry.get("uz", ""), entry.get("en", ""), entry.get("orig", ""), entry.get("ru", "")]
            if any(_compact_title(p) == exp_c or (exp_c and exp_c in _compact_title(p)) for p in pool if p):
                candidates.extend(pool)
    except Exception:
        pass
    for cand in candidates:
        cand_c = _compact_title(cand)
        if not cand_c:
            continue
        if det_c == cand_c:
            return True
        if len(det_c) >= 5 and len(cand_c) >= 5 and (det_c in cand_c or cand_c in det_c):
            return True
    return False


async def _extract_optional_thumb_b64(client, storage_msg) -> Optional[str]:
    """Safely fetch small (<300KB) Telegram video cover thumbnail to catch on-cover '6 qism' labels."""
    try:
        media = getattr(storage_msg, "media", None)
        doc = getattr(media, "document", None) or getattr(media, "video", None)
        thumbs = getattr(doc, "thumbs", None)
        if not (isinstance(thumbs, (list, tuple)) and len(thumbs) > 0):
            return None
        dl = getattr(client, "download_media", None)
        if not callable(dl):
            return None
        raw = await asyncio.wait_for(dl(storage_msg, file=bytes, thumb=-1), timeout=6.0)
        if isinstance(raw, (bytes, bytearray)) and 500 <= len(raw) <= 300_000:
            return base64.b64encode(bytes(raw)).decode("utf-8")
    except Exception:
        return None
    return None


async def verify_autopilot_media_vision(
    client,
    verifier,
    storage_msg,
    title: str,
    kind: str,
    season_number: Optional[int] = None,
    episode_number: Optional[int] = None,
    num_frames: int = 3,
    chunk_size_mb: int = 20,
    expected_aliases: Optional[list[str]] = None,
    pre_extracted_frames: Optional[list[str]] = None,
    pre_verified_result: Optional[Dict[str, Any]] = None,
    strict_identity: bool = False,
) -> Tuple[bool, Optional[str]]:
    """
    Avtopilot uchun yengil va xavfsiz AI Vision darvozasi:
    1. Agar oldindan olingan kadrlar bo'lmasa, video oqimidan 3 ta kadr olinadi.
    2. Gemini Vision orqali kadrlar kutilgan kontentga mosligi tekshiriladi.
    """
    if not storage_msg or not storage_msg.media:
        return True, None

    try:
        from app.core.quota_budget import check_and_consume_budget, get_render_media_lock

        frames = list(pre_extracted_frames) if pre_extracted_frames else []
        if not frames:
            async with get_render_media_lock():
                frames = await verifier.extract_frames_from_message(
                    client, storage_msg, num_frames=num_frames, chunk_size_mb=chunk_size_mb
                )
        thumb_b64 = await _extract_optional_thumb_b64(client, storage_msg)
        frames_for_vision = [*frames, thumb_b64] if thumb_b64 else list(frames)
        if not frames_for_vision:
            logger.warning(f"VisionGate: No frames decoded for '{title}'. Failing closed (vision_unavailable).")
            return False, f"vision_unavailable: '{title}' videodan kadr ajratib bo'lmadi"

        pre_conf = str((pre_verified_result or {}).get("confidence", "")).upper()
        if isinstance(pre_verified_result, dict) and pre_verified_result and pre_conf not in ("", "ERROR", "NONE"):
            res = pre_verified_result
        else:
            allowed, _ = await check_and_consume_budget("gemini_catalog", units=1)
            if not allowed:
                return False, "vision_unavailable: Kunlik Gemini katalog kvotasi tugadi"

            res = await verifier.verify_content(
                frames_b64=frames_for_vision,
                expected_title=title,
                expected_type=kind,
                expected_season=season_number,
                expected_episode=episode_number
            )

        is_match = res.get("is_match", False)
        det_title = (res.get("detected_title") or "").strip()
        det_season = res.get("detected_season")
        det_episode = res.get("detected_episode")
        reason = res.get("reason", "")
        confidence = str(res.get("confidence", "LOW")).upper()

        if confidence in ("ERROR", "NONE"):
            err_msg = f"vision_unavailable: {reason or 'Vision modeli javob bermadi'}"
            logger.warning(f"⏸️ VisionGate Paused ({title}): {err_msg}")
            return False, err_msg

        det_lower = det_title.lower()
        reason_lower = str(reason or "").lower()
        is_promo_ui = any(
            pk in det_lower or pk in reason_lower
            for pk in (
                "promotional interface",
                "streaming application",
                "streaming app",
                "promo interface",
                "app promo",
                "platform promo",
                "anitoob",
                "animeelar",
            )
        )
        is_inconclusive_title = (
            is_promo_ui
            or not det_title
            or det_lower in ("unknown", "none", "null", "n/a", "unidentified", "unclear", "noma'lum")
            or any(
                kw in det_lower
                for kw in (
                    "unknown",
                    "unidentified",
                    "watermark",
                    "studio intro",
                    "logo",
                    "promo",
                    "opening credits",
                    "cast credits",
                    "kinochilar",
                    "asilmedia",
                    "uzmovi",
                    "generic anime",
                    "anime scene",
                    "anime opening",
                    "opening scene",
                    "title card",
                    "closing credits",
                    "end credits",
                )
            )
        )

        if not is_match and _is_detected_title_alias(title, det_title, extra_aliases=expected_aliases):
            is_match = True

        if not is_match and not is_inconclusive_title:
            err_msg = f"Vision Mismatch ({len(frames)} frames): Kutilgan '{title}' S{season_number}E{episode_number}, lekin kadrda '{det_title}' ({reason})"
            logger.warning(f"🛑 VisionGate Rejected: {err_msg}")
            return False, err_msg

        if strict_identity and (
            not is_match
            or not _is_detected_title_alias(title, det_title, extra_aliases=expected_aliases)
        ):
            err_msg = (
                f"Vision Strict Identity Unconfirmed ({len(frames)} frames): Kutilgan '{title}', "
                f"aniqlandi '{det_title or 'inconclusive'}' ({reason})"
            )
            logger.warning(f"🛑 VisionGate Strict Rejected: {err_msg}")
            return False, err_msg

        if confidence in ("HIGH", "MEDIUM") and kind == "series" and not is_promo_ui:
            if episode_number is not None and det_episode is not None:
                try:
                    if int(det_episode) != int(episode_number):
                        err_msg = (
                            f"Vision Episode Mismatch ({len(frames)} frames): Kutilgan '{title}' S{season_number}E{episode_number}, "
                            f"lekin kadrda S{det_season}E{det_episode} ({reason})"
                        )
                        logger.warning(f"🛑 VisionGate Episode Rejected: {err_msg}")
                        return False, err_msg
                except (ValueError, TypeError):
                    pass
            if not is_inconclusive_title and season_number is not None and det_season is not None and (episode_number is None or int(episode_number) <= 26):
                try:
                    if int(det_season) != int(season_number):
                        err_msg = (
                            f"Vision Season Mismatch ({len(frames)} frames): Kutilgan '{title}' S{season_number}E{episode_number}, "
                            f"lekin kadrda S{det_season}E{det_episode} ({reason})"
                        )
                        logger.warning(f"🛑 VisionGate Season Rejected: {err_msg}")
                        return False, err_msg
                except (ValueError, TypeError):
                    pass

        return True, None
    except Exception as e:
        logger.error(f"VisionGate exception for '{title}': {e}. Failing closed.")
        return False, f"vision_unavailable: {e}"
