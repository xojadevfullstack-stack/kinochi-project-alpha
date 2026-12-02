"""Platform compliance and content-safety policy gate for SMM generation & publishing."""
from __future__ import annotations

import os
import re
from typing import Optional, Tuple

_ADULT_PATTERNS = re.compile(
    r"\b(?:18\+|erotik\w*|erotic\w*|porn\w*|hentai|ecchi|adult|xxx|nsfw)\b",
    re.IGNORECASE,
)
_BANNED_SPAM_TERMS = re.compile(
    r"(?:1xbet|mostbet|melbet|pin-?up|linebet|betwinner|kazin\w*|stavka|bukmeker|bepul\s+(?:yuklab\s+olish|ko['ʻ’]?chirish)|skachat|pirat\w*|camrip|hdrezka|uzmovi|asilmedia|https?://\S*bit\.ly/\S*)",
    re.IGNORECASE,
)
_HTML_TAG_RE = re.compile(r"</?(?:b|i|code|strong|em|a|u|s|pre)[^>]*>", re.IGNORECASE)
_URL_RE = re.compile(r"https?://\S+|t\.me/\S+", re.IGNORECASE)
_ENGAGEMENT_BAIT_LINE = re.compile(
    r"(?:(?:izohga|kommentga|comment).{0,30}['\"ʻ’]?\+['\"ʻ’]?|['\"ʻ’]\+['\"ʻ’]\s*qoldiring|(?:like|layk)\s*bos\w*|obuna\s*bo['ʻ’]?lmasangiz|follow4follow|\bf4f\b)",
    re.IGNORECASE,
)

_PLATFORM_MAX_BYTES = {
    "telegram": 50 * 1024 * 1024,
    "instagram": 300 * 1024 * 1024,
    "facebook": 300 * 1024 * 1024,
    "youtube": 256 * 1024 * 1024,
    "tiktok": 256 * 1024 * 1024,
}
_PLATFORM_DURATION_LIMITS = {
    "youtube": (3.0, 59.5),
    "tiktok": (5.0, 180.0),
    "instagram": (3.0, 89.5),
    "facebook": (3.0, 89.5),
    "telegram": (1.0, 300.0),
}
_PLATFORM_MAX_HASHTAGS = {"instagram": 5, "facebook": 5, "tiktok": 5, "youtube": 5}
_CAPTION_MAX_LEN = {
    "telegram": 1024,
    "tiktok": 2200,
    "instagram": 2200,
    "facebook": 2200,
    "youtube": 4900,
}


def is_media_smm_eligible(
    is_18_plus: bool = False,
    genres: Optional[str] = None,
    title: Optional[str] = None,
) -> Tuple[bool, Optional[str]]:
    """Reject 18+ or sexually explicit titles/genres before clip generation or publishing."""
    if is_18_plus:
        return False, "18+ kontent ijtimoiy tarmoqlar qoidasiga zid"
    combined = f"{genres or ''} {title or ''}"
    if m := _ADULT_PATTERNS.search(combined):
        return False, f"Taqiqlangan 18+/kattalar toifasi aniqlandi: {m.group(0)}"
    return True, None


def sanitize_caption_for_platform(platform: str, caption: str) -> str:
    """Clean HTML, gambling/piracy spam, engagement bait, and off-platform URLs per social platform policy."""
    plat = (platform or "").strip().lower()
    text = _BANNED_SPAM_TERMS.sub("", caption or "")
    if plat != "telegram":
        text = _HTML_TAG_RE.sub("", text)
        lines = [ln for ln in text.splitlines() if not _ENGAGEMENT_BAIT_LINE.search(ln)]
        text = "\n".join(lines)
    if plat in {"tiktok", "instagram", "facebook"}:
        text = _URL_RE.sub("", text)
    elif plat == "youtube":
        text = re.sub(r"https?://(?!t\.me/)\S+", "", text, flags=re.IGNORECASE)
    max_tags = _PLATFORM_MAX_HASHTAGS.get(plat)
    if max_tags:
        seen_tags = 0

        def _cap_tag(m: re.Match[str]) -> str:
            nonlocal seen_tags
            seen_tags += 1
            return m.group(0) if seen_tags <= max_tags else ""

        text = re.sub(r"#\w+", _cap_tag, text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text[: _CAPTION_MAX_LEN.get(plat, 2200)]


def check_publish_gate(
    platform: str,
    video_path: str,
    caption: str,
    duration_sec: Optional[float] = None,
    file_size_bytes: Optional[int] = None,
    is_18_plus: bool = False,
    has_unblurred_ad: bool = False,
    clip_mode: Optional[str] = None,
    ig_recommendable: bool = True,
    has_watermark: bool = False,
    copyright_shield_applied: bool = True,
) -> Tuple[bool, Optional[str]]:
    """Validate technical, Best Practice, and anti-strike rules before publishing."""
    plat = (platform or "").strip().lower()
    if is_18_plus:
        return False, "18+ kontent ijtimoiy tarmoqlarda taqiqlangan"
    if has_unblurred_ad:
        return False, "Tozalanmagan qimor/reklama banneri aniqlandi"
    if has_watermark and plat != "telegram":
        return False, "Begona watermark/reklama logotipi tavsiya algoritmi tomonidan bloklanadi"
    if plat == "instagram":
        if clip_mode and (clip_mode or "").strip().lower() == "scene":
            return False, "Instagram tavsiya qoidasi: xom 'scene' o'rniga ovozli rubrika talab qilinadi"
        if not ig_recommendable:
            return False, "Instagram tavsiya qoidasi: zo'ravonlik/alkogol/tamaki/provokatsion kadr cheklandi"
    elif plat == "facebook" and not ig_recommendable:
        return False, "Facebook tavsiya qoidasi: zo'ravonlik/alkogol/tamaki/provokatsion kadr cheklandi"
    if plat in {"youtube", "tiktok", "facebook"} and (clip_mode or "").strip().lower() == "scene" and not copyright_shield_applied:
        return False, "Copyright Strike xavfi: xom 'scene' uchun copyright_shield himoyasi shart"

    if duration_sec is not None and duration_sec > 0:
        min_s, max_s = _PLATFORM_DURATION_LIMITS.get(plat, (1.0, 300.0))
        if duration_sec < min_s:
            return False, f"{plat} uchun klip juda qisqa ({duration_sec:.1f}s < {min_s:.0f}s)"
        if duration_sec > max_s:
            if plat == "youtube":
                return False, f"YouTube Shorts 60s dan oshsa global Content ID blok xavfi bor ({duration_sec:.1f}s > 59.5s)"
            if plat in {"instagram", "facebook"}:
                return False, f"{plat.title()} Reels 90s dan oshsa tavsiya oqimidan tushib qoladi ({duration_sec:.1f}s > 89.5s)"
            return False, f"{plat} davomiylik limitidan oshdi ({duration_sec:.1f}s > {max_s:.0f}s)"

    size = file_size_bytes
    if size is None and video_path and os.path.exists(video_path):
        size = os.path.getsize(video_path)
    if size is not None:
        if size <= 0:
            return False, "Video fayli bo'sh (0 bayt)"
        max_bytes = _PLATFORM_MAX_BYTES.get(plat, 256 * 1024 * 1024)
        if size > max_bytes:
            return False, f"{plat} fayl hajmi limitidan oshdi ({size // (1024 * 1024)}MB > {max_bytes // (1024 * 1024)}MB)"

    if _ADULT_PATTERNS.search(caption or ""):
        return False, "Caption matnida 18+/NSFW kalit so'z aniqlandi"
    return True, None
