"""Unified Autopilot Slice 2: language/quality cascade ranking and dynamic 2GB/4GB limit."""
from __future__ import annotations

import os
import re
from typing import Any

STANDARD_MAX_FILE_BYTES = 1990 * 1024 * 1024
PREMIUM_MAX_FILE_BYTES = 3980 * 1024 * 1024
_SIZE_DUP_TOLERANCE_BYTES = 100 * 1024


def normalize_language(raw: str | None) -> str:
    low = (raw or "").strip().lower()
    if any(k in low for k in ("o'zbek", "ozbek", "uzbek", "uzb")) or low == "uz":
        return "O'zbekcha"
    if any(k in low for k in ("rus", "рус")) or low == "ru":
        return "Ruscha"
    if any(k in low for k in ("ingliz", "english", "eng")) or low == "en":
        return "Inglizcha"
    return (raw or "O'zbekcha").strip() or "O'zbekcha"


def normalize_quality(raw: str | None) -> str:
    low = (raw or "").strip().lower()
    if any(k in low for k in ("4k", "2160", "uhd")):
        return "4K"
    if "1080" in low or "fhd" in low:
        return "1080p"
    if "720" in low:
        return "720p"
    if "480" in low or "sd" in low:
        return "480p"
    if "360" in low:
        return "360p"
    if "240" in low:
        return "240p"
    if any(k in low for k in ("camrip", "hdcam")) or re.search(r"\bcam\b", low):
        return "CAMRip"
    if any(k in low for k in ("hdts", "telesync", "telecine", "dvdscr", "screener")) or re.search(r"\bts\b", low):
        return "TS"
    if "hd" in low:
        return "720p"
    return (raw or "").strip()


def language_rank(lang: str | None) -> int:
    norm = normalize_language(lang)
    if norm == "O'zbekcha":
        return 0
    if norm == "Ruscha":
        return 1
    if norm == "Inglizcha":
        return 2
    return 3


def quality_rank(quality: str | None) -> int:
    norm = normalize_quality(quality)
    return {
        "4K": 60,
        "2160p": 60,
        "1080p": 50,
        "720p": 40,
        "480p": 30,
        "360p": 20,
        "TS": 10,
        "CAMRip": 10,
        "240p": 0,
    }.get(norm, 15)


def decide_translation_action(
    existing_translations: list[dict[str, Any]],
    new_language: str,
    new_quality: str | None,
    new_size_bytes: int | None = None,
) -> str:
    """Decide whether incoming file is duplicate, lower quality, upgrade, or new language."""
    target_lang = normalize_language(new_language)
    new_q_norm = normalize_quality(new_quality)
    new_q_rank = quality_rank(new_q_norm)
    new_size = int(new_size_bytes or 0)

    best_same_lang_rank: int | None = None
    best_same_lang_has_label = False
    for tr in existing_translations or []:
        tr_size = int(tr.get("file_size_bytes") or 0)
        if new_size > 0 and tr_size > 0 and abs(new_size - tr_size) <= _SIZE_DUP_TOLERANCE_BYTES:
            return "skip_duplicate"
        tr_lang = normalize_language(tr.get("language"))
        if tr_lang != target_lang:
            continue
        tr_q_norm = normalize_quality(tr.get("quality") or tr.get("language"))
        tr_has_q = bool((tr.get("quality") or "").strip())
        tr_q_rank = quality_rank(tr_q_norm)
        if best_same_lang_rank is None or tr_q_rank > best_same_lang_rank:
            best_same_lang_rank = tr_q_rank
            best_same_lang_has_label = tr_has_q
        elif tr_q_rank == best_same_lang_rank and tr_has_q:
            best_same_lang_has_label = True

    if best_same_lang_rank is None:
        return "add_language"
    if new_q_rank == best_same_lang_rank:
        return "skip_duplicate"
    if not best_same_lang_has_label:
        # Legacy rows with quality=None may already be HD; only replace with 720p+.
        return "upgrade_quality" if new_q_rank >= quality_rank("720p") else "skip_lower_quality"
    if new_q_rank > best_same_lang_rank:
        return "upgrade_quality"
    return "skip_lower_quality"


def get_donor_max_file_bytes(*, is_premium: bool = False) -> int:
    """Return dynamic Telegram upload/forward cap: 2 GB standard, 4 GB Premium (never > 4 GB)."""
    raw = os.getenv("MAX_DONOR_FILE_GB", "").strip()
    if raw:
        try:
            gb = max(1.0, min(4.0, float(raw)))
            if gb >= 3.9:
                return PREMIUM_MAX_FILE_BYTES
            if gb <= 2.0:
                return min(STANDARD_MAX_FILE_BYTES, int(gb * 1024 * 1024 * 1024))
            return min(PREMIUM_MAX_FILE_BYTES, int(gb * 1024 * 1024 * 1024))
        except ValueError:
            pass
    return PREMIUM_MAX_FILE_BYTES if is_premium else STANDARD_MAX_FILE_BYTES
