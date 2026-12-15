"""Weekly 4-Rubric SMM Planner, Media Selector & Uzbek Phonetic TTS Helper."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Iterable, Optional

from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.smm import SmmClipJobModel
from app.infrastructure.db.models.translation import MovieTranslationModel
from scraper.smm_policy_gate import is_media_smm_eligible

RUBRIC_MODES: tuple[str, ...] = ("tavsiya", "bilasizmi", "yangiliklar", "kadr_ortida")

# Mon(0)=Tavsiya, Wed(2)=Bilasizmi, Fri(4)=Yangiliklar, Sun(6)=Kadr Ortida at evening prime slot
WEEKLY_PRIME_SCHEDULE: dict[int, str] = {
    0: "tavsiya",
    2: "bilasizmi",
    4: "yangiliklar",
    6: "kadr_ortida",
}

_ONES = ("nol", "bir", "ikki", "uch", "to'rt", "besh", "olti", "yetti", "sakkiz", "to'qqiz")
_TENS = ("", "o'n", "yigirma", "o'ttiz", "qirq", "ellik", "oltmish", "yetmish", "sakson", "to'qson")


def _two_digits_uz(pair: str) -> str:
    n = int(pair)
    if pair.startswith("0") and len(pair) == 2:
        return f"nol {_ONES[int(pair[1])]}"
    t, o = divmod(n, 10)
    return _TENS[t] if o == 0 else f"{_TENS[t]} {_ONES[o]}"


def digits_to_uz_2plus2_spoken(code: str) -> str:
    """Read numeric code cleanly as 2+2 digit Uzbek pairs (e.g., 1012 -> \"o'n, o'n ikki\")."""
    digits = "".join(ch for ch in str(code or "") if ch.isdigit())
    if not digits:
        return ""
    if len(digits) == 4:
        return f"{_two_digits_uz(digits[:2])}, {_two_digits_uz(digits[2:])}"
    if len(digits) % 2 == 0 and len(digits) <= 6:
        return ", ".join(_two_digits_uz(digits[i : i + 2]) for i in range(0, len(digits), 2))
    return " ".join(_ONES[int(d)] for d in digits)


def uz_int_to_words(n: int) -> str:
    """Convert non-negative integer (0..999999) into natural Uzbek words."""
    if n < 0:
        return f"minus {uz_int_to_words(-n)}"
    if n < 10:
        return _ONES[n]
    if n < 100:
        return _two_digits_uz(f"{n:02d}")
    if n < 1000:
        h, rem = divmod(n, 100)
        head = "yuz" if h == 1 else f"{_ONES[h]} yuz"
        return head if rem == 0 else f"{head} {uz_int_to_words(rem)}"
    if n < 1_000_000:
        th, rem = divmod(n, 1000)
        head = "bir ming" if th == 1 else f"{uz_int_to_words(th)} ming"
        return head if rem == 0 else f"{head} {uz_int_to_words(rem)}"
    return " ".join(_ONES[int(d)] for d in str(n))


def lat_to_uz_cyrillic_tts(text: str) -> str:
    """Convert Latin Uzbek text to Cyrillic Uzbek for clean o' (ў), q, g' and foreign-letter TTS."""
    s = (
        (text or "")
        .replace("\u02bb", "'")
        .replace("\u02bc", "'")
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u2032", "'")
        .replace("`", "'")
        .replace("\u00b4", "'")
    )
    repl_multi = [
        ("O'", "Ў"), ("o'", "ў"),
        ("G'", "Ғ"), ("g'", "ғ"),
        ("SH", "Ш"), ("Sh", "Ш"), ("sh", "ш"),
        ("CH", "Ч"), ("Ch", "Ч"), ("ch", "ч"),
        ("YO", "Ё"), ("Yo", "Ё"), ("yo", "ё"),
        ("YA", "Я"), ("Ya", "Я"), ("ya", "я"),
        ("YU", "Ю"), ("Yu", "Ю"), ("yu", "ю"),
        ("YE", "Е"), ("Ye", "Е"), ("ye", "е"),
        ("TS", "Ц"), ("Ts", "Ц"), ("ts", "ц"),
    ]
    for a, b in repl_multi:
        s = s.replace(a, b)

    # Foreign consonant clusters absent in Uzbek alphabet so TTS never hits stray Latin 'c'/'w'
    s = re.sub(r"(?i)ck", "к", s)
    s = re.sub(r"(?<![A-Za-zА-Яа-яЎҒШЧЁЯЮЕЦҚҲўғшчёяюецқҳ])C(?=[eiyEIY])", "С", s)
    s = re.sub(r"c(?=[eiyEIY])", "с", s)

    # Initial/post-delimiter 'e' -> 'э' so Uzbek /e/ stays unpalatalized
    s = re.sub(r"(?<![A-Za-zЎҒШЧЁЯЮЕЦўғшчёяюец])E", "Э", s)
    s = re.sub(r"(?<![A-Za-zЎҒШЧЁЯЮЕЦўғшчёяюец])e", "э", s)
    # Only convert apostrophe strictly inside words to 'ъ'; drop decorative surrounding quotes
    s = re.sub(
        r"(?<=[A-Za-zА-Яа-яЎҒШЧЁЯЮЕЦҚҲўғшчёяюецқҳ])'(?=[A-Za-zА-Яа-яЎҒШЧЁЯЮЕЦҚҲўғшчёяюецқҳ])",
        "ъ",
        s,
    )
    s = s.replace("'", "").replace('"', "").replace("«", "").replace("»", "")

    cmap = str.maketrans({
        "A": "А", "B": "Б", "C": "К", "D": "Д", "E": "Е", "F": "Ф", "G": "Г", "H": "Ҳ",
        "I": "И", "J": "Ж", "K": "К", "L": "Л", "M": "М", "N": "Н", "O": "О", "P": "П",
        "Q": "Қ", "R": "Р", "S": "С", "T": "Т", "U": "У", "V": "В", "W": "В", "X": "Х",
        "Y": "Й", "Z": "З",
        "a": "а", "b": "б", "c": "к", "d": "д", "e": "е", "f": "ф", "g": "г", "h": "ҳ",
        "i": "и", "j": "ж", "k": "к", "l": "л", "m": "м", "n": "н", "o": "о", "p": "п",
        "q": "қ", "r": "р", "s": "с", "t": "т", "u": "у", "v": "в", "w": "в", "x": "х",
        "y": "й", "z": "з",
    })
    return s.translate(cmap)


def prepare_rubric_tts_text(text: str) -> str:
    """Normalize numerals/acronyms into spoken Uzbek words then transliterate to clean Cyrillic TTS."""
    s = str(text or "")
    s = re.sub(r"\bIMDb(?:-?da)?\b", "reytingda", s, flags=re.IGNORECASE)
    s = re.sub(r"\b3D\b", "uch de", s, flags=re.IGNORECASE)
    s = re.sub(r"(\d+)\s*%", lambda m: f"{uz_int_to_words(int(m.group(1)))} foiz", s)

    def _dec_repl(m: re.Match[str]) -> str:
        whole, frac = int(m.group(1)), m.group(2)
        if set(frac) == {"0"}:
            return uz_int_to_words(whole)
        return f"{uz_int_to_words(whole)} butun {uz_int_to_words(int(frac))}"

    s = re.sub(r"\b(\d{1,3})[.,](\d{1,2})\b", _dec_repl, s)
    s = re.sub(
        r"\b(\d{1,6})-(?=(yil|asr|qism|mavsum|o'rin|da|chi)\b)",
        lambda m: f"{uz_int_to_words(int(m.group(1)))}inchi ",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"\b(\d{1,6})\b", lambda m: uz_int_to_words(int(m.group(1))), s)
    s = re.sub(r"\b(\d+)\b", lambda m: " ".join(_ONES[int(d)] for d in m.group(1)), s)
    return lat_to_uz_cyrillic_tts(s)


def select_weekly_rubric(
    now_local: datetime,
    completed_today: Iterable[str] = (),
    completed_week: Iterable[str] = (),
    prime_hour_min: int = 19,
) -> str:
    """Return rubric clip_mode for evening prime slot (4/week) or 'scene' for daytime slots."""
    if now_local.hour < prime_hour_min:
        return "scene"
    today_set = {str(x).lower() for x in completed_today if x}
    if any(r in today_set for r in RUBRIC_MODES):
        return "scene"

    scheduled = WEEKLY_PRIME_SCHEDULE.get(now_local.weekday())
    if scheduled and scheduled not in today_set:
        return scheduled
    return "scene"


def select_daily_slot_mode(
    now_local: datetime,
    completed_today: Iterable[str] = (),
    completed_week: Iterable[str] = (),
) -> str:
    """Enforce 2x daily rubrics (11:00 & 21:00) + 1x upgraded scene (16:00) within 3 posts/day."""
    today_rubrics = [str(x).lower() for x in completed_today if str(x or "").lower() in RUBRIC_MODES]
    today_set = set(today_rubrics)
    if len(today_set) >= 2:
        return "scene"
    if now_local.hour < 14 and len(today_set) >= 1:
        return "scene"
    if 14 <= now_local.hour < 19:
        return "scene"

    wd = now_local.weekday()
    evening_pref = WEEKLY_PRIME_SCHEDULE.get(wd) or RUBRIC_MODES[wd % len(RUBRIC_MODES)]
    if evening_pref in RUBRIC_MODES:
        morning_pref = RUBRIC_MODES[(RUBRIC_MODES.index(evening_pref) + 1) % len(RUBRIC_MODES)]
    else:
        morning_pref = RUBRIC_MODES[wd % len(RUBRIC_MODES)]

    preferred = morning_pref if now_local.hour < 14 else evening_pref
    if preferred not in today_set:
        return preferred
    for mode in RUBRIC_MODES:
        if mode not in today_set:
            return mode
    return "scene"


async def pick_rubric_media(db: AsyncSession, rubric: str) -> Optional[dict[str, Any]]:
    """Select an unpublished-to-SMM published movie matching the requested editorial rubric."""
    norm = (rubric or "").strip().lower()
    used_ids = select(SmmClipJobModel.media_id).where(
        SmmClipJobModel.media_type == "movie",
        SmmClipJobModel.media_id.isnot(None),
    )
    used_codes = select(SmmClipJobModel.movie_code)
    has_storage = exists(
        select(MovieTranslationModel.id).where(
            MovieTranslationModel.movie_id == MovieModel.id,
            MovieTranslationModel.storage_channel_message_id.isnot(None),
        )
    )
    base_filters = [
        MovieModel.publish_status == "published",
        or_(MovieModel.is_18_plus.is_(False), MovieModel.is_18_plus.is_(None)),
        or_(
            MovieModel.imdb_rating >= 7.3,
            (MovieModel.imdb_rating.is_(None) & or_(MovieModel.release_year.is_(None), MovieModel.release_year >= 2024)),
        ),
        has_storage,
    ]
    if norm in ("bilasizmi", "kadr_ortida"):
        base_filters.append(MovieModel.tmdb_id.isnot(None))

    if norm == "yangiliklar":
        order = (
            (func.coalesce(MovieModel.release_year, 2025) >= 2023).desc(),
            MovieModel.created_at.desc(),
            func.coalesce(MovieModel.release_year, 0).desc(),
            func.coalesce(MovieModel.imdb_rating, 0.0).desc(),
            MovieModel.id.desc(),
        )
    else:
        order = (
            MovieModel.release_year.isnot(None).desc(),
            func.coalesce(MovieModel.imdb_rating, 0.0).desc(),
            func.coalesce(MovieModel.release_year, 0).desc(),
            MovieModel.id.desc(),
        )

    strict_filters = base_filters + [
        MovieModel.id.notin_(used_ids),
        func.coalesce(MovieModel.short_code, MovieModel.code).notin_(used_codes),
        MovieModel.code.notin_(used_codes),
    ]
    candidates = list((await db.execute(select(MovieModel).where(*strict_filters).order_by(*order).limit(6))).scalars().all())
    if not candidates:
        # Tier 2: allow high-rated movies that only had 'scene' jobs (completed/failed) and no active queue or prior rubric
        rubric_used_ids = select(SmmClipJobModel.media_id).where(
            SmmClipJobModel.media_type == "movie",
            SmmClipJobModel.media_id.isnot(None),
            SmmClipJobModel.clip_mode != "scene",
        )
        active_ids = select(SmmClipJobModel.media_id).where(
            SmmClipJobModel.media_type == "movie",
            SmmClipJobModel.media_id.isnot(None),
            SmmClipJobModel.status.in_(("generating", "waiting_approval", "scheduled", "publishing")),
        )
        active_codes = select(SmmClipJobModel.movie_code).where(
            SmmClipJobModel.status.in_(("generating", "waiting_approval", "scheduled", "publishing")),
        )
        tier2_filters = base_filters + [
            MovieModel.id.notin_(rubric_used_ids),
            MovieModel.id.notin_(active_ids),
            func.coalesce(MovieModel.short_code, MovieModel.code).notin_(active_codes),
            MovieModel.code.notin_(active_codes),
        ]
        candidates = list((await db.execute(select(MovieModel).where(*tier2_filters).order_by(*order).limit(6))).scalars().all())
    if not candidates:
        return None
    last_title = (
        await db.execute(select(SmmClipJobModel.title).order_by(SmmClipJobModel.id.desc()).limit(1))
    ).scalar_one_or_none() or ""
    last_prefix = re.split(r"[:\d]", last_title.lower())[0].strip()[:10]
    movie = candidates[0]
    if last_prefix and len(last_prefix) >= 5:
        for cand in candidates:
            cand_prefix = re.split(r"[:\d]", (cand.title or "").lower())[0].strip()[:10]
            if cand_prefix != last_prefix:
                movie = cand
                break
    ok, _ = is_media_smm_eligible(bool(getattr(movie, "is_18_plus", False)), movie.genres, movie.title)
    if not ok:
        return None
    pick_code = (getattr(movie, "short_code", None) or movie.code or "").strip()
    if not pick_code:
        return None
    return {
        "media_type": "movie",
        "media_id": movie.id,
        "movie_code": pick_code,
        "title": movie.title,
        "release_year": movie.release_year,
        "imdb_rating": movie.imdb_rating,
        "director": movie.director,
        "description": movie.description,
        "genres": movie.genres,
        "tmdb_id": movie.tmdb_id,
        "trailer_url": getattr(movie, "trailer_url", None),
        "poster_url": getattr(movie, "poster_url", None),
        "backdrop_url": getattr(movie, "backdrop_url", None),
    }
