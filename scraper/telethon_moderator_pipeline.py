"""
Telethon-based Moderator Pipeline for Kinochi Project.
Fully compatible with MTProto Layer 229, modern Telegram media formats,
and seamless interaction with @asilmediabot and @UzmovieTV_Bot.
"""

import os
import sys
import io
import re
import html
import time
import random
import asyncio
import logging
import sqlite3
from typing import Optional, Dict, Any, List, Tuple
from datetime import datetime

if sys.platform == "win32":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
load_dotenv(os.path.join(BASE_DIR, "backend", ".env"))
load_dotenv(os.path.join(BASE_DIR, "bot", ".env"))
if os.path.join(BASE_DIR, "backend") not in sys.path:
    sys.path.insert(0, os.path.join(BASE_DIR, "backend"))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from telethon import TelegramClient, utils
from telethon.sessions import MemorySession, StringSession
from telethon.crypto import AuthKey
from telethon.tl.functions.messages import CreateForumTopicRequest, DeleteTopicHistoryRequest
from telethon.tl.types import Message
from telethon.errors import FloodWaitError
from scraper.fast_telethon import fast_download, fast_upload
from scraper.multipart_movie import (
    extract_movie_part_buttons,
    format_part_language,
    run_multipart_movie_if_applicable,
)

from scraper.config import (
    TELEGRAM_API_ID,
    TELEGRAM_API_HASH,
    TELEGRAM_STRING_SESSION,
    BOT_TOKEN,
    STORAGE_CHANNEL_ID,
    AUTO_TOPIC_CHAT_ID,
    TARGET_BOTS,
    is_uzmovi_bot_code_verified,
)
from scraper.queue_manager import QueueManager, QueueItem
from scraper.duplicate_checker import DuplicateChecker
from scraper.smart_enricher import enrich_movie_smart, clean_movie_title
from scraper.state_manager import StateManager
from scraper.autopilot_v2 import autopilot_engine

# Backend DB & Services
from sqlalchemy import select
from app.infrastructure.db.session import async_session_factory
from app.infrastructure.db.repositories.movie_repo import MovieRepositoryImpl
from app.application.movies.service import MovieService
from app.infrastructure.telegram.telegram_client import telegram_client
from app.infrastructure.db.repositories.series_repository import SeriesRepository
from app.application.series.series_service import SeriesService
from app.domain.series.entities import SeriesCreate, SeasonCreate, EpisodeCreate
from app.infrastructure.db.models.source import SourceModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import SeriesModel, SeasonModel, EpisodeModel
from app.infrastructure.db.models.category import CategoryModel
from app.core.cache import delete_cache_pattern
from scraper.admission_gate import (
    pre_check,
    final_check,
    record_rejection,
    resolve_rejection,
    promote_to_published,
)
from scraper.autopilot_vision_gate import (
    detect_duplicate_episode_signature,
    detect_filename_episode_anomaly,
    detect_text_episode_anomaly,
    verify_autopilot_media_vision,
    should_trigger_vision_check,
)
from scraper.smm_worker import maybe_enqueue_smm_for_movie
from app.core.channel_announcer import maybe_enqueue_channel_announcement
from app.core.channel_digest import extract_quality_label, maybe_enqueue_channel_digest
from scraper.video_verifier import VideoVerifier
from scraper.topic_order_guard import (
    check_series_source_conflict,
    rebuild_series_topic_in_order,
    scan_topic_existing_episodes,
    would_break_topic_order,
)

logger = logging.getLogger(__name__)


async def localize_media_poster_safe(
    media_type: str,
    media_id: Optional[int],
    tmdb_id: Optional[int] = None,
    poster_url: Optional[str] = None,
) -> Optional[str]:
    """Run Uzbek poster localization after scraper DB commit without interrupting ingest on failure."""
    try:
        from scraper.catalog_worker import is_catalog_turbo_active, is_heavy_ai_paused

        if await is_catalog_turbo_active() or await is_heavy_ai_paused():
            logger.info("⚡ Turbo/Focus mode: poster AI keyinga qoldirildi (%s #%s)", media_type, media_id)
            return None

        from app.api.v1.posters import run_poster_localization_task, should_localize_poster

        if not media_id or not should_localize_poster(tmdb_id=tmdb_id, poster_url=poster_url):
            return None
        return await run_poster_localization_task(media_type, int(media_id))
    except Exception as exc:
        logger.warning("Scraper poster localization skipped (%s #%s): %s", media_type, media_id, exc)
        return None


async def delete_storage_message_safe(
    client: Any,
    chat_id: Any,
    message_id: Optional[int],
) -> None:
    """Best-effort cleanup for orphaned Storage Channel messages when final_check rejects media."""
    if not client or not chat_id or not message_id:
        return
    try:
        await client.delete_messages(chat_id, [int(message_id)])
    except Exception as exc:
        logger.warning("Failed to delete rejected storage message (%s/%s): %s", chat_id, message_id, exc)

def create_telethon_client(session_path: str = None) -> TelegramClient:
    """
    Telethon mijozini yaratadi (faqat env yoki .session fayldan; maxfiy fallback yo'q).
    """
    raw_api_id = os.environ.get("TELEGRAM_API_ID") or TELEGRAM_API_ID
    raw_api_hash = (os.environ.get("TELEGRAM_API_HASH") or TELEGRAM_API_HASH or "").strip()
    if not raw_api_id or not int(raw_api_id) or not raw_api_hash:
        raise ValueError("TELEGRAM_API_ID va TELEGRAM_API_HASH environment variable'lari sozlanmagan!")
    api_id = int(raw_api_id)
    api_hash = str(raw_api_hash)

    raw_str_session = (
        os.environ.get("TELEGRAM_STRING_SESSION")
        or TELEGRAM_STRING_SESSION
        or os.environ.get("USERBOT_SESSION_STRING")
        or os.environ.get("TELETHON_SESSION")
    )
    if raw_str_session and str(raw_str_session).strip():
        logger.info("Telethon mijozini TELEGRAM_STRING_SESSION orqali yuklash...")
        return TelegramClient(StringSession(str(raw_str_session).strip()), api_id, api_hash)

    session_file = session_path or os.path.join(BASE_DIR, "scraper", "kinochi_userbot.session")
    if not session_file.endswith(".session"):
        session_file += ".session"

    if os.path.exists(session_file) and os.path.getsize(session_file) > 100:
        try:
            conn = sqlite3.connect(session_file)
            c = conn.cursor()
            c.execute("SELECT dc_id, auth_key FROM sessions")
            row = c.fetchone()
            conn.close()

            if row:
                dc_id, auth_key_bytes = row
                dc_ips = {
                    1: "149.154.175.53",
                    2: "149.154.167.51",
                    4: "149.154.167.91",
                }
                session = MemorySession()
                session.set_dc(dc_id, dc_ips.get(dc_id, "149.154.167.51"), 443)
                session.auth_key = AuthKey(data=auth_key_bytes)
                return TelegramClient(session, api_id, api_hash)
        except Exception as e:
            logger.warning(f"Session faylidan o'qishda xatolik: {e}")

    raise RuntimeError("TELEGRAM_STRING_SESSION yoki yaroqli .session fayli topilmadi!")


def _parse_target_episodes(payload: Any) -> set[int]:
    """Extract positive integer episode targets from an ingest item payload."""
    if not isinstance(payload, dict):
        return set()
    raw = payload.get("target_episodes")
    if not isinstance(raw, (list, tuple, set)):
        return set()
    out: set[int] = set()
    for val in raw:
        try:
            n = int(val)
            if n > 0:
                out.add(n)
        except (TypeError, ValueError):
            continue
    return out


def _missing_episodes_in_range(
    existing_ep_nums: set[int],
    ep_count: int,
    target_episodes: Optional[set[int]] = None,
) -> set[int]:
    """Return missing episode numbers needed for explicit targets or full 1..ep_count range."""
    if target_episodes:
        return set(target_episodes) - set(existing_ep_nums)
    if ep_count and ep_count > 0:
        return set(range(1, ep_count + 1)) - set(existing_ep_nums)
    return set()


def _infer_anime_is_single_movie(meta: Dict[str, Any], ep_count: int, title: str) -> bool:
    """Determine whether an anime entry is a single film using TMDb metadata before episode-count heuristics."""
    mtype = str(meta.get("tmdb_content_type") or meta.get("type") or "").strip().lower()
    if mtype == "tv":
        return False
    if mtype == "movie":
        return True
    return (ep_count == 1) or (
        "film" in (title or "").lower()
        and ep_count <= 1
        and not re.search(r"\b(s\d+|fasl|mavsum)\b", title or "", re.IGNORECASE)
    )


def _is_forwardable_video_msg(msg: Any) -> bool:
    """Return True only when a Telegram message carries video media rather than a photo or text card."""
    if not msg:
        return False
    if getattr(msg, "video", None):
        return True
    if getattr(msg, "photo", None) and not getattr(msg, "document", None):
        return False
    f_obj = getattr(msg, "file", None)
    if not f_obj:
        return False
    mime = str(getattr(f_obj, "mime_type", "") or "").lower()
    if mime and not (mime.startswith("video/") or mime == "application/octet-stream"):
        return False
    return True


_UZ_APOS_RE = re.compile(r"['’ʻ‘`]+")
_UZ_MD_RE = re.compile(r"[*_`~]+")


def _uzmovie_word_tokens(text: Optional[str]) -> set[str]:
    """Tokenize Uzbek titles while keeping apostrophe words (e.g. O’g’rining) intact."""
    cleaned = _UZ_APOS_RE.sub("", (text or "").lower())
    return {w for w in re.findall(r"[a-z0-9]+", cleaned) if len(w) >= 2}


def _has_uzmovie_episode_buttons(msg: Any) -> bool:
    """Return True when message carries real inline episode/season buttons."""
    btns = getattr(msg, "buttons", None)
    if not isinstance(btns, (list, tuple)):
        return False
    for row in btns:
        if not isinstance(row, (list, tuple)):
            continue
        for b in row:
            t = (getattr(b, "text", "") or "").strip().lower()
            if t.isdigit() or any(tok in t for tok in ("qism", "fasl", "mavsum")):
                return True
    return False


def _extract_uzmovie_bot_code(msgs: List[Any], res: Any = None) -> str:
    """Extract numeric UzmovieTV_Bot code from Markdown/raw captions, inline descriptions, or ?start= URLs."""
    chunks: List[str] = []
    if res is not None:
        chunks.extend([
            str(getattr(res, "title", "") or ""),
            str(getattr(res, "description", "") or ""),
            str(getattr(res, "url", "") or ""),
        ])
    for m in msgs or []:
        if m is None:
            continue
        raw_t = getattr(m, "raw_text", None)
        txt = raw_t if isinstance(raw_t, str) and raw_t else str(getattr(m, "text", "") or "")
        chunks.append(_UZ_MD_RE.sub("", txt))
        btns = getattr(m, "buttons", None)
        if isinstance(btns, (list, tuple)):
            for row in btns:
                if not isinstance(row, (list, tuple)):
                    continue
                for b in row:
                    b_url = str(getattr(b, "url", "") or "")
                    if "start=" in b_url:
                        chunks.append(b_url)
    joined = " ".join(chunks)
    m_code = re.search(r"(?:film\s+)?kodi?\s*[:\-]\s*(\d+)", joined, re.IGNORECASE)
    if m_code:
        return m_code.group(1)
    m_start = re.search(r"[?&]start=(\d+)\b", joined)
    return m_start.group(1) if m_start else ""


def _is_uzmovie_action_button(btn: Any) -> bool:
    b_txt = (getattr(btn, "text", "") or "").lower()
    b_data = (getattr(btn, "data", b"") or b"").lower()
    return (
        any(k in b_txt for k in ("ko'rish", "korish", "tomosha", "yuklab", "1080", "720", "480", "360"))
        or (isinstance(b_data, (bytes, bytearray)) and any(k in b_data for k in (b"episodes", b"watch", b"quality")))
    )


def is_bot_flood_text(text: Optional[str]) -> bool:
    if not text:
        return False
    t = text.lower()
    return any(p in t for p in [
        "biroz sekinroq",
        "bir daqiqadan so'ng",
        "daqiqadan so'ng urinib",
        "sekinroq",
        "juda ko'p so'rov",
        "flood",
        "kutib turing",
        "biroz kuting",
        "kunlik chegaraga yetdingiz",
        "chegaraga yetdingiz",
        "kuniga shuncha beriladi",
        "fayl oldingiz",
        "soat kutilishi",
    ])


def get_flood_wait_seconds(msg_or_msgs: Any) -> int:
    if not msg_or_msgs:
        return 0
    msgs = msg_or_msgs if isinstance(msg_or_msgs, list) else [msg_or_msgs]
    for m in msgs:
        text = getattr(m, "text", None) or getattr(m, "message", None) or (m if isinstance(m, str) else "")
        if not text:
            continue
        t = str(text).lower()
        if is_bot_flood_text(t):
            m_hour = re.search(r'(\d+)\s*(?:soat|hour)', t)
            if m_hour:
                return int(m_hour.group(1)) * 3600 + 60
            m_sec = re.search(r'(\d+)\s*(?:soniya|sekund)', t)
            if m_sec:
                return int(m_sec.group(1)) + 5
            m_min = re.search(r'(\d+)\s*(?:daqiqa|minut)', t)
            if m_min:
                return int(m_min.group(1)) * 60 + 5
            return 65  # Default "Bir daqiqadan so'ng urinib ko'ring" -> 60s + 5s zaxira
    return 0


MAX_BOT_FLOOD_WAIT = 120  # Soniyalarda: 2 daqiqadan ortiq flood kutish taqiqlanadi


class BotFloodWaitError(Exception):
    """Donor bot (masalan @asilmediabot) tomonidan uzoq muddatli flood wait berilganda chaqiriladi."""
    def __init__(self, bot: str, seconds: int, message: str = ""):
        self.bot = bot
        self.seconds = seconds
        self.message = message or f"[@{bot}] flood wait {seconds}s"
        super().__init__(self.message)


async def handle_bot_flood_wait(bot: str, seconds: int, context: str = "") -> bool:
    """
    Agar bot flood kutish vaqti MAX_BOT_FLOOD_WAIT (120s) dan kichik yoki teng bo'lsa,
    qisqa muddat kutiladi va True qaytariladi.
    Agar 120 soniyadan oshsa (masalan 41 daqiqa, 59 daqiqa):
    Kutish taqiqlanadi! BotFloodWaitError chaqiriladi va StateManager da holat yangilanadi.
    """
    if seconds <= 0:
        return True
    if seconds > MAX_BOT_FLOOD_WAIT:
        msg = f"🚫 [@{bot}] Uzoq muddatli flood limiti ({seconds}s = {seconds // 60} daqiqa > {MAX_BOT_FLOOD_WAIT}s). {context}".strip()
        logger.warning(msg)
        print(f"  {msg}", flush=True)
        try:
            StateManager().set_bot_status("flood_wait")
            StateManager().update(bot_flood_until=time.time() + seconds, bot_flood_bot=bot)
        except Exception:
            pass
        raise BotFloodWaitError(bot=bot, seconds=seconds, message=msg)

    logger.warning(f"⏳ [@{bot}] Qisqa flood-wait ({seconds}s). {context} Kutilmoqda...".strip())
    print(f"  ⏳ [@{bot}] Qisqa flood-wait ({seconds}s). Kutilmoqda...", flush=True)
    try:
        StateManager().set_bot_status("flood_wait")
    except Exception:
        pass
    await asyncio.sleep(seconds)
    try:
        StateManager().set_bot_status("online")
    except Exception:
        pass
    return True


def is_video_message(m: Any) -> bool:
    """
    Xabar video yoki video-fayl ekanligini ishonchli aniqlash.
    Telethon video xabarlari, .m4v, .mp4, .mkv, .avi, .webm, .flv, .ts formatlarini qamrab oladi.
    """
    if not m:
        return False
    if getattr(m, "video", None):
        return True
    if getattr(m, "document", None):
        doc = m.document
        if getattr(doc, "mime_type", "").startswith("video/"):
            return True
        for attr in getattr(doc, "attributes", []):
            if type(attr).__name__ == "DocumentAttributeVideo":
                return True
            if type(attr).__name__ == "DocumentAttributeFilename":
                fn = getattr(attr, "file_name", "").lower()
                if any(fn.endswith(ext) for ext in (".mp4", ".mkv", ".avi", ".mov", ".m4v", ".webm", ".flv", ".ts")):
                    return True
    if getattr(m, "file", None) and getattr(m.file, "name", None):
        fn = m.file.name.lower()
        if any(fn.endswith(ext) for ext in (".mp4", ".mkv", ".avi", ".mov", ".m4v", ".webm", ".flv", ".ts")):
            return True
    return False


def is_split_part_video_message(m: Any) -> bool:
    """
    Donor bot (masalan @kinochilar_fast_bot) katta hajmli (4K/1080p) kinoni
    bir nechta faylga bo'lib (_part000.mp4, _part001.mp4) yuborganini aniqlaydi.
    """
    if not m:
        return False
    fn = ""
    if getattr(m, "file", None) and getattr(m.file, "name", None):
        fn = str(m.file.name).lower()
    elif getattr(m, "document", None):
        for attr in getattr(m.document, "attributes", []) or []:
            if type(attr).__name__ == "DocumentAttributeFilename":
                fn = str(getattr(attr, "file_name", "")).lower()
                break
    if fn and re.search(r"(?:_|-|\b)part\d+\.(?:mp4|mkv|avi|mov|m4v)$", fn):
        return True
    return False



def _has_episode_token(fn: str, tx: str, n: int) -> bool:
    ep_patterns = [
        rf"\b{n}\s*[-_]?\s*qism\b",
        rf"\b{n}\s*[-_]?\s*seriya\b",
        rf"\b{n}\s*[-_]?\s*(?:ep|episode)\b",
        rf"\b(?:q|ep)0*{n}\b",
        rf"\bf\d+q0*{n}\b",
        rf"\bs\d+\s*[-_.]?\s*e0*{n}\b",
        rf"(?<![a-z0-9])e0*{n}(?![a-z0-9])",
        rf"(?:^|[._\-\s\[(])0*{n}(?:\.\w{{2,4}}$|[._\-\s\])])",
    ]
    return any(re.search(pat, fn) or re.search(pat, tx) for pat in ep_patterns)


def _extract_anitoob_cap_ep(cap: str, target_season: int = 1) -> Optional[int]:
    if not cap:
        return None
    low = cap.lower()
    m_se = re.search(r'\bs0*(\d+)\s*[-_.]?\s*e0*(\d+)\b', low)
    if m_se:
        return int(m_se.group(2)) if int(m_se.group(1)) == target_season else None
    m_sea = re.search(r'(\d+)\s*[-_]?\s*(?:fasl|mavsum)\b', low)
    if m_sea and int(m_sea.group(1)) != target_season:
        return None
    m_q = re.search(r'(\d+)\s*[-_]?\s*qism\b', low) or re.search(r'qismi?\s*:\s*(\d+)', low)
    return int(m_q.group(1)) if m_q else None


def matches_episode(m: Any, ep_num: int, total_eps: int = 12) -> bool:
    """
    Video xabar berilgan qism raqamiga (ep_num) mos kelishini aniqlash.
    """
    if total_eps == 1:
        return True
    fn = (getattr(getattr(m, "file", None), "name", "") or "").lower()
    tx = (getattr(m, "text", "") or getattr(m, "caption", "") or "").lower()
    if _has_episode_token(fn, tx, ep_num):
        return True
    for other in range(1, min(total_eps + 5, 1900)):
        if other != ep_num and _has_episode_token(fn, tx, other):
            return False
    return True


def extract_message_duration(m: Any) -> Optional[int]:
    """Video xabardan haqiqiy davomiylikni (sekundlarda) ajratib oladi. Fake 1 YO'Q."""
    if not m:
        return None
    if getattr(m, "file", None) is not None:
        dur = getattr(m.file, "duration", None)
        if dur is not None and int(dur) > 0:
            return int(dur)
    if getattr(m, "video", None) is not None:
        dur = getattr(m.video, "duration", None)
        if dur is not None and int(dur) > 0:
            return int(dur)
    doc = getattr(m, "document", None) or getattr(getattr(m, "media", None), "document", None)
    if doc and getattr(doc, "attributes", None):
        for attr in doc.attributes:
            dur = getattr(attr, "duration", None)
            if dur is not None and int(dur) > 0:
                return int(dur)
    dur = getattr(m, "duration", None)
    if dur is not None and int(dur) > 0:
        return int(dur)
    return None


def extract_episode_number_from_text(text: Optional[str]) -> Optional[int]:
    if not text:
        return None
    t = str(text).lower()
    for pat in (
        r"\b(\d+)\s*[-_]?\s*qism\b",
        r"\b(\d+)\s*[-_]?\s*seriya\b",
        r"\bs\d+\s*e0*(\d+)\b",
        r"\bf\d+\s*q0*(\d+)\b",
        r"\bep0*(\d+)\b",
        r"\bq0*(\d+)\b",
    ):
        m = re.search(pat, t)
        if m:
            return int(m.group(1))
    return None


def extract_season_number_from_text(text: Optional[str]) -> Optional[int]:
    if not text:
        return None
    t = str(text).lower()
    for pat in (
        r"\b(\d+)\s*[-_]?\s*(?:fasl|mavsum|sezon|season)\b",
        r"\b(?:fasl|mavsum|sezon|season)\s*(\d+)\b",
        r"\bs0*(\d+)\s*e\d+\b",
        r"\bf0*(\d+)\s*q\d+\b",
    ):
        m = re.search(pat, t)
        if m:
            return int(m.group(1))
    return None


def verify_season_episode_consistency(
    btn_season: int,
    btn_ep: Optional[int] = None,
    filename: Optional[str] = None,
    caption: Optional[str] = None,
    *,
    btn_episode: Optional[int] = None,
) -> Tuple[bool, Optional[str]]:
    """
    4d: Fasl/qism raqami donor tugma matni + fayl nomi + caption'dan tekshiriladi,
    ziddiyat bo'lsa (False, reason) qaytaradi (-> needs_review).
    """
    actual_ep = btn_episode if btn_episode is not None else btn_ep
    fn_ep = extract_episode_number_from_text(filename)
    cap_ep = extract_episode_number_from_text(caption)
    fn_season = extract_season_number_from_text(filename)
    cap_season = extract_season_number_from_text(caption)

    if fn_ep is not None and actual_ep is not None and fn_ep != actual_ep:
        return False, f"episode_number_conflict:btn={actual_ep},file={fn_ep}"
    if cap_ep is not None and actual_ep is not None and cap_ep != actual_ep:
        return False, f"episode_number_conflict:btn={actual_ep},caption={cap_ep}"
    if fn_ep is not None and cap_ep is not None and fn_ep != cap_ep:
        return False, f"episode_number_conflict:file={fn_ep},caption={cap_ep}"

    if fn_season is not None and fn_season != btn_season:
        return False, f"season_number_conflict:btn={btn_season},file={fn_season}"
    if cap_season is not None and cap_season != btn_season:
        return False, f"season_number_conflict:btn={btn_season},caption={cap_season}"
    return True, None


def matches_series_video(
    m: Any,
    series_title: str,
    ep_num: int,
    total_eps: int = 12,
    item: Optional[Any] = None,
) -> bool:
    """
    Video xabar haqiqatan ham ushbu serial va berilgan qism raqamiga tegishli ekanligini
    qattiq (strict) tekshirish:
    1. Video yoki hujjat-video bo'lishi shart.
    2. Qism raqami (ep_num) mos kelishi shart.
    3. Serial nomi (yoki asosiy kalit so'zlari) fayl nomi yoki xabar matnida mavjud bo'lishi shart.
       Agar nom mos kelmasa (4f), rad emas -> needs_review (reason bilan).
    """
    if not is_video_message(m):
        return False

    if not matches_episode(m, ep_num, total_eps):
        return False

    # Sarlavhadan asosiy kalit so'zlarni ajratib olish (ham boyitilgan nom, ham donor item.title va source_id)
    title_sources = [series_title or ""]
    if item is not None:
        if getattr(item, "title", None):
            title_sources.append(str(item.title))
        if getattr(item, "original_title", None):
            title_sources.append(str(item.original_title))
        if getattr(item, "source_id", None):
            title_sources.append(str(item.source_id))
    clean_t = re.sub(r'[^\w\s]', ' ', " ".join(title_sources).lower())
    words = [w for w in clean_t.split() if len(w) >= 3]
    stop_words = {"serial", "seriali", "fasl", "mavsum", "qism", "uzbek", "tarjima", "premyera", "barcha", "kino", "film", "tilida", "qismlar"}
    keywords = list(dict.fromkeys(w for w in words if w not in stop_words))

    if not keywords:
        return True

    fn = (getattr(getattr(m, "file", None), "name", "") or "").lower()
    tx = (getattr(m, "text", "") or getattr(m, "caption", "") or "").lower()
    combined = f"{fn} {tx}"

    for kw in keywords:
        if kw in combined:
            return True
        # Kirill/lotin va o'/g'/x/h variantlari
        kw_norm = kw.replace('x', 'h').replace("o'", "o").replace("g'", "g").replace("‘", "'").replace("’", "'")
        combined_norm = combined.replace('x', 'h').replace("o'", "o").replace("g'", "g").replace("‘", "'").replace("’", "'")
        if kw_norm in combined_norm:
            return True

    reason_msg = f"series_video_title_mismatch: expected='{series_title}' file='{fn}'"
    logger.warning(
        f"⚠️ Xabar (ID: {getattr(m, 'id', None)}) serial sarlavhasiga mos kelmadi -> needs_review! "
        f"Kutilgan sarlavha: '{series_title}' (kalitlar: {keywords}), Fayl nomi: '{fn}'"
    )
    try:
        setattr(m, "_title_mismatch_reason", reason_msg)
    except Exception:
        pass
    if item is not None and getattr(item, "id", None):
        item.status = "needs_review"
        item.reason = reason_msg
        item.error_message = reason_msg
        try:
            QueueManager().update_status(item.id, "needs_review", error_message=reason_msg)
        except Exception:
            pass
    return False


def pick_best_series_search_button(
    buttons: List[List[Any]],
    query: str,
    target_year: Optional[int] = None,
    media_type: str = "series"
) -> Optional[tuple[int, int, str]]:
    """
    Qidiruv natijalari ro'yxatidan eng mos keladigan tugmani aniqlash:
    - Seriallar uchun fasl/yil oralig'i (masalan '2008-2012') bor tugmalarga ustunlik beradi.
    - Yagona yilli (masalan '2025' - film) tugmalarni serial so'rovida pasaytiradi.
    - Kalit so'zlarga to'liq mos kelishni yuqori baholaydi.
    """
    if not buttons:
        return None

    clean_q = re.sub(r'[^\w\s]', ' ', query.lower())
    q_words = [w for w in clean_q.split() if len(w) >= 2]
    stop_words = {"seriali", "serial", "barcha", "qismlar", "premyera", "kino", "film"}
    q_tokens = [w for w in q_words if w not in stop_words] or q_words

    best_candidate = None
    best_score = -9999

    for r_idx, row in enumerate(buttons):
        for c_idx, btn in enumerate(row):
            b_text = getattr(btn, "text", "") or str(btn)
            b_lower = b_text.strip().lower()
            score = 0

            is_year_range = bool(re.search(r'\(\s*\d{4}\s*-\s*(?:\d{4}|\.\.\.)\s*\)', b_lower))
            is_single_year = bool(re.search(r'\(\s*\d{4}\s*\)', b_lower))

            if media_type == "series":
                if is_year_range:
                    score += 50
                elif is_single_year:
                    score -= 15

            if target_year:
                t_yr = str(target_year)
                if t_yr in b_lower:
                    score += 40

            if query.lower() in b_lower:
                score += 40

            b_clean = re.sub(r'[^\w\s]', ' ', b_lower)
            b_words = set(b_clean.split())

            matches = 0
            for t in q_tokens:
                if t in b_words:
                    score += 25
                    matches += 1
                elif any(t in bw or bw in t for bw in b_words):
                    score += 10
                    matches += 0.5

            non_year_b_words = [w for w in b_clean.split() if not w.isdigit() and len(w) >= 3]
            for bw in non_year_b_words:
                if bw not in q_tokens and not any(t in bw or bw in t for t in q_tokens):
                    score -= 8

            if matches > 0 and score > best_score:
                best_score = score
                best_candidate = (r_idx, c_idx, b_text)

    if best_candidate and best_score > 0:
        return best_candidate

    if buttons and buttons[0]:
        first_btn = buttons[0][0]
        return (0, 0, getattr(first_btn, "text", "") or str(first_btn))
    return None



def _parse_button_size_mb(text: str) -> Optional[float]:
    """Parse explicit file size (e.g. '977 MB', '2.4 GB') from quality button label."""
    if not text:
        return None
    m_gb = re.search(r"(\d+(?:[.,]\d+)?)\s*gb\b", text, re.IGNORECASE)
    if m_gb:
        return float(m_gb.group(1).replace(",", ".")) * 1024.0
    m_mb = re.search(r"(\d+(?:[.,]\d+)?)\s*mb\b", text, re.IGNORECASE)
    if m_mb:
        return float(m_mb.group(1).replace(",", "."))
    return None


def extract_quality_ladder(buttons: Any, prefer_max_rank: Optional[int] = None) -> List[Dict[str, Any]]:
    """
    Tugmalardan barcha sifatlarni ajratib oladi va tartiblaydi.
    prefer_max_rank=720 bo'lsa: avval <=720p (720 -> 480 -> 360) olinadi;
    faqat <=720p tugma umuman bo'lmagandagina >720p (1080 -> 2K -> 4K) qoladi.
    """
    ladder = []
    if not buttons:
        return ladder

    for r_idx, row in enumerate(buttons):
        for c_idx, btn in enumerate(row):
            txt = (getattr(btn, "text", "") or "").strip().lower()
            rank = 0
            label = ""
            if "4k" in txt or "2160" in txt or "uhd" in txt:
                rank = 2160
                label = "4K"
            elif "2k" in txt or "1440" in txt:
                rank = 1440
                label = "2K"
            elif "1080" in txt or "fhd" in txt:
                rank = 1080
                label = "1080p"
            elif "720" in txt or "hd" in txt:
                rank = 720
                label = "720p"
            elif "480" in txt or "sd" in txt:
                rank = 480
                label = "480p"
            elif "360" in txt:
                rank = 360
                label = "360p"

            if rank > 0:
                ladder.append({
                    "row": r_idx,
                    "col": c_idx,
                    "text": getattr(btn, "text", ""),
                    "rank": rank,
                    "label": label,
                    "btn": btn
                })

    if prefer_max_rank is not None and ladder:
        under_cap = [x for x in ladder if x["rank"] <= prefer_max_rank]
        if under_cap:
            under_cap.sort(key=lambda x: x["rank"], reverse=True)
            return under_cap
        ladder.sort(key=lambda x: x["rank"])
        return ladder

    ladder.sort(key=lambda x: x["rank"], reverse=True)
    return ladder

async def poll_new_messages(
    client: TelegramClient,
    chat: str,
    after_id: int,
    timeout: float = 10.0,
    interval: float = 0.8,
    condition = None
) -> List[Message]:
    """
    Bot xabarlarini 0.35 soniyalik interval bilan tezkor kuzatadi.
    Bot javob bergan millisekundda darhol natijani qaytaradi (blind sleep yo'q).
    Agar botdan flood xabari kelsa, timeoutni kutmasdan darhol qaytaradi.
    """
    start_time = time.time()
    while time.time() - start_time < timeout:
        await asyncio.sleep(interval)
        msgs = []
        try:
            async for m in client.iter_messages(chat, limit=8):
                if m.id > after_id:
                    msgs.append(m)
        except FloodWaitError as e:
            logger.warning(f"Telegram FloodWaitError: {e.seconds} soniya kutilmoqda...")
            try:
                StateManager().set_bot_status("flood_wait")
            except Exception:
                pass
            await asyncio.sleep(e.seconds + 2)
            try:
                StateManager().set_bot_status("online")
            except Exception:
                pass
            continue
        except Exception:
            pass

        if msgs:
            # Agar bot flood / sekinroq xabari yuborgan bo'lsa, timeout tugashini kutmasdan darhol qaytarish
            for m in msgs:
                if is_bot_flood_text(m.text):
                    return msgs
            if condition is None or condition(msgs):
                return msgs
    return []


def resolve_page_ids(item: Any, meta: Dict[str, Any]) -> List[int]:
    page_ids = list(meta.get("page_ids") or [])
    m_type = str(getattr(item, "media_type", "") or "").lower()
    cat_ids = meta.get("category_ids") or []
    genres_val = meta.get("genres") or ""
    if isinstance(genres_val, list):
        genres = " ".join(str(g) for g in genres_val).lower()
    else:
        genres = str(genres_val).lower()
    t_low = str(getattr(item, "title", "") or "").lower()

    # Page 1: Anime
    tmdb_gids = meta.get("tmdb_genre_ids") or []
    tmdb_lang = str(meta.get("original_language") or "").strip().lower()
    is_live_action_override = (meta.get("is_animation") is False) or (bool(tmdb_gids) and 16 not in tmdb_gids and "anime" not in t_low)
    is_western_anim = (16 in tmdb_gids) and bool(tmdb_lang) and tmdb_lang not in ("ja", "zh", "ko") and (2 not in cat_ids) and ("anime" not in t_low)
    if (
        not is_live_action_override
        and not is_western_anim
        and m_type != "dorama"
        and 40 not in cat_ids
        and (m_type == "anime" or 2 in cat_ids or "anime" in genres or "anime" in t_low)
        and 1 not in page_ids
    ):
        page_ids.append(1)
    # Page 5: Doramalar
    if (m_type == "dorama" or "dorama" in genres or "dorama" in t_low or 40 in cat_ids or any(k in t_low for k in ["korey", "xitoy", "dorama"])) and 5 not in page_ids:
        page_ids.append(5)
    # Page 8: Multfilm (Faqat multfilm bo'lsa va Anime bo'lmasa!)
    is_anime = 1 in page_ids or m_type == "anime" or "anime" in genres or "anime" in t_low
    if not is_anime and (22 in cat_ids or m_type == "multfilm" or any(w in genres for w in ["animatsiya", "multfilm", "animation"]) or any(w in t_low for w in ["multfilm", "multik"])) and 8 not in page_ids:
        page_ids.append(8)

    return page_ids


def resolve_series_status_from_meta(meta: Dict[str, Any] | None) -> str:
    """Resolve SeriesModel.status ('ongoing' | 'completed') from TMDb metadata."""
    m = meta or {}
    explicit = str(m.get("series_status") or "").strip().lower()
    if explicit in {"ongoing", "completed"}:
        return explicit
    tmdb_status = str(m.get("tmdb_status") or "").strip().lower()
    in_prod = bool(m.get("in_production", False))
    if tmdb_status in {"ended", "canceled"} and not in_prod:
        return "completed"
    return "ongoing"


class TelethonModeratorPipeline:
    def __init__(
        self,
        client: TelegramClient,
        duplicate_checker: DuplicateChecker,
        notify_user: Optional[int] = None,
        copy_only: bool = False,
        allow_local_download_max_mb: Optional[float] = None,
        mtproto_connection_count: int = 6,
    ):
        self.client = client
        self.dup_checker = duplicate_checker
        self.notify_user = notify_user
        self.copy_only = copy_only
        self.allow_local_download_max_mb = allow_local_download_max_mb
        self.mtproto_connection_count = max(1, int(mtproto_connection_count or 6))
        self.qm = QueueManager()
        self._last_card_msg: Optional[Message] = None
        self._last_chosen_quality: Optional[str] = None
        self._is_premium: Optional[bool] = None
        self.verifier = VideoVerifier()

    async def _notify(self, message: str):
        """Telegram orqali admin foydalanuvchiga progress va holat bildirishnomasi yuborish."""
        if not self.notify_user:
            return
        try:
            from scraper.telegram_notifier import notify_admin_user
            await notify_admin_user(self.notify_user, message)
        except Exception as e:
            logger.warning(f"Telegram bildirishnomasi yuborishda xatolik ({self.notify_user}): {e}")

    async def set_queue_status_async(self, item_id: str, status: str, error_message: Optional[str] = None, **kwargs):
        if not item_id:
            return None
        try:
            return await self.qm.update_status_async(item_id, status, error_message=error_message, **kwargs)
        except Exception as e:
            logger.warning(f"Error updating queue status for {item_id}: {e}")
            return None

    async def get_max_file_size_mb(self) -> float:
        if self._is_premium is None:
            try:
                me = await self.client.get_me()
                self._is_premium = bool(getattr(me, "premium", False))
                logger.info(f"Userbot Telegram Premium holati: {self._is_premium}")
            except Exception:
                self._is_premium = False
        return 3980.0 if self._is_premium else 1980.0

    async def _validate_and_pre_check(
        self,
        session: Any,
        kind: str,
        title: str,
        meta: Dict[str, Any],
        item: Any
    ) -> bool:
        """
        Bazada media yaratishdan oldin majburiy maydonlar va admission gate pre_check tekshiruvi.
        """
        source_name = str(getattr(item, "source", None) or "telethon").lower()
        raw_sid = getattr(item, "source_id", None) or getattr(item, "code", None) or str(getattr(item, "id", "")).replace(f"{source_name}_", "") or getattr(item, "url", None) or title
        source_key = f"{source_name}:{raw_sid}" if raw_sid and not str(raw_sid).startswith(f"{source_name}:") else str(raw_sid)
        genres = meta.get("genres")
        if isinstance(genres, str):
            genres_list = [g.strip() for g in genres.split(",") if g.strip()]
        elif isinstance(genres, list):
            genres_list = genres
        else:
            genres_list = ["Kino"] if kind == "movie" else ["Serial"]

        pre_payload = {
            "title": title,
            "year": meta.get("release_year") or meta.get("year") or getattr(item, "year", None),
            "description": meta.get("description"),
            "poster_url": meta.get("poster_url") or getattr(item, "poster_url", None),
            "trailer_url": meta.get("trailer_url"),
            "genres": genres_list,
            "tmdb_id": meta.get("tmdb_id"),
            "shikimori_id": meta.get("shikimori_id"),
            "is_anime": "anime" in str(genres).lower() or source_name in ("anitoob", "animeelar"),
            "source": source_name,
            "source_key": str(source_key),
        }
        is_ok, defects = await pre_check(kind=kind, payload=pre_payload, session=session)
        if not is_ok:
            logger.warning(f"Admission Gate pre_check rad etildi ({kind}: '{title}'): {defects}")
            await record_rejection(
                session=session,
                media_type=kind,
                source=str(source_name),
                source_key=str(source_key),
                title=title,
                payload=pre_payload,
                defects=defects
            )
            await session.commit()
            if hasattr(item, "id"):
                QueueManager().update_status(item.id, "rejected", error_message=f"Pre-check rad etildi: {defects}")
            return False
        return True

    async def _validate_movie_final_check_before_create(
        self,
        *,
        session: Any,
        item: Any,
        title: str,
        bot_file_id: str | None,
        storage_msg: Any,
        current_video_msg: Any,
        storage_chat: Any,
        runtime_min: int | float | None = None,
        default_source: str = "anitoob",
    ) -> tuple[bool, dict]:
        """Run admission final_check before inserting a movie row so broken videos never leave pending DB records."""
        fin_payload = {
            "telegram_file_id": bot_file_id,
            "storage_channel_message_id": getattr(storage_msg, "id", None),
            "language": "O'zbekcha",
            "duration": extract_message_duration(storage_msg) or extract_message_duration(current_video_msg),
        }
        if runtime_min:
            fin_payload["runtime"] = runtime_min
        f_ok, f_defects = final_check("movie", fin_payload, fin_payload)
        if f_ok:
            return True, fin_payload

        src_name = str(getattr(item, "source", default_source) or default_source)
        src_key = str(getattr(item, "code", None) or getattr(item, "url", None) or title)
        await record_rejection(
            session=session,
            media_type="movie",
            source=src_name,
            source_key=src_key,
            title=title,
            payload=fin_payload,
            defects=f_defects,
        )
        await delete_storage_message_safe(self.client, storage_chat, getattr(storage_msg, "id", None))
        if hasattr(item, "id"):
            d_codes = ",".join(str(d.get("code") or d.get("defect") or "unknown") for d in f_defects)
            QueueManager().update_status(item.id, "rejected", error_message=f"final_check_failed:{d_codes}")
        return False, fin_payload

    async def safe_click(self, msg: Message, row: int, col: int) -> tuple[bool, int]:
        """
        Tugmani xavfsiz bosadi.
        Qaytaradi: (success: bool, flood_wait_seconds: int)
        flood_wait_seconds = -1 agar 'Keyingi sahifa yo'q' bo'lsa
        """
        try:
            res = await asyncio.wait_for(msg.click(row, col), timeout=20.0)
            if res and hasattr(res, 'message') and res.message:
                wait_s = get_flood_wait_seconds(res.message)
                if wait_s > 0:
                    try:
                        StateManager().set_bot_status("flood_wait")
                    except Exception:
                        pass
                    return False, wait_s
                if any(w in str(res.message).lower() for w in ["keyingi sahifa yo'q", "sahifa yo'q", "mavjud emas"]):
                    return False, -1
            return True, 0
        except asyncio.TimeoutError:
            # Bot callback'ga darhol javob qaytarmasa ham, bosish Telegramga yetkazilgan
            return True, 0
        except FloodWaitError as e:
            try:
                StateManager().set_bot_status("flood_wait")
            except Exception:
                pass
            return False, e.seconds + 5
        except Exception as e:
            logger.debug(f"Click callback xabari: {e}")
            return True, 0

    async def handle_sponsor_lock(self, bot_username: str, msg: Message) -> Optional[Message]:
        """
        Agar bot homiy kanallarga obuna bo'lish talabini qo'ysa,
        Telethon orqali havola kanallarga avtomatik a'zo bo'ladi va
        tasdiqlash/tekshirish tugmasini bosadi.
        """
        if not msg:
            return None
        text = (msg.text or "").lower()
        is_sponsor = any(w in text for w in ["obuna bo'ling", "homiy", "kanalga a'zo", "obuna bo'lmagansiz", "obuna talab"])
        has_verify_btn = False
        if msg.buttons:
            for row in msg.buttons:
                for b in row:
                    if any(w in b.text.lower() for w in ["tekshirish", "animeni ko'rish", "a'zo bo'ldim", "tasdiqlash", "davom etish"]):
                        has_verify_btn = True
                        break

        if not (is_sponsor or has_verify_btn):
            return msg

        logger.info(f"🛡️ [@{bot_username}] Homiy kanallar talabi aniqlandi. Avtomatik obuna bo'linmoqda...")
        print(f"  🛡️ [@{bot_username}] Homiy kanallarga avtomatik ulanmoqda...", flush=True)

        from telethon.tl.functions.messages import ImportChatInviteRequest
        from telethon.tl.functions.channels import JoinChannelRequest
        from telethon.errors import UserAlreadyParticipantError

        verify_coords = None

        for r_i, row in enumerate(msg.buttons or []):
            for c_i, b in enumerate(row):
                b_url = getattr(b, "url", None) or ""
                b_text = b.text.lower()
                if any(w in b_text for w in ["tekshirish", "animeni ko'rish", "a'zo bo'ldim", "tasdiqlash", "davom etish"]):
                    verify_coords = (r_i, c_i)

                if b_url and ("t.me/" in b_url or "telegram.me/" in b_url):
                    # 1. Private invite: t.me/+hash or t.me/joinchat/hash
                    m_inv = re.search(r'(?:t\.me|telegram\.me)/(?:\+|joinchat/)([A-Za-z0-9_-]+)', b_url)
                    if m_inv:
                        inv_hash = m_inv.group(1)
                        try:
                            await self.client(ImportChatInviteRequest(inv_hash))
                            logger.info(f"✅ [@{bot_username}] Homiy kanalga ulandi (+{inv_hash[:6]}...)")
                        except UserAlreadyParticipantError:
                            pass
                        except Exception as e:
                            logger.debug(f"Invite join xatolik: {e}")
                    else:
                        # 2. Public channel: t.me/channel_username
                        m_pub = re.search(r'(?:t\.me|telegram\.me)/([A-Za-z0-9_]{4,})', b_url)
                        if m_pub:
                            pub_uname = m_pub.group(1)
                            if pub_uname.lower() not in ("anitoobuz_bot", "animeelar_bot", "asilmediabot", "uzmovietv_bot", "kinochilar_fast_bot", "share"):
                                try:
                                    await self.client(JoinChannelRequest(pub_uname))
                                    logger.info(f"✅ [@{bot_username}] Homiy kanalga ulandi (@{pub_uname})")
                                except UserAlreadyParticipantError:
                                    pass
                                except Exception as e:
                                    logger.debug(f"Public channel join xatolik: {e}")

        if verify_coords:
            logger.info(f"[@{bot_username}] Tasdiqlash tugmasi bosilmoqda...")
            await asyncio.sleep(1.5)
            await self.safe_click(msg, verify_coords[0], verify_coords[1])
            await asyncio.sleep(2.5)
            updated = await self.client.get_messages(bot_username, ids=msg.id)
            if updated and updated.buttons and not any(w in (updated.text or "").lower() for w in ["obuna bo'ling", "homiy"]):
                return updated
            async for nm in self.client.iter_messages(bot_username, limit=3):
                if getattr(nm, 'file', None) or getattr(nm, 'video', None) or (nm.media and getattr(getattr(nm, 'media', None), 'document', None)):
                    return nm
                if nm.buttons and not any(w in (nm.text or "").lower() for w in ["obuna bo'ling", "homiy"]):
                    return nm

        return msg

    async def run_item(self, item: QueueItem, target_bot: str = "asilmediabot", max_episodes: Optional[int] = None) -> bool:
        """Kino yoki Serial turiga qarab mos pipeline siklini ishga tushiradi (qat'iy Timeout bilan)."""
        # Seriallar, doramalar va animelar ko'p qismli bo'lgani uchun 4 soat (14400s), bitta kinolar uchun 20 daqiqa timeout
        item_timeout = 14400 if getattr(item, "media_type", "movie") in ("series", "dorama", "anime") else 1200
        try:
            return await asyncio.wait_for(self._run_item_inner(item, target_bot, max_episodes=max_episodes), timeout=item_timeout)
        except BotFloodWaitError as bfe:
            logger.warning(f"🚫 '{item.title}': {bfe.message}. Qayta navbatga (pending) qaytarildi.")
            print(f"🚫 '{item.title}': {bfe.message}. Qayta navbatga qaytarildi.", flush=True)
            QueueManager().update_status(item.id, "pending", error_message=f"Bot flood limiti ({bfe.seconds // 60} daqiqa kutilishi talab etiladi)")
            return False
        except asyncio.TimeoutError:
            logger.error(f"⏱️ '{item.title}' jarayoni {item_timeout // 60} daqiqadan oshdi (Timeout). Keyingi kinoga o'tilmoqda...")
            print(f"⏱️ '{item.title}' jarayoni {item_timeout // 60} daqiqadan oshdi (Timeout). Keyingi kinoga o'tilmoqda...", flush=True)
            try:
                await QueueManager().update_status_async(item.id, "queued", error_message=f"Timeout ({item_timeout // 60} daq)")
            except Exception:
                pass
            return False

    async def _run_item_inner(self, item: QueueItem, target_bot: str = "asilmediabot", max_episodes: Optional[int] = None) -> bool:
        # Autopilot 2.0 Circuit Breaker Check
        cb_status = autopilot_engine.health_evaluator.check_circuit_breaker()
        if cb_status.is_paused:
            logger.warning(f"⛔ [AUTOPILOT 2.0]: Circuit Breaker faol (to'xtatilgan): {cb_status.pause_reason}")
            print(f"⛔ [AUTOPILOT 2.0]: Circuit Breaker faol: {cb_status.pause_reason}", flush=True)
            QueueManager().update_status(item.id, "needs_review", error_message=f"Circuit Breaker: {cb_status.pause_reason}")
            return False

        try:
            StateManager().set_bot_status("online")
        except Exception:
            pass

        # Item manbasiga qarab mos botni avtomatik aniqlash:
        # Asilmedia kodlari (@asilmediabot), Uzmovi kodlari (@UzmovieTV_Bot), Animeelar (@Animeelar_Bot), AniToob (@ANITOOBUZ_BOT)
        t_bot_lower = str(target_bot).lower()
        if getattr(item, "source", None) in ("anitoob", "anitoobuz_bot") or t_bot_lower in ("anitoob", "anitoobuz_bot"):
            return await self.run_anitoob_anime(item=item, max_episodes=max_episodes)

        if getattr(item, "source", None) in ("animeelar", "anime") or t_bot_lower in ("animeelar", "animeelar_bot", "anime"):
            return await self.run_animeelar_anime(item=item, max_episodes=max_episodes)

        effective_bot = target_bot
        if getattr(item, "source", None) == "asilmedia":
            effective_bot = "asilmediabot"
        elif getattr(item, "source", None) == "uzmovi":
            effective_bot = "UzmovieTV_Bot"
        elif getattr(item, "source", None) == "kinochilar":
            effective_bot = "kinochilar_fast_bot"

        is_multi_part = (
            item.media_type in ("series", "dorama")
            or (getattr(item, "episodes_count", 0) or 0) > 1
            or any(w in (item.title or "").lower() for w in ["serial", "dorama", "fasl", "mavsum", "qismlar", "multserial"])
            or any(w in (getattr(item, "url", None) or "").lower() for w in ["serial", "dorama", "fasl", "mavsum", "qismlar", "multserial", "barcha-qismlar", "barcha_qismlar"])
        )
        if is_multi_part:
            # Seriallar va ko'p qismli doramalar mos bot orqali yuklanadi
            return await self.run_single_series(item=item, target_bot=effective_bot)
        return await self.run_single_movie(item=item, target_bot=effective_bot)

    async def _reopen_series_episodes_card(
        self,
        target_bot: str,
        episodes_grid_msg_id: Optional[int],
        queries_to_try: List[str],
        s_num: int = 1,
        season_entries: Optional[List[Any]] = None,
    ) -> Tuple[Optional[Message], Optional[int]]:
        """
        Qismlar ro'yxati kartasini tiklaydi. Agar in-place karta sifat tugmalariga (480p/720p/1080p)
        aylanib qolgan bo'lsa va orqaga tugmasi bo'lmasa (masalan @kinochilar_fast_bot da),
        queries_to_try[0] (/start <hash>) ni qayta yuborib, "Qismlar ro'yxati"ni qaytadan ochadi.
        """
        def _has_episode_buttons(msg: Optional[Message]) -> bool:
            if not msg or not getattr(msg, "buttons", None):
                return False
            for row in msg.buttons:
                for b in row:
                    t = (b.text or "").strip().lower()
                    if t.isdigit() or re.search(r'\b\d+\s*[-_]?\s*qism\b', t):
                        return True
            return False

        card_msg = None
        if episodes_grid_msg_id:
            try:
                card_msg = await self.client.get_messages(target_bot, ids=episodes_grid_msg_id)
            except Exception:
                card_msg = None

        if _has_episode_buttons(card_msg):
            return card_msg, card_msg.id

        # Agar kartada "Qismlar", "Ortga", "Orqaga" yoki "◀️" tugmasi bo'lsa, avval uni bosib ko'ramiz
        if card_msg and getattr(card_msg, "buttons", None):
            for b_r, b_row in enumerate(card_msg.buttons):
                for b_c, b_btn in enumerate(b_row):
                    if any(w in (b_btn.text or "").lower() for w in ["qismlar", "ortga", "orqaga", "back", "◀️", "⬅️"]):
                        await self.safe_click(card_msg, b_r, b_c)
                        await asyncio.sleep(2.0)
                        try:
                            refreshed = await self.client.get_messages(target_bot, ids=card_msg.id)
                            if _has_episode_buttons(refreshed):
                                return refreshed, refreshed.id
                        except Exception:
                            pass
                        break

        # Agar haliyam qism tugmalari chiqmagan bo'lsa (masalan faqat ['1080p'] qolgan bo'lsa),
        # dastlabki /start <hash> yoki kodni qayta yuborib yangi menyu ochamiz!
        if queries_to_try:
            q_str = queries_to_try[0]
            logger.info(f"🔄 [@{target_bot}] Qismlar menyusi yopilgan, qayta chaqirilmoqda: '{q_str}'...")
            sent = await self.client.send_message(target_bot, q_str)
            recent = await poll_new_messages(
                self.client,
                target_bot,
                sent.id,
                timeout=8.0,
                condition=lambda msgs: any(m.buttons for m in msgs),
            )
            for m in recent:
                if not m.buttons:
                    continue
                for r_idx, row in enumerate(m.buttons):
                    for c_idx, btn in enumerate(row):
                        b_data = getattr(btn, "data", b"") or b""
                        b_text_low = (btn.text or "").lower()
                        if (
                            (b_data and b"episodes" in b_data.lower())
                            or "ko'rish" in b_text_low
                            or "qismlar ro'yxati" in b_text_low
                            or "qismlar royxati" in b_text_low
                        ):
                            click_ep_id = m.id
                            await m.click(r_idx, c_idx)
                            await asyncio.sleep(2.0)
                            upd = await self.client.get_messages(target_bot, ids=m.id)
                            if _has_episode_buttons(upd):
                                m = upd
                            else:
                                ep_replies = await poll_new_messages(
                                    self.client,
                                    target_bot,
                                    click_ep_id,
                                    timeout=6.0,
                                    condition=lambda msgs: any(_has_episode_buttons(nm) for nm in msgs),
                                )
                                for nm in ep_replies:
                                    if _has_episode_buttons(nm):
                                        m = nm
                                        break
                            break
                if _has_episode_buttons(m):
                    return m, m.id

        return card_msg, episodes_grid_msg_id

    async def run_single_series(self, item: QueueItem, target_bot: str = "asilmediabot", max_episodes: Optional[int] = None) -> bool:
        # Manba bo'yicha mos botni aniqlash
        if item and getattr(item, "source", None) == "uzmovi" and target_bot in ("asilmediabot", None, ""):
            target_bot = "UzmovieTV_Bot"
        elif item and getattr(item, "source", None) == "asilmedia":
            target_bot = "asilmediabot"
        elif item and getattr(item, "source", None) == "kinochilar":
            target_bot = "kinochilar_fast_bot"
        elif not target_bot:
            target_bot = TARGET_BOTS.get(getattr(item, "source", None), "asilmediabot")

        logger.info("\n" + "="*55)
        logger.info(f"📺 SERIAL MODERATOR SIKLI: '{item.title}' ({item.year or 'Noma\'lum'}) | BOT: @{target_bot}")
        logger.info("="*55)

        clean_query = item.title.split('/')[0].split('|')[0].strip()
        clean_query = re.sub(r'\(.*?\)', '', clean_query).strip()
        clean_query = re.sub(r'^\d+\s+', '', clean_query).strip()
        clean_query = clean_movie_title(clean_query)

        # 1. Dublikat va Qora ro'yxat tekshiruvi (bazada bormi?)
        dup_check = await self.dup_checker.check(
            title=clean_query or item.title,
            year=item.year,
            original_title=item.original_title,
            media_type="series",
            url=getattr(item, "url", None)
        )
        if dup_check.match_type == "blacklist":
            logger.warning(
                f"🛑 [QORA RO'YXAT] '{item.title}' taqiqlangan: {dup_check.reason}. Serial sikli to'xtatildi."
            )
            QueueManager().update_status(item.id, "blacklisted", error_message=dup_check.reason)
            return False

        existing_series_id = None
        if dup_check.is_duplicate:
            logger.info(
                f"ℹ️ Serial bazada mavjud: ID={dup_check.matched_id} ('{dup_check.matched_title}'). "
                f"Yangi qismlar tekshiriladi..."
            )
            existing_series_id = dup_check.matched_id

        # 2. Botdan serial kartasi va qismlar menyusini topish (M3: cross-source fallback YO'Q, faqat aniq kod/hash)
        is_uzmovie = "uzmovie" in target_bot.lower() or getattr(item, "source", None) == "uzmovi"
        is_asilmedia = "asilmedia" in target_bot.lower() or getattr(item, "source", None) == "asilmedia"
        is_kinochilar = "kinochilar" in target_bot.lower() or getattr(item, "source", None) == "kinochilar"

        exact_code = ""
        payload_code = (getattr(item, "payload", None) or {}).get("bot_code") or (getattr(item, "payload", None) or {}).get("code")
        if payload_code and str(payload_code).strip().isdigit():
            exact_code = str(payload_code).strip()
        elif getattr(item, "source_id", None) and str(item.source_id).strip().isdigit():
            exact_code = str(item.source_id).strip()
        else:
            id_str = str(getattr(item, "id", "")).strip()
            for pref in ("uzmovi_", "uzmovietv_bot_", "asilmedia_", "asilmediabot_", "kinochilar_", "kinochilar_fast_bot_"):
                if id_str.startswith(pref):
                    rem = id_str[len(pref):].strip()
                    if rem.isdigit():
                        exact_code = rem
                    break

        queries_to_try = []
        if is_kinochilar:
            start_hash = (getattr(item, "payload", {}) or {}).get("start_hash")
            if not start_hash and getattr(item, "url", None):
                try:
                    from scraper.kinochilar_parser import fetch_kinochilar_start_hash
                    start_hash = fetch_kinochilar_start_hash(item.url)
                except Exception:
                    pass
            if not start_hash:
                logger.warning(f"[@{target_bot}] Kinochilar start_hash topilmadi ({item.id}) -> needs_review")
                item.status = "needs_review"
                item.error_message = "missing_start_hash"
                try:
                    await QueueManager().update_status_async(item.id, "needs_review", error_message="missing_start_hash")
                except Exception:
                    pass
                return False
            queries_to_try = [f"/start {start_hash}"]
        elif is_uzmovie:
            # M3: Uzmovi uchun nom bo'yicha inline qidiruv taqiqlanadi: faqat aniq kod!
            if not exact_code or not exact_code.isdigit():
                logger.warning(f"[@{target_bot}] Uzmovi serial uchun aniq kod yo'q ({item.id}) -> needs_review ('no_exact_code')")
                item.status = "needs_review"
                item.reason = "no_exact_code"
                item.error_message = "no_exact_code"
                QueueManager().update_status(item.id, "needs_review", error_message="no_exact_code")
                return False
            if not is_uzmovi_bot_code_verified():
                logger.warning(f"[@{target_bot}] UZMOVI_BOT_CODE_VERIFIED=False ({item.id}) -> needs_review ('uzmovi_code_unverified')")
                item.status = "needs_review"
                item.reason = "uzmovi_code_unverified"
                item.error_message = "uzmovi_code_unverified"
                QueueManager().update_status(item.id, "needs_review", error_message="uzmovi_code_unverified")
                return False
            queries_to_try = [exact_code]
        elif is_asilmedia:
            if not exact_code or not exact_code.isdigit():
                logger.warning(f"[@{target_bot}] Asilmedia serial uchun aniq kod yo'q ({item.id}) -> needs_review ('no_exact_code')")
                item.status = "needs_review"
                item.reason = "no_exact_code"
                item.error_message = "no_exact_code"
                QueueManager().update_status(item.id, "needs_review", error_message="no_exact_code")
                return False
            queries_to_try = [f"/start {exact_code}"]
        else:
            if not exact_code:
                QueueManager().update_status(item.id, "needs_review", error_message="no_exact_code")
                return False
            queries_to_try = [exact_code]

        card_msg = None
        season_entries = []

        for q_idx, search_query in enumerate(queries_to_try):
            logger.info(f"[@{target_bot}] botiga serial bo'yicha so'rov ({q_idx + 1}/{len(queries_to_try)}): '{search_query}'...")
            sent = await self.client.send_message(target_bot, search_query)

            # Tezkor reaktiv poller (0.35s)
            recent_msgs = await poll_new_messages(
                self.client,
                target_bot,
                sent.id,
                timeout=8.0,
                condition=lambda msgs: any(m.buttons for m in msgs)
            )

            for m in recent_msgs:
                if not m.buttons:
                    continue

                # Agar qidiruv ro'yxati chiqsa
                if "topildi" in (m.text or "").lower():
                    best_btn = pick_best_series_search_button(
                        m.buttons,
                        query=clean_query,
                        target_year=item.year,
                        media_type="series"
                    )

                    if best_btn:
                        r_idx, c_idx, b_name = best_btn
                        logger.info(f"Qidiruvdan serial tanlanmoqda: '{b_name}'...")
                        click_id = m.id
                        await m.click(r_idx, c_idx)

                        # Qismlar, fasllar yoki kino sifatlari menyusi chiqishini tezkor kutish
                        def has_card_reply(msgs):
                            return any(nm.buttons and any(any(q in b.text.lower() for q in ["qism", "fasl", "mavsum", "1080", "720", "480"]) or b.text.strip().isdigit() for row in nm.buttons for b in row) for nm in msgs)

                        nm_list = await poll_new_messages(self.client, target_bot, click_id, timeout=8.0, condition=has_card_reply)
                        for nm in nm_list:
                            if nm.buttons:
                                m = nm
                                break

                # Agar botda "Ko'rish" yoki "Qismlar ro'yxati" (episodes) tugmasi bo'lsa (masalan UzmovieTV_Bot yoki kinochilar_fast_bot), uni bosib qismlar menyusini ochamiz
                for r_idx, row in enumerate(m.buttons or []):
                    for c_idx, btn in enumerate(row):
                        b_data = getattr(btn, "data", b"") or b""
                        b_text_low = (btn.text or "").lower()
                        if (
                            (b_data and b"episodes" in b_data.lower())
                            or "ko'rish" in b_text_low
                            or "qismlar ro'yxati" in b_text_low
                            or "qismlar royxati" in b_text_low
                        ):
                            logger.info(f"[@{target_bot}] Serial '{btn.text}' (episodes) tugmasi bosilmoqda...")
                            click_ep_id = m.id
                            await m.click(r_idx, c_idx)
                            await asyncio.sleep(2.0)
                            upd = await self.client.get_messages(target_bot, ids=m.id)
                            if upd and upd.buttons and upd.buttons != m.buttons:
                                m = upd
                            else:
                                ep_replies = await poll_new_messages(
                                    self.client,
                                    target_bot,
                                    click_ep_id,
                                    timeout=6.0,
                                    condition=lambda msgs: any(nm.buttons for nm in msgs)
                                )
                                for nm in ep_replies:
                                    if nm.buttons:
                                        m = nm
                                        break
                            break

                # Agar bot serial emas, to'g'ridan-to'g'ri film kartasini qaytargan bo'lsa (1080p, 720p, 480p):
                if m.buttons and any(any(q in b.text for q in ["1080", "720", "480"]) for row in m.buttons for b in row):
                    logger.warning(f"⚠️ [M6 ZIDDIYAT]: '{item.title}' serial sifatida keldi, ammo donor bot bitta film (sifat tugmalari) qaytardi -> needs_review")
                    QueueManager().update_status(item.id, "needs_review", error_message="media_type_conflict:item=series,donor=movie")
                    return False

                # Fasllar (1-fasl, 2-fasl) yoki qismlar tugmalarini aniqlash
                for row_idx, row in enumerate(m.buttons or []):
                    for col_idx, btn in enumerate(row):
                        b_lower = btn.text.strip().lower()
                        m_s = re.search(r'(\d+)\s*[-_]?\s*(?:fasl|mavsum|sezon|season)', b_lower)
                        if m_s:
                            season_entries.append((int(m_s.group(1)), row_idx, col_idx, btn.text.strip()))
                        else:
                            m_s2 = re.search(r'(?:fasl|mavsum|sezon|season)\s*(\d+)', b_lower)
                            if m_s2:
                                season_entries.append((int(m_s2.group(1)), row_idx, col_idx, btn.text.strip()))

                if any(b for row in m.buttons for b in row if b.text.strip().isdigit() or "qism" in b.text.lower() or "fasl" in b.text.lower() or "mavsum" in b.text.lower()):
                    card_msg = m
                    break

            if card_msg and card_msg.buttons:
                break

        if not card_msg or not card_msg.buttons:
            async for nm in self.client.iter_messages(target_bot, limit=4):
                if nm.buttons and any(any(q in b.text for q in ["1080", "720", "480"]) for row in nm.buttons for b in row):
                    logger.warning(f"⚠️ [M6 ZIDDIYAT]: '{item.title}' serial sifatida keldi, ammo donor bot film qaytardi -> needs_review")
                    QueueManager().update_status(item.id, "needs_review", error_message="media_type_conflict:item=series,donor=movie")
                    return False
                if nm.buttons and any(b for row in nm.buttons for b in row if b.text.strip().isdigit() or "qism" in b.text.lower() or "fasl" in b.text.lower() or "mavsum" in b.text.lower()):
                    card_msg = nm
                    for row_idx, row in enumerate(nm.buttons):
                        for col_idx, btn in enumerate(row):
                            b_lower = btn.text.strip().lower()
                            m_s = re.search(r'(\d+)\s*[-_]?\s*(?:fasl|mavsum|sezon|season)', b_lower)
                            if m_s and not any(s[0] == int(m_s.group(1)) for s in season_entries):
                                season_entries.append((int(m_s.group(1)), row_idx, col_idx, btn.text.strip()))
                    break

        if not card_msg or not card_msg.buttons:
            # Tekshiramiz: balki botda serial emas, to'g'ridan-to'g'ri kino sifati tugmalari (1080p, 720p, 480p) chiqqandir?
            for m_chk in recent_msgs:
                if m_chk.buttons and any(any(q in b.text for q in ["1080", "720", "480"]) for row in m_chk.buttons for b in row):
                    logger.warning(f"⚠️ [M6 ZIDDIYAT]: '{item.title}' serial sifatida keldi, ammo donor bot film qaytardi -> needs_review")
                    item.status = "needs_review"
                    item.error_message = "media_type_conflict:item=series,donor=movie"
                    await QueueManager().update_status_async(item.id, "needs_review", error_message="media_type_conflict:item=series,donor=movie")
                    return False

            for m in recent_msgs:
                if m.buttons and any("tayyor bo'lganda" in b.text.lower() for row in m.buttons for b in row):
                    err_msg = "Serial hali botga yuklanmagan (Tez kunda / 'Tayyor bo'lganda yuboring')"
                    logger.warning(f"[@{target_bot}] {err_msg}")
                    item.status = "failed"
                    item.error_message = err_msg
                    await QueueManager().update_status_async(item.id, "failed", error_message=err_msg)
                    return False

            err_msg = f"[@{target_bot}] Serial tugmalari topilmadi"
            logger.warning(f"[@{target_bot}] Serial qismlari yoki fasllari tugmalari topilmadi!")
            item.status = "failed"
            item.error_message = err_msg
            await QueueManager().update_status_async(item.id, "failed", error_message=err_msg)
            return False

        if season_entries:
            season_entries.sort(key=lambda x: x[0])
            logger.info(f"🎬 Botda {len(season_entries)} ta mavsum topildi: {[s[3] for s in season_entries]}")
        else:
            season_entries = [(1, None, None, "1-Mavsum")]

        # 3. Serial ma'lumotlarini AI + TMDb orqali boyitish
        caption = card_msg.text or ""
        meta = await enrich_movie_smart(
            raw_title=clean_query or item.title,
            year=item.year,
            original_title=getattr(item, "original_title", None),
            source_poster=item.poster_url,
            caption=caption,
            media_type=getattr(item, "media_type", "series"),
            tmdb_id=getattr(item, "tmdb_id", None)
        )

        # M6: Tur ziddiyatini tekshirish (donor serial tugmalari berdi, TMDb esa movie qaytardi)
        if meta.get("tmdb_content_type") == "movie":
            logger.warning(f"⚠️ [M6 ZIDDIYAT]: Donor serial tugmalarini berdi, ammo TMDb 'movie' qaytardi ('{item.title}') -> needs_review")
            QueueManager().update_status(item.id, "needs_review", error_message="media_type_conflict:donor=series,tmdb=movie")
            return False

        title = meta["title"]
        year = meta["release_year"] or item.year
        year_str = f" ({year})" if year else ""

        # 4. Bazada mavjud serialni tekshirish va pre_check (yangi serial DB ga S1:E1 final_check dan o'tmaguncha YOZILMAYDI - M1/M2)
        series_id = existing_series_id

        # Qayta dublikat tekshiruvi (boyitilgandan so'ng aniqlangan toza nom va TMDb ID bo'yicha)
        if not series_id:
            sec_dup = await self.dup_checker.check(
                title=title,
                year=year,
                original_title=meta.get("original_title"),
                media_type="series",
                tmdb_id=meta.get("tmdb_id"),
                url=getattr(item, "url", None)
            )
            if sec_dup.match_type == "possible_duplicate":
                QueueManager().update_status(item.id, "needs_review", error_message=sec_dup.reason or "possible_duplicate")
                return False
            if (sec_dup.is_duplicate or sec_dup.is_incomplete) and sec_dup.matched_id:
                logger.info(
                    f"ℹ️ Serial (boyitilgandan so'ng) bazada topildi: ID={sec_dup.matched_id} ('{sec_dup.matched_title}'). "
                    f"Yangi serial/topic ochilmaydi, mavjudiga ulanadi."
                )
                series_id = sec_dup.matched_id

        # Autopilot 2.0 Health & Quarantine Check
        if item.status != "manually_verified":
            first_season_num = season_entries[0][0] if season_entries else None
            series_eval = {
                "id": item.id,
                "title": title,
                "original_title": meta.get("original_title") or title,
                "tmdb_id": meta.get("tmdb_id"),
                "source": getattr(item, "source", "asilmedia") or "asilmedia",
                "poster_url": meta.get("poster_url") or item.poster_url,
                "description": meta.get("description") or "Kinochi serial tavsifi",
                "genres": meta.get("genres") or "Serial",
                "voiceover": meta.get("voiceover") or "O'zbek tilida",
                "file_size": 500 * 1024 * 1024,
                "quality": "720p",
                "media_type": "series",
                "season_number": first_season_num,
                "episode_number": 1
            }
            ap_ok, ap_msg, _ = autopilot_engine.process_incoming_media(series_eval)
            if not ap_ok:
                logger.warning(f"🛡️ [AUTOPILOT 2.0]: Serial '{title}' qabul qilinmadi: {ap_msg}")
                await self.set_queue_status_async(item.id, "needs_review", error_message=f"Karantin: {ap_msg}")
                return False

        thread_id = None
        target_chat = AUTO_TOPIC_CHAT_ID
        target_chat_int = int(target_chat) if (isinstance(target_chat, int) or (isinstance(target_chat, str) and str(target_chat).lstrip('-').isdigit())) else 0
        src_name = str(getattr(item, "source", "scraper") or "scraper").lower()
        src_id = str(getattr(item, "source_id", None) or str(getattr(item, "id", "")).replace(f"{src_name}_", ""))
        unified_source_key = f"{src_name}:{src_id}"

        async with async_session_factory() as session:
            series_repo = SeriesRepository(session)
            series_service = SeriesService(repository=series_repo, telegram_api=telegram_client)

            if series_id:
                db_series = await series_service.get_series_by_id(series_id)
                if db_series and await self._guard_cross_source_or_abort(session, item, series_id, src_name, series_obj=db_series):
                    return False
                if db_series and db_series.source and db_series.source.topic_id:
                    thread_id = db_series.source.topic_id

                if not thread_id:
                    topic_name = f"🎬 {title} (Serial){year_str}"
                    logger.info(f"ℹ️ Mavjud serial uchun Forum Topic ochilmoqda: '{topic_name}'...")
                    thread_id = await self._create_topic(chat_id=target_chat, title=topic_name)
                    if thread_id and db_series:
                        if db_series.source_id:
                            src = await session.get(SourceModel, db_series.source_id)
                            if src:
                                src.topic_id = thread_id
                                await session.commit()
                        else:
                            src = SourceModel(
                                name=title,
                                type="superguruh",
                                chat_id=target_chat_int,
                                topic_id=int(thread_id)
                            )
                            session.add(src)
                            await session.flush()
                            db_series.source_id = src.id
                            await session.commit()

                if db_series and meta.get("is_18_plus") and not db_series.is_18_plus:
                    db_series.is_18_plus = True
                    await session.commit()
                    logger.info(f"🔞 Mavjud serial 18+ sifatida belgilandi: '{title}' (ID: {series_id})")
            else:
                # M1/M2: Yangi serial uchun faqat pre_check qilamiz, DB ga yozmaymiz!
                if not season_entries or season_entries[0][0] != 1:
                    logger.warning(f"🛑 [M2]: Yangi serial '{title}' da 1-mavsum topilmadi -> rejected ('missing_s1_e1')")
                    QueueManager().update_status(item.id, "rejected", error_message="missing_s1_e1")
                    return False

                pre_ok = await self._validate_and_pre_check(
                    session=session,
                    kind="series",
                    title=title,
                    meta=meta,
                    item=item
                )
                if not pre_ok:
                    return False

        # 5. Har bir mavsum va qismlarni ketma-ket yuklash (M2: S1:E1 o'tmasa serial rad etiladi)
        uploaded_count = 0
        last_ep_error: str | None = None
        storage_chat = STORAGE_CHANNEL_ID
        needs_topic_order_rebuild = False

        for s_num, s_r_idx, s_c_idx, s_b_name in season_entries:
            logger.info(f"\n==========================================")
            logger.info(f"📺 MAVSUM {s_num}: '{s_b_name}'")
            logger.info(f"==========================================")

            # Agar serial allaqachon bazada bo'lsa, mavjud mavsumni tekshiramiz (yangi mavsum faqat qism final_check dan o'tgach yaratiladi)
            season_id = None
            if series_id is not None:
                async with async_session_factory() as session:
                    series_repo = SeriesRepository(session)
                    all_seasons = await series_repo.get_seasons_by_series(series_id)
                    matched_season = next((s for s in all_seasons if s.season_number == s_num), None)
                    if matched_season:
                        season_id = matched_season.id

            # Agar mavsum tugmalari mavjud bo'lsa
            if len(season_entries) > 1 or s_r_idx is not None:
                try:
                    latest_card = await self.client.get_messages(target_bot, ids=card_msg.id)
                    if latest_card and latest_card.buttons:
                        card_msg = latest_card

                    # 1. Agar joriy karta mavsum tugmalarini ko'rsatmayotgan bo'lsa (masalan qismlar ko'rinib turgan bo'lsa),
                    # "Ortga / Fasllar" tugmasi orqali mavsumlar ro'yxatiga qaytamiz
                    has_season_buttons = any(
                        re.search(r'\b(?:\d+[-_]?\s*(?:fasl|mavsum)|(?:fasl|mavsum)\s*\d+)\b', b.text.lower())
                        for row in (card_msg.buttons or []) for b in row
                    )
                    if not has_season_buttons:
                        for b_r, b_row in enumerate(card_msg.buttons or []):
                            for b_c, b in enumerate(b_row):
                                if any(w in b.text.lower() for w in ["fasllar", "mavsumlar", "ortga", "orqaga", "◀️", "back"]):
                                    logger.info(f"Mavsumlar menyusiga qaytish bosilmoqda: '{b.text}'...")
                                    await self.safe_click(card_msg, b_r, b_c)
                                    await asyncio.sleep(2.5)
                                    card_msg = await self.client.get_messages(target_bot, ids=card_msg.id)
                                    break

                    # 2. s_num mavsum tugmasini joriy kartadan matn bo'yicha qidiramiz
                    season_btn_pos = None
                    for b_r, b_row in enumerate(card_msg.buttons or []):
                        for b_c, b in enumerate(b_row):
                            b_t = b.text.lower()
                            if f"{s_num}-fasl" in b_t or f"{s_num}-mavsum" in b_t or f"{s_num} fasl" in b_t or f"{s_num} mavsum" in b_t or f"fasl {s_num}" in b_t or f"mavsum {s_num}" in b_t:
                                season_btn_pos = (b_r, b_c, b.text)
                                break
                        if season_btn_pos:
                            break

                    if not season_btn_pos and s_r_idx is not None:
                        season_btn_pos = (s_r_idx, s_c_idx, s_b_name)

                    if season_btn_pos:
                        sr, sc, s_name = season_btn_pos
                        logger.info(f"Fasl tugmasi bosilmoqda: '{s_name}'...")
                        await asyncio.sleep(2.0)
                        _, s_flood = await self.safe_click(card_msg, sr, sc)
                        if s_flood > 0:
                            await handle_bot_flood_wait(target_bot, s_flood, context="Fasl bosishda")
                            await self.safe_click(card_msg, sr, sc)
                        await asyncio.sleep(2.5)
                        refreshed = await self.client.get_messages(target_bot, ids=card_msg.id)
                        if refreshed and refreshed.buttons:
                            card_msg = refreshed
                except BotFloodWaitError:
                    raise
                except Exception as s_err:
                    logger.debug(f"Fasl tugmasini bosishda xatolik: {s_err}")

            # Ushbu mavsum qismlari tugmalarini yig'ish (barcha sahifalarni to'liq aylanib chiqish)
            episodes_grid_msg_id = card_msg.id
            episodes_map = {}
            pages_traversed = 0
            while True:
                pages_traversed += 1
                for r_idx, row in enumerate(card_msg.buttons or []):
                    for c_idx, btn in enumerate(row):
                        t = btn.text.strip()
                        if t.isdigit():
                            episodes_map[int(t)] = (r_idx, c_idx, t)
                        else:
                            m_num = re.search(r'(\d+)\s*[-_]?\s*qism', t, re.I)
                            if m_num:
                                episodes_map[int(m_num.group(1))] = (r_idx, c_idx, t)

                # Keyingi sahifa tugmasi bormi? (▶️, ➡️, », ➡️ Keyingi)
                next_page_btn = None
                for r_idx, row in enumerate(card_msg.buttons or []):
                    for c_idx, btn in enumerate(row):
                        b_t = btn.text.strip()
                        if b_t in ["▶️", "➡️", "»"] or "keyingi" in b_t.lower() or "▶️" in b_t or "➡️" in b_t:
                            next_page_btn = (r_idx, c_idx)
                            break
                    if next_page_btn:
                        break

                if not next_page_btn or pages_traversed >= 15:
                    break

                await card_msg.click(next_page_btn[0], next_page_btn[1])
                await asyncio.sleep(2.0)
                refreshed = await self.client.get_messages(target_bot, ids=episodes_grid_msg_id)
                if refreshed and refreshed.buttons:
                    card_msg = refreshed
                else:
                    break

            # 1-sahifaga qaytish (◀️, ⬅️, «, ⬅️ Oldingi)
            while True:
                prev_page_btn = None
                for r_idx, row in enumerate(card_msg.buttons or []):
                    for c_idx, btn in enumerate(row):
                        b_t = btn.text.strip()
                        if b_t in ["◀️", "⬅️", "«"] or "oldingi" in b_t.lower() or "◀️" in b_t or "⬅️" in b_t:
                            prev_page_btn = (r_idx, c_idx)
                            break
                    if prev_page_btn:
                        break
                if not prev_page_btn:
                    break
                await card_msg.click(prev_page_btn[0], prev_page_btn[1])
                await asyncio.sleep(1.5)
                refreshed = await self.client.get_messages(target_bot, ids=episodes_grid_msg_id)
                if refreshed and refreshed.buttons:
                    card_msg = refreshed
                else:
                    break

            if not episodes_map:
                logger.warning(f"⚠️ {s_num}-mavsum uchun raqamlangan qism tugmalari topilmadi.")
                if series_id is None and s_num == 1:
                    QueueManager().update_status(item.id, "rejected", error_message="missing_s1_e1")
                    return False
                continue

            # M2: S1:E1 bo'lmasa yangi serialni 2-qismdan boshlab yozish taqiqlanadi!
            if series_id is None and s_num == 1 and 1 not in episodes_map:
                logger.warning(f"🛑 [M2]: Yangi serial '{title}' da 1-qism (S1:E1) topilmadi -> rejected ('missing_s1_e1')")
                QueueManager().update_status(item.id, "rejected", error_message="missing_s1_e1")
                return False

            logger.info(f"🎬 {s_num}-mavsumda {len(episodes_map)} ta qism topildi: {sorted(list(episodes_map.keys()))}")
            print(f"  🎬 [{s_num}-mavsum] Jami {len(episodes_map)} ta qism topildi. Yuklash boshlanmoqda...", flush=True)

            # Bazada mavjud qismlarni aniqlash
            existing_eps = set()
            if season_id is not None:
                async with async_session_factory() as session:
                    series_repo = SeriesRepository(session)
                    s_model = await series_repo.get_season_by_id(season_id)
                    if s_model and s_model.episodes:
                        for ep in s_model.episodes:
                            if ep.translations:
                                existing_eps.add(ep.episode_number)

            total_eps_in_season = len(episodes_map)
            season_total_done = len(existing_eps)
            sorted_ep_keys = sorted(episodes_map.keys())
            ep_pass_queue = []
            for ep_k in sorted_ep_keys:
                if ep_k in existing_eps:
                    logger.info(f"⏭ {s_num}-Mavsum, {ep_k}-qism allaqachon mavjud, o'tkazib yuborildi.")
                    print(f"  ⏭ [{s_num}-mavsum] {ep_k}-qism allaqachon bazada bor ({season_total_done}/{total_eps_in_season}), o'tkazib yuborildi.", flush=True)
                else:
                    ep_pass_queue.append(ep_k)
            permanently_skipped_eps: set[int] = set()

            for ep_num in ep_pass_queue:
                if ep_num in existing_eps or ep_num in permanently_skipped_eps:
                    continue

                # Anti-flood: Har bir qism oldidan kamida 3.5 soniya tanaffus
                await asyncio.sleep(3.5)

                try:
                    # Asosiy qismlar kartasini tiklash (agar sifat tugmalariga aylanib qolgan bo'lsa /start <hash> ni qayta chaqiradi)
                    card_msg, episodes_grid_msg_id = await self._reopen_series_episodes_card(
                        target_bot=target_bot,
                        episodes_grid_msg_id=episodes_grid_msg_id,
                        queries_to_try=queries_to_try,
                        s_num=s_num,
                        season_entries=season_entries,
                    )
                except Exception as e:
                    logger.debug(f"Qismlar ro'yxatini tiklashda xatolik: {e}")

                # ep_num tugmasini menyudan aniqlash (agar kerakli sahifada bo'lmasa, oldinga/orqaga varoqlaymiz)
                target_r_idx, target_c_idx = None, None
                btn_name = str(ep_num)

                for _nav in range(10):
                    card_msg = await self.client.get_messages(target_bot, ids=episodes_grid_msg_id)
                    if not card_msg or not getattr(card_msg, "buttons", None):
                        async for m_cand in self.client.iter_messages(target_bot, limit=5):
                            if m_cand.buttons and any(b for r in m_cand.buttons for b in r if b.text.strip().isdigit() or "qism" in b.text.lower()):
                                card_msg = m_cand
                                episodes_grid_msg_id = m_cand.id
                                break
                    if not card_msg or not getattr(card_msg, "buttons", None):
                        await asyncio.sleep(1.0)
                        continue
                    visible_digits = []
                    for row_idx, row in enumerate(card_msg.buttons or []):
                        for col_idx, btn in enumerate(row):
                            t = btn.text.strip()
                            if t.isdigit():
                                visible_digits.append(int(t))
                            else:
                                m_ep_d = re.search(r'^(\d+)\s*[-_]?\s*qism', t, re.I)
                                if m_ep_d:
                                    visible_digits.append(int(m_ep_d.group(1)))
                            if t == str(ep_num) or t.startswith(f"{ep_num}-") or t.startswith(f"{ep_num} "):
                                target_r_idx, target_c_idx, btn_name = row_idx, col_idx, btn.text
                                break
                        if target_r_idx is not None:
                            break

                    if target_r_idx is not None:
                        break

                    # Agar kartada faqat sifat tugmalari (480/720/1080) yoki "Qismlar ro'yxati" turgan bo'lsa, menyuni qayta ochamiz
                    if not visible_digits and card_msg and card_msg.buttons:
                        card_msg, episodes_grid_msg_id = await self._reopen_series_episodes_card(
                            target_bot=target_bot,
                            episodes_grid_msg_id=episodes_grid_msg_id,
                            queries_to_try=queries_to_try,
                            s_num=s_num,
                            season_entries=season_entries,
                        )
                        continue

                    # Agar ushbu sahifada topilmasa, sahifani varoqlaymiz
                    if visible_digits:
                        if ep_num > max(visible_digits):
                            n_btn = next(
                                (
                                    (r, c)
                                    for r, row in enumerate(card_msg.buttons or [])
                                    for c, b in enumerate(row)
                                    if b.text.strip() in ["▶️", "➡️", "»"] or "keyingi" in b.text.lower() or "▶️" in b.text or "➡️" in b.text
                                ),
                                None,
                            )
                            if n_btn:
                                await card_msg.click(n_btn[0], n_btn[1])
                                await asyncio.sleep(2.0)
                                continue
                        elif ep_num < min(visible_digits):
                            p_btn = next(
                                (
                                    (r, c)
                                    for r, row in enumerate(card_msg.buttons or [])
                                    for c, b in enumerate(row)
                                    if b.text.strip() in ["◀️", "⬅️", "«"] or "oldingi" in b.text.lower() or "◀️" in b.text or "⬅️" in b.text
                                ),
                                None,
                            )
                            if p_btn:
                                await card_msg.click(p_btn[0], p_btn[1])
                                await asyncio.sleep(2.0)
                                continue
                    break

                if target_r_idx is None:
                    logger.warning(f"⚠️ {s_num}-Mavsum, {ep_num}-qism tugmasi menyuda topilmadi, tartib buzilmasligi uchun to'xtatildi.")
                    if s_num == 1 and ep_num == 1 and 1 not in existing_eps:
                        await QueueManager().update_status_async(item.id, "rejected", error_message="s1_e1_button_not_found")
                        return False
                    break

                season_total_done = len(existing_eps)
                logger.info(f"\n--- 📺 {s_num}-Mavsum, {ep_num}-qism yuklanmoqda ({btn_name}) [Qism: {ep_num}/{total_eps_in_season}, yuklangan: {season_total_done}] ---")
                print(f"  📺 [{s_num}-mavsum] {ep_num}-qism yuklanmoqda (Qism: {ep_num}/{total_eps_in_season}, yuklangan: {season_total_done})...", flush=True)

                try:
                    ep_video_msg = None

                    # Har bir qism uchun 3 martagacha urinish (anti-flood bilan)
                    for ep_attempt in range(3):
                        click_id = card_msg.id
                        success, click_flood = await self.safe_click(card_msg, target_r_idx, target_c_idx)
                        if click_flood > 0:
                            await handle_bot_flood_wait(target_bot, click_flood, context=f"Anti-flood ({ep_attempt + 1}/3)")
                            card_msg = await self.client.get_messages(target_bot, ids=episodes_grid_msg_id)
                            continue

                        await asyncio.sleep(2.5)

                        quality_msg = None
                        try:
                            refreshed_card = await self.client.get_messages(target_bot, ids=card_msg.id)
                            if refreshed_card and refreshed_card.buttons:
                                if any(b for row in refreshed_card.buttons for b in row if any(q in b.text.lower() for q in ["720", "1080", "480"])):
                                    quality_msg = refreshed_card
                                    card_msg = refreshed_card
                                    logger.info(f"ℹ️ Sifat tugmalari in-place kartada topildi: {[b.text for r in quality_msg.buttons for b in r]}")
                        except Exception as ref_err:
                            logger.debug(f"Card message yangilanishini tekshirishda xatolik: {ref_err}")

                        if not quality_msg:
                            def is_ep_or_quality(msgs):
                                for nm in msgs:
                                    if is_bot_flood_text(nm.text):
                                        return True
                                    if matches_series_video(nm, title, ep_num, total_eps_in_season, item=item):
                                        return True
                                    if nm.buttons and any(b for row in nm.buttons for b in row if any(q in b.text.lower() for q in ["720", "1080", "480"])):
                                        return True
                                return False

                            ep_reply_msgs = await poll_new_messages(self.client, target_bot, click_id, timeout=8.0, interval=0.35, condition=is_ep_or_quality)
                        else:
                            ep_reply_msgs = []

                        # Flood tekshiruvi:
                        flood_wait = get_flood_wait_seconds(ep_reply_msgs)
                        if flood_wait > 0:
                            await handle_bot_flood_wait(target_bot, flood_wait, context=f"Qism kutishda ({ep_attempt + 1}/3)")
                            card_msg = await self.client.get_messages(target_bot, ids=episodes_grid_msg_id)
                            continue

                        for nm in ep_reply_msgs:
                            if matches_series_video(nm, title, ep_num, total_eps_in_season, item=item):
                                ep_video_msg = nm
                                break
                            if nm.buttons and any(b for row in nm.buttons for b in row if any(q in b.text.lower() for q in ["720", "1080", "480"])):
                                quality_msg = nm
                                break

                        if quality_msg and not ep_video_msg:
                            q_btns = {}
                            for q_r, q_row in enumerate(quality_msg.buttons):
                                for q_c, q_b in enumerate(q_row):
                                    t = q_b.text.lower()
                                    if "720" in t:
                                        q_btns["720p"] = (q_r, q_c, q_b.text)
                                    elif "1080" in t:
                                        q_btns["1080p"] = (q_r, q_c, q_b.text)
                                    elif "480" in t:
                                        q_btns["480p"] = (q_r, q_c, q_b.text)
                            ordered_q_keys = [k for k in ("720p", "480p", "1080p") if k in q_btns]
                            for q_key in ordered_q_keys:
                                q_r, q_c, q_name = q_btns[q_key]
                                logger.info(f"Sifat tugmasi tanlanmoqda: '{q_name}'...")
                                q_click_id = quality_msg.id
                                await asyncio.sleep(2.0)
                                _, q_flood = await self.safe_click(quality_msg, q_r, q_c)
                                if q_flood > 0:
                                    await handle_bot_flood_wait(target_bot, q_flood, context="Sifat tugmasida")

                                def has_final_video(msgs):
                                    return any(
                                        is_bot_flood_text(vm.text) or matches_series_video(vm, title, ep_num, total_eps_in_season, item=item)
                                        for vm in msgs
                                    )

                                v_list = await poll_new_messages(self.client, target_bot, q_click_id, timeout=18.0, interval=0.4, condition=has_final_video)
                                v_flood = get_flood_wait_seconds(v_list)
                                if v_flood > 0:
                                    await handle_bot_flood_wait(target_bot, v_flood, context="Video kutishda")

                                cand_vm = None
                                for vm in v_list:
                                    if matches_series_video(vm, title, ep_num, total_eps_in_season, item=item) and not is_split_part_video_message(vm):
                                        cand_vm = vm
                                        break
                                if cand_vm:
                                    v_sz_mb = round((getattr(cand_vm.file, "size", 0) or 0) / (1024 * 1024), 1)
                                    if v_sz_mb <= 1980.0 or q_key == ordered_q_keys[-1]:
                                        ep_video_msg = cand_vm
                                        break
                                    else:
                                        logger.warning(f"⚠️ Qism '{q_name}' ({v_sz_mb} MB > 1980 MB), pastroq sifat tanlanmoqda...")
                                        try:
                                            ref_q = await self.client.get_messages(target_bot, ids=quality_msg.id)
                                            if ref_q and ref_q.buttons:
                                                quality_msg = ref_q
                                        except Exception:
                                            pass

                        if not ep_video_msg:
                            async for fallback_m in self.client.iter_messages(target_bot, limit=6):
                                if fallback_m.id <= click_id:
                                    break
                                if matches_series_video(fallback_m, title, ep_num, total_eps_in_season, item=item):
                                    ep_video_msg = fallback_m
                                    logger.info(f"ℹ️ Zaxiradagi xabarlardan {ep_num}-qism videosi topildi (Msg ID: {ep_video_msg.id})")
                                    break

                        if ep_video_msg:
                            break

                        # 4f: Agar matches_series_video nom mos kelmagani sababli needs_review qo'ygan bo'lsa (faqat 1-qismda!)
                        if getattr(item, "status", None) == "needs_review":
                            if uploaded_count == 0 and series_id is None:
                                await QueueManager().update_status_async(item.id, "needs_review", error_message=getattr(item, "reason", "series_video_title_mismatch"))
                                return False
                            else:
                                item.status = "in_progress"

                        logger.warning(f"⚠️ {s_num}-Mavsum, {ep_num}-qism ({ep_attempt + 1}/3) urinishda olinmadi, 2.5 soniyadan so'ng qayta uriniladi...")
                        await asyncio.sleep(2.5)
                        card_msg, episodes_grid_msg_id = await self._reopen_series_episodes_card(
                            target_bot=target_bot,
                            episodes_grid_msg_id=episodes_grid_msg_id,
                            queries_to_try=queries_to_try,
                            s_num=s_num,
                            season_entries=season_entries,
                        )

                    if not ep_video_msg:
                        logger.warning(f"❌ {s_num}-Mavsum, {ep_num}-qism videosi botdan qabul qilinmadi!")
                        if getattr(item, "status", None) == "needs_review":
                            await QueueManager().update_status_async(item.id, "needs_review", error_message=getattr(item, "reason", "series_video_title_mismatch"))
                            return False
                        if s_num == 1 and ep_num == 1 and 1 not in existing_eps:
                            await QueueManager().update_status_async(item.id, "rejected", error_message="s1_e1_video_not_received")
                            return False
                        last_ep_error = last_ep_error or f"ep_{ep_num}_video_not_received"
                        break

                    # 4d: Fasl/qism raqami donor tugma matni + fayl nomi + caption'dan, ziddiyat bo'lsa needs_review
                    v_fname = getattr(getattr(ep_video_msg, "file", None), "name", None) or ""
                    v_cap = getattr(ep_video_msg, "text", None) or getattr(ep_video_msg, "message", None) or ""
                    cons_ok, cons_reason = verify_season_episode_consistency(
                        btn_season=s_num,
                        btn_episode=ep_num,
                        filename=v_fname,
                        caption=v_cap,
                    )
                    if cons_ok:
                        fn_anom = detect_text_episode_anomaly(v_fname, v_cap, expected_season=s_num, expected_episode=ep_num)
                        if fn_anom:
                            cons_ok, cons_reason = False, fn_anom
                    if cons_ok:
                        sig_store = getattr(self, "_ep_sig_guard", None)
                        if sig_store is None:
                            sig_store = {}
                            self._ep_sig_guard = sig_store
                        run_sigs = sig_store.setdefault((str(series_id or title).lower(), int(s_num)), {})
                        dup_sig = detect_duplicate_episode_signature(
                            run_sigs,
                            getattr(getattr(ep_video_msg, "file", None), "size", None),
                            extract_message_duration(ep_video_msg),
                            ep_num,
                        )
                        if dup_sig:
                            cons_ok, cons_reason = False, dup_sig
                    if not cons_ok:
                        logger.warning(f"⚠️ [4d ZIDDIYAT]: {cons_reason} -> needs_review")
                        QueueManager().update_status(item.id, "needs_review", error_message=cons_reason)
                        return False

                    # 1. Avval Storage kanalga yuklash (M1/M2)
                    storage_caption = (
                        f"🎬 <b>{html.escape(title)}</b>\n"
                        f"🔢 <b>{s_num}-Mavsum, {ep_num}-Qism</b>\n"
                        + (f"📅 <b>Yili:</b> {year}\n" if year else "")
                    )
                    storage_msg = await self._upload_video_to_chat(
                        video_msg=ep_video_msg,
                        target_chat=storage_chat,
                        reply_to=None,
                        caption=storage_caption
                    )
                    if not storage_msg:
                        logger.error(f"❌ {ep_num}-qism Storage kanalga yuklanmadi!")
                        if s_num == 1 and ep_num == 1 and 1 not in existing_eps:
                            await QueueManager().update_status_async(item.id, "failed", error_message="s1_e1_storage_upload_failed")
                            return False
                        last_ep_error = last_ep_error or f"ep_{ep_num}_storage_upload_failed"
                        break

                    ep_bot_file_id = None
                    try:
                        from telethon.utils import pack_bot_file_id
                        if storage_msg and storage_msg.media:
                            ep_bot_file_id = pack_bot_file_id(storage_msg.media)
                    except Exception:
                        pass
                    if not ep_bot_file_id and getattr(storage_msg, "id", None):
                        ep_bot_file_id = getattr(storage_msg, "file_id", None) or f"tg_ep_{storage_msg.id}"

                    ep_duration = extract_message_duration(storage_msg) or extract_message_duration(ep_video_msg)
                    ep_size = (
                        getattr(getattr(storage_msg, "file", None), "size", None)
                        or getattr(getattr(ep_video_msg, "file", None), "size", None)
                    )
                    fin_payload = {
                        "telegram_file_id": ep_bot_file_id,
                        "storage_channel_message_id": getattr(storage_msg, "id", None),
                        "language": "O'zbekcha",
                        "season_number": s_num,
                        "episode_number": ep_num,
                        "duration": ep_duration,
                        "file_size": ep_size,
                    }
                    f_ok, f_defects = final_check("episode", fin_payload, fin_payload)
                    if not f_ok:
                        logger.warning(f"🛑 Episode S{s_num}:E{ep_num} final_check rad etildi: {f_defects}")
                        async with async_session_factory() as session:
                            await record_rejection(
                                session=session,
                                media_type="episode",
                                source=src_name,
                                source_key=f"{unified_source_key}:S{s_num}E{ep_num}",
                                title=f"{title} (S{s_num}:E{ep_num})",
                                payload=fin_payload,
                                defects=f_defects,
                            )
                            await session.commit()
                        d_codes = ",".join(d.get("code", "unknown") for d in f_defects)
                        last_ep_error = f"final_check_failed:{d_codes}"
                        permanently_skipped_eps.add(ep_num)
                        if s_num == 1 and ep_num == 1 and 1 not in existing_eps:
                            await QueueManager().update_status_async(item.id, "rejected", error_message=f"s1_e1_final_check_failed:{d_codes}")
                            return False
                        break

                    # 1.5 Vision-First Smart Enricher (yangi serialning 1-qismi uchun kadrdan haqiqiy nom + TMDb boyitish)
                    if series_id is None and s_num == 1 and ep_num == 1:
                        try:
                            from app.core.quota_budget import get_render_media_lock

                            async with get_render_media_lock():
                                s1e1_frames = await self.verifier.extract_frames_from_message(self.client, storage_msg, num_frames=3, chunk_size_mb=22)
                            s1e1_fname = getattr(getattr(storage_msg, "file", None), "name", None) or getattr(getattr(ep_video_msg, "file", None), "name", None)
                            vg_res = {}
                            if s1e1_frames:
                                vg_res = await self.verifier.verify_content(
                                    frames_b64=s1e1_frames,
                                    expected_title=title,
                                    expected_type="series",
                                    expected_season=s_num,
                                    expected_episode=ep_num,
                                ) or {}
                            if s1e1_frames or s1e1_fname or vg_res.get("detected_title"):
                                v_meta = await enrich_movie_smart(
                                    raw_title=clean_query or item.title,
                                    year=item.year,
                                    original_title=getattr(item, "original_title", None),
                                    source_poster=item.poster_url,
                                    caption=caption,
                                    media_type=getattr(item, "media_type", "series"),
                                    tmdb_id=getattr(item, "tmdb_id", None),
                                    video_frames_b64=s1e1_frames,
                                    video_filename=s1e1_fname,
                                    vision_gate={
                                        "detected_title": vg_res.get("detected_title"),
                                        "confidence": vg_res.get("confidence", "HIGH"),
                                        "frames_b64": s1e1_frames,
                                        "filename": s1e1_fname,
                                    },
                                )
                                if v_meta and v_meta.get("tmdb_id"):
                                    meta = v_meta
                                    title = meta["title"]
                                    year = meta["release_year"] or item.year
                                    year_str = f" ({year})" if year else ""
                        except Exception as ve_err:
                            logger.debug(f"Vision-First series enrich warning: {ve_err}")

                    # 1.6 Universal AI Vision Gate (Har bir qism 100% tekshiriladi)
                    v_ok, v_err = await verify_autopilot_media_vision(
                        client=self.client,
                        verifier=self.verifier,
                        storage_msg=storage_msg,
                        title=title,
                        kind="series",
                        season_number=s_num,
                        episode_number=ep_num,
                        num_frames=3,
                        chunk_size_mb=22,
                    )
                    if not v_ok:
                        if (v_err or "").startswith("vision_unavailable:"):
                            logger.warning(f"⏸️ Vision Gate vaqtincha mavjud emas (S{s_num}:E{ep_num}): {v_err} -> queued")
                            await QueueManager().update_status_async(item.id, "queued", error_message=(v_err or "vision_unavailable")[:300])
                            return False
                        logger.warning(f"🛑 Vision Gate rad etdi (S{s_num}:E{ep_num}): {v_err}")
                        v_defects = [{"code": "vision_content_mismatch", "message": v_err}]
                        async with async_session_factory() as session:
                            await record_rejection(
                                session=session,
                                media_type="episode",
                                source=src_name,
                                source_key=f"{unified_source_key}:S{s_num}E{ep_num}",
                                title=f"{title} (S{s_num}:E{ep_num})",
                                payload=fin_payload,
                                defects=v_defects,
                            )
                            await session.commit()
                        if self.notify_user:
                            await self._notify(
                                f"🛑 <b>Vision Gate Chalkashlikni Fosh Qildi!</b>\n"
                                f"🎬 <b>Serial:</b> {title} (S{s_num}:E{ep_num})\n"
                                f"⚠️ <b>Sabab:</b> {v_err}\n"
                                f"🚫 Ushbu qism bazaga kiritilmadi va rad etildi."
                            )
                        last_ep_error = f"vision_mismatch:{v_err}"
                        permanently_skipped_eps.add(ep_num)
                        if s_num == 1 and ep_num == 1 and 1 not in existing_eps:
                            await QueueManager().update_status_async(item.id, "rejected", error_message=f"vision_mismatch:{v_err}")
                            return False
                        break

                    # 1.7 Topicga yuklashdan OLDIN DB/multi-title dublikat tekshiruvi (Telegramga takroriy video yubormaslik uchun!)
                    existing_orphan_ep_id = None
                    skip_before_topic_upload = False
                    async with async_session_factory() as pre_session:
                        from sqlalchemy import select as sa_select
                        from app.core.admission_gate import check_file_belongs_to_multiple_titles
                        from app.infrastructure.db.models import EpisodeTranslationModel

                        multi_defect = await check_file_belongs_to_multiple_titles(
                            session=pre_session,
                            telegram_file_id=ep_bot_file_id,
                            storage_channel_message_id=storage_msg.id,
                        )
                        if multi_defect:
                            await record_rejection(
                                session=pre_session,
                                media_type="episode",
                                source=src_name,
                                source_key=f"{unified_source_key}:S{s_num}E{ep_num}",
                                title=f"{title} (S{s_num}:E{ep_num})",
                                payload=fin_payload,
                                defects=[multi_defect],
                            )
                            await pre_session.commit()
                            last_ep_error = "file_belongs_to_multiple_titles"
                            permanently_skipped_eps.add(ep_num)
                            if series_id is None and s_num == 1 and ep_num == 1:
                                await QueueManager().update_status_async(item.id, "rejected", error_message="file_belongs_to_multiple_titles")
                                return False
                            skip_before_topic_upload = True
                        elif season_id is not None:
                            pre_dup_stmt = sa_select(EpisodeModel.id).where(
                                EpisodeModel.season_id == season_id,
                                EpisodeModel.episode_number == ep_num,
                            ).limit(1)
                            pre_dup_id = (await pre_session.execute(pre_dup_stmt)).scalar_one_or_none()
                            if pre_dup_id:
                                tr_stmt = sa_select(EpisodeTranslationModel.id).where(
                                    EpisodeTranslationModel.episode_id == pre_dup_id
                                ).limit(1)
                                if (await pre_session.execute(tr_stmt)).scalar_one_or_none():
                                    logger.info(f"⏭ Pre-topic DB tekshiruv: Season ID={season_id}, Ep={ep_num} tarjimasi bilan allaqachon mavjud. Topicga yuklanmadi.")
                                    existing_eps.add(ep_num)
                                    permanently_skipped_eps.add(ep_num)
                                    skip_before_topic_upload = True
                                else:
                                    existing_orphan_ep_id = pre_dup_id
                    if skip_before_topic_upload:
                        continue

                    # 2. Topic ochish (agar yangi serial bo'lsa, S1:E1 final_check dan o'tgandan KEYIN!) va Topicga yuborish
                    created_new_topic_now = False
                    if not thread_id:
                        topic_name = f"🎬 {title} (Serial){year_str}"
                        logger.info(f"ℹ️ Forum Topic ochilmoqda: '{topic_name}'...")
                        thread_id = await self._create_topic(chat_id=target_chat, title=topic_name)
                        if not thread_id:
                            logger.error("Serial uchun Topic ochib bo'lmadi!")
                            if series_id is None and s_num == 1 and ep_num == 1:
                                QueueManager().update_status(item.id, "failed", error_message="topic_creation_failed")
                                return False
                            continue
                        created_new_topic_now = True
                        cache = getattr(self, "_topic_eps_cache", None)
                        if cache is None:
                            cache = {}
                            self._topic_eps_cache = cache
                        cache[(str(target_chat), int(thread_id))] = set()
                        QueueManager().update_status(
                            item.id,
                            "in_progress",
                            topic_chat_id=target_chat_int,
                            topic_id=int(thread_id),
                            storage_message_id=int(storage_msg.id),
                        )

                        rating_str = f"⭐ <b>IMDb:</b> {meta['imdb_rating']}/10\n" if meta.get("imdb_rating") else ""
                        director_str = f"🎬 <b>Rejissyor:</b> {html.escape(meta['director'])}\n" if meta.get("director") else ""
                        cast_str = f"👥 <b>Aktyorlar:</b> {html.escape(meta['cast'][:120])}...\n" if meta.get("cast") else ""
                        trailer_str = f"🍿 <b>Treyler:</b> <a href=\"{meta['trailer_url']}\">YouTube</a>\n" if meta.get("trailer_url") else ""
                        welcome_text = (
                            f"🎬 <b>{html.escape(title)}</b> (Serial){year_str}\n"
                            f"🎭 <b>Janr:</b> {html.escape(meta.get('genres') or 'Serial')}\n"
                            f"{rating_str}{director_str}{cast_str}{trailer_str}"
                            f"\n📝 <b>Tavsif:</b>\n<i>{html.escape(meta.get('description') or '')}</i>\n\n"
                            f"⬇️ <i>Serial qismlari shu yerga yuklanmoqda...</i>"
                        )
                        if meta.get("poster_url"):
                            try:
                                await self.client.send_file(
                                    target_chat,
                                    file=meta["poster_url"],
                                    caption=welcome_text,
                                    reply_to=thread_id,
                                    parse_mode="html"
                                )
                            except Exception:
                                await self.client.send_message(target_chat, message=welcome_text, reply_to=thread_id, parse_mode="html")
                        else:
                            await self.client.send_message(target_chat, message=welcome_text, reply_to=thread_id, parse_mode="html")

                    ep_caption = (
                        f"🎬 <b>{html.escape(title)}</b>\n"
                        f"🔢 <b>{s_num}-Mavsum, {ep_num}-Qism</b>"
                    )
                    topic_eps = await self._get_topic_eps(target_chat, thread_id)
                    if (int(s_num), int(ep_num)) in topic_eps:
                        logger.info(f"⏭ [TOPIC GUARD] {s_num}-Mavsum, {ep_num}-qism topikda allaqachon bor, qayta yuklanmadi.")
                        topic_msg = None
                    else:
                        if would_break_topic_order(topic_eps, s_num, ep_num):
                            needs_topic_order_rebuild = True
                        topic_msg = await self._upload_video_to_chat(
                            video_msg=storage_msg,
                            target_chat=target_chat,
                            reply_to=thread_id,
                            caption=ep_caption
                        )
                        if not topic_msg:
                            logger.error(f"❌ {ep_num}-qism Topicga yuklanmadi!")
                            if series_id is None and s_num == 1 and ep_num == 1:
                                if created_new_topic_now:
                                    await self._delete_topic_safe(target_chat, thread_id)
                                QueueManager().update_status(item.id, "failed", error_message=f"topic_video_upload_failed (topic_id={thread_id})")
                                return False
                            continue
                        topic_eps.add((int(s_num), int(ep_num)))

                    # 3. M1/M2 Atomik DB tranzaksiya:
                    # S1:E1 bo'lsa va series_id None bo'lsa -> Source + Series(published) + Season(1) + Episode(1) + Translation bitta tranzaksiyada!
                    # Keyingi qismlar -> o'z tranzaksiyasida (avval (season_id, ep_num) mavjudligi tekshiriladi - 4d)
                    ep_entity = None
                    try:
                        async with async_session_factory() as session:
                            series_repo = SeriesRepository(session)
                            series_service = SeriesService(repository=series_repo, telegram_api=telegram_client)

                            if series_id is None:
                                source = SourceModel(
                                    name=title,
                                    type="superguruh",
                                    chat_id=target_chat_int,
                                    topic_id=int(thread_id) if thread_id else None
                                )
                                session.add(source)
                                await session.flush()

                                series_data = SeriesCreate(
                                    title=title,
                                    original_title=meta.get("original_title") or getattr(item, "original_title", None),
                                    title_ru=meta.get("title_ru"),
                                    title_en=meta.get("title_en"),
                                    search_aliases=meta.get("search_aliases"),
                                    description=meta.get("description"),
                                    poster_url=meta.get("poster_url"),
                                    trailer_url=meta.get("trailer_url"),
                                    imdb_rating=meta.get("imdb_rating"),
                                    tmdb_id=meta.get("tmdb_id"),
                                    release_year=year,
                                    director=meta.get("director"),
                                    cast=meta.get("cast"),
                                    category_ids=meta.get("category_ids"),
                                    page_ids=resolve_page_ids(item, meta),
                                    source_id=source.id,
                                    source_type=getattr(item, "source", None) or ("kinochilar" if "kinochilar" in getattr(item, "url", "") else "uzmovi"),
                                    status=resolve_series_status_from_meta(meta),
                                    publish_status="published",
                                    is_18_plus=bool(meta.get("is_18_plus", False))
                                )
                                created_series = await series_service.create_series(series_data)
                                series_id = created_series.id

                                created_season = await series_service.create_season(SeasonCreate(
                                    series_id=series_id,
                                    season_number=s_num,
                                    title=f"{s_num}-Mavsum"
                                ))
                                season_id = created_season.id
                            elif season_id is None:
                                all_seasons = await series_repo.get_seasons_by_series(series_id)
                                matched_season = next((s for s in all_seasons if s.season_number == s_num), None)
                                if not matched_season:
                                    created_season = await series_service.create_season(SeasonCreate(
                                        series_id=series_id,
                                        season_number=s_num,
                                        title=f"{s_num}-Mavsum"
                                    ))
                                    season_id = created_season.id
                                else:
                                    season_id = matched_season.id

                            # 4d: Qism DB'ga yozilishidan oldin (season_id, episode_number) mavjudligi tekshirilsin
                            if existing_orphan_ep_id:
                                ep_entity = await session.get(EpisodeModel, existing_orphan_ep_id)
                            else:
                                from sqlalchemy import select as sa_select
                                from app.infrastructure.db.models import EpisodeTranslationModel

                                dup_ep_stmt = sa_select(EpisodeModel.id).where(
                                    EpisodeModel.season_id == season_id,
                                    EpisodeModel.episode_number == ep_num
                                ).limit(1)
                                dup_ep_id = (await session.execute(dup_ep_stmt)).scalar_one_or_none()
                                if dup_ep_id:
                                    tr_stmt = sa_select(EpisodeTranslationModel.id).where(
                                        EpisodeTranslationModel.episode_id == dup_ep_id
                                    ).limit(1)
                                    if (await session.execute(tr_stmt)).scalar_one_or_none():
                                        logger.info(f"⏭ DB tekshiruv: Season ID={season_id}, Ep={ep_num} allaqachon mavjud. O'tkazib yuborildi.")
                                        existing_eps.add(ep_num)
                                        permanently_skipped_eps.add(ep_num)
                                        continue
                                    ep_entity = await session.get(EpisodeModel, dup_ep_id)

                            if not ep_entity:
                                ep_entity = await series_service.create_episode(EpisodeCreate(
                                    season_id=season_id,
                                    episode_number=ep_num,
                                    title=f"{ep_num}-qism",
                                    duration=max(1, int(ep_duration // 60)) if ep_duration and ep_duration >= 60 else ep_duration
                                ))
                            ep_id = ep_entity.id

                            ep_size_bytes = (
                                getattr(getattr(storage_msg, "file", None), "size", None)
                                or getattr(getattr(storage_msg, "video", None), "size", None)
                            )
                            await series_repo.add_episode_translation(
                                episode_id=ep_id,
                                language="O'zbekcha",
                                telegram_file_id=ep_bot_file_id,
                                storage_channel_message_id=storage_msg.id,
                                file_size_bytes=int(ep_size_bytes) if ep_size_bytes else None,
                                quality=extract_quality_label(getattr(self, "_last_chosen_quality", None), "O'zbekcha"),
                            )
                            cur_series = await session.get(SeriesModel, series_id)
                            if cur_series:
                                await promote_to_published(
                                    session,
                                    cur_series,
                                    source=src_name,
                                    source_key=unified_source_key
                                )
                            await session.commit()

                            # Obunachilarga yangi qism xabarnomasi
                            try:
                                from app.api.v1.series_subscriptions import broadcast_new_episode_notification
                                await broadcast_new_episode_notification(
                                    db=session,
                                    series_id=series_id,
                                    season_number=s_num,
                                    episode_number=ep_num,
                                    display_code=getattr(ep_entity, "code", None) or ep_entity.display_code
                                )
                            except Exception as sub_err:
                                logger.warning(f"Error broadcasting episode notification: {sub_err}")
                            await maybe_enqueue_channel_announcement(
                                session,
                                media_type="series",
                                media_id=series_id,
                                season_number=s_num,
                                episode_number=ep_num,
                                episode_code=getattr(ep_entity, "short_code", None) or getattr(ep_entity, "code", None),
                                max_existing_episode=max(existing_eps, default=0),
                                tmdb_meta=meta,
                            )
                            await maybe_enqueue_channel_digest(
                                session,
                                media_type="series",
                                media_id=series_id,
                                season_number=s_num,
                                episode_number=ep_num,
                            )
                            await session.commit()
                    except Exception as db_ep_err:
                        logger.error(f"❌ S{s_num}:E{ep_num} atomik DB tranzaksiyada xatolik: {db_ep_err}")
                        last_ep_error = f"db_transaction_failed:{db_ep_err}"
                        permanently_skipped_eps.add(ep_num)
                        if series_id is None and s_num == 1 and ep_num == 1:
                            if created_new_topic_now:
                                await self._delete_topic_safe(target_chat, thread_id)
                            await QueueManager().update_status_async(item.id, "failed", error_message=last_ep_error)
                            return False
                        continue

                    try:
                        await delete_cache_pattern("cache:series:*")
                        await delete_cache_pattern("cache:episode:*")
                    except Exception:
                        pass

                    if uploaded_count == 0 and hasattr(self.dup_checker, "record_added"):
                        try:
                            self.dup_checker.record_added(
                                item_id=series_id,
                                title=title,
                                original_title=meta.get("original_title"),
                                year=year,
                                media_type="series",
                                tmdb_id=meta.get("tmdb_id"),
                                url=getattr(item, "url", None),
                            )
                        except Exception:
                            pass

                    uploaded_count += 1
                    existing_eps.add(ep_num)
                    if uploaded_count == 1 and series_id:
                        await localize_media_poster_safe(
                            "series",
                            series_id,
                            tmdb_id=meta.get("tmdb_id"),
                            poster_url=meta.get("poster_url"),
                        )
                    season_total_done = len(existing_eps)
                    logger.info(f"✅ {s_num}-Mavsum, {ep_num}-qism to'liq yuklandi va bazaga bog'landi! (Storage Msg: {storage_msg.id})")
                    print(f"  ✅ [{s_num}-mavsum] {ep_num}-qism saqlandi va ulandi ({season_total_done}/{total_eps_in_season})", flush=True)

                    # Topic ichiga tasdiqlash xabari
                    if ep_entity and topic_msg:
                        ep_code_val = getattr(ep_entity, "code", None) or ep_entity.display_code
                        confirm_text = (
                            f"✅ <b>{ep_num}-qism</b> saqlandi va indekslandi.\n"
                            f"🔑 Qism kodi: <code>{ep_code_val}</code>\n"
                            f"📺 Serial kodi: <code>s_{series_id}</code>"
                        )
                        try:
                            reply_target = topic_msg.id if topic_msg else thread_id
                            await self.client.send_message(
                                target_chat,
                                message=confirm_text,
                                reply_to=reply_target,
                                parse_mode="html"
                            )
                        except Exception as conf_err:
                            logger.warning(f"Tasdiqlash xabari yuborilmadi: {conf_err}")

                    # Navbat statusini yangilash
                    try:
                        await QueueManager().update_status_async(
                            item.id,
                            "in_progress",
                            downloaded_episodes=season_total_done,
                            episodes_count=total_eps_in_season,
                            topic_chat_id=target_chat_int,
                            topic_id=int(thread_id) if thread_id else None,
                            storage_message_id=int(storage_msg.id),
                            media_id=int(series_id) if series_id else None,
                        )
                    except Exception:
                        pass

                    if max_episodes and uploaded_count >= max_episodes:
                        logger.info(f"🛑 Belgilangan qismlar limitiga ({max_episodes}) yetildi. Serial sikli to'xtatildi.")
                        print(f"  🛑 Belgilangan qismlar limitiga ({max_episodes}) yetildi.", flush=True)
                        break

                    # Keyingi qism uchun qismlar ro'yxatiga qaytish
                    try:
                        latest_card = await self.client.get_messages(target_bot, ids=episodes_grid_msg_id)
                        if latest_card and latest_card.buttons:
                            for b_r, b_row in enumerate(latest_card.buttons):
                                for b_c, b_btn in enumerate(b_row):
                                    if any(w in b_btn.text.lower() for w in ["qismlar", "orqaga", "ortga"]):
                                        await self.safe_click(latest_card, b_r, b_c)
                                        await asyncio.sleep(2.0)
                                        card_msg = await self.client.get_messages(target_bot, ids=episodes_grid_msg_id)
                                        break
                    except Exception:
                        pass

                    await asyncio.sleep(3.5)
                except BotFloodWaitError:
                    raise
                except Exception as ep_err:
                    logger.error(f"❌ {ep_num}-qismni yuklashda xatolik: {ep_err}")
                    print(f"  ❌ [{s_num}-mavsum] {ep_num}-qismda xatolik: {ep_err}", flush=True)
                    await asyncio.sleep(3.5)

            # Agar keyingi mavsum mavjud bo'lsa, mavsumlar menyusiga qaytish
            if len(season_entries) > 1 and s_num != season_entries[-1][0]:
                try:
                    latest_card = await self.client.get_messages(target_bot, ids=card_msg.id)
                    if latest_card and latest_card.buttons:
                        for b_r, b_row in enumerate(latest_card.buttons):
                            for b_c, b_btn in enumerate(b_row):
                                if "fasl" in b_btn.text.lower() or "mavsum" in b_btn.text.lower() or "orqaga" in b_btn.text.lower():
                                    await latest_card.click(b_r, b_c)
                                    await asyncio.sleep(1.0)
                                    card_msg = await self.client.get_messages(target_bot, ids=card_msg.id)
                                    break
                except Exception:
                    pass

        if uploaded_count > 0:
            if needs_topic_order_rebuild and series_id and target_chat and storage_chat:
                rebuilt_tid = await rebuild_series_topic_in_order(self, series_id, storage_chat=storage_chat, target_chat=target_chat)
                if rebuilt_tid:
                    thread_id = rebuilt_tid
            await QueueManager().update_status_async(
                item.id,
                "published",
                topic_chat_id=target_chat_int,
                topic_id=int(thread_id) if thread_id else None,
                media_id=int(series_id) if series_id else None,
            )
        elif series_id is not None and not last_ep_error:
            await QueueManager().update_status_async(
                item.id,
                "already_exists",
                error_message="Barcha qismlar allaqachon mavjud",
            )
        else:
            await QueueManager().update_status_async(
                item.id,
                "failed",
                error_message=last_ep_error or "no_episodes_uploaded",
            )

        logger.info(f"\n🎉 Serial yakunlandi: {title} | {uploaded_count} ta yangi qism yuklandi.")
        print(f"  🎉 Serial yakunlandi: {title} | {uploaded_count} ta yangi qism yuklandi.", flush=True)
        return uploaded_count > 0

    async def run_single_movie(self, item: QueueItem, target_bot: str = "asilmediabot") -> bool:
        # Agar item manbasi boshqa bot bo'lsa, mos botga to'g'rilash
        if getattr(item, "source", None) == "asilmedia":
            target_bot = "asilmediabot"
        elif getattr(item, "source", None) == "uzmovi":
            target_bot = "UzmovieTV_Bot"
        elif getattr(item, "source", None) == "kinochilar":
            target_bot = "kinochilar_fast_bot"

        logger.info("\n" + "="*55)
        logger.info(f"🎬 MODERATOR SIKLI: '{item.title}' ({item.year or 'Noma\'lum'}) | BOT: @{target_bot}")
        logger.info("="*55)

        # 1. Dublikat va Qora ro'yxat tekshiruvi
        dup_check = await self.dup_checker.check(
            title=item.title,
            year=item.year,
            original_title=item.original_title,
            media_type=item.media_type,
            url=getattr(item, "url", None)
        )
        if dup_check.match_type == "blacklist":
            logger.warning(
                f"🛑 [QORA RO'YXAT] '{item.title}' taqiqlangan: {dup_check.reason}. O'tkazib yuborildi."
            )
            QueueManager().update_status(
                item.id,
                "blacklisted",
                error_message=f"Qora ro'yxatda: {dup_check.reason}"
            )
            return False
        elif dup_check.is_duplicate:
            logger.warning(
                f"⚠️ [DUBLIKAT] '{item.title}' bazada mavjud: "
                f"[{dup_check.matched_type}] '{dup_check.matched_title}' "
                f"(ID: {dup_check.matched_id}, Kod: {dup_check.matched_code}). O'tkazib yuborildi."
            )
            QueueManager().update_status(
                item.id,
                "already_exists",
                error_message=f"Bazada mavjud: {dup_check.reason} (ID: {dup_check.matched_id})"
            )
            return False

        # 1b. Zero-waste Pre-Flight: trash/trailer check BEFORE contacting donor bot
        if re.search(r"\b(?:camrip|hdts|ts|telesync|treyler|trailer|tizer|teaser|anons|tez\s+kunda)\b", f"{item.title or ''} {getattr(item, 'url', None) or ''}", re.IGNORECASE):
            logger.warning(f"🗑️ [PREFLIGHT AX-LAT]: '{item.title}' -> rejected (donor bot so'ralmadi)")
            QueueManager().update_status(item.id, "rejected", error_message="trash_or_trailer_preflight")
            return False

        # 2. Botdan video olish (video_msg va card_msg olinadi)
        print(f"  🔍 '{item.title}' bo'yicha @{target_bot} botidan video qidirilmoqda...", flush=True)
        video_msg = await self._fetch_video(item=item, target_bot=target_bot)
        if not video_msg:
            if getattr(item, "status", None) in ("needs_review", "already_exists", "rejected"):
                return False

            # M6: Agar item movie sifatida kelgan bo'lsa, ammo donor bot serial tugmalarini qaytargan bo'lsa
            if self._last_card_msg and self._last_card_msg.buttons:
                part_btns = extract_movie_part_buttons(self._last_card_msg)
                if part_btns and getattr(item, "media_type", "movie") in ("movie", "multfilm"):
                    mp_res = await run_multipart_movie_if_applicable(
                        self,
                        item=item,
                        target_bot=target_bot,
                        card_msg=self._last_card_msg,
                        part_btns=part_btns,
                        poll_fn=poll_new_messages,
                        is_video_fn=_is_forwardable_video_msg,
                        enrich_fn=enrich_movie_smart,
                    )
                    if mp_res is not None:
                        return mp_res
                has_eps = any(
                    b for row in self._last_card_msg.buttons for b in row
                    if b.text.strip().isdigit() or "qism" in b.text.lower() or "fasl" in b.text.lower() or "mavsum" in b.text.lower()
                )
                if has_eps:
                    logger.info(f"🔄 '{item.title}' donor botda qismlar/serial sifatida aniqlandi. Serial sifatida yuklanmoqda...")
                    return await self.run_single_series(item=item, target_bot=target_bot)

            if getattr(self, "_last_unreleased_notice", None):
                msg = self._last_unreleased_notice
                self._last_unreleased_notice = None
                item.status = "failed"
                item.error_message = msg
                await QueueManager().update_status_async(item.id, "failed", error_message=msg)
                return False

            err_msg = f"[@{target_bot}] dan video olinmadi"
            _reply = (getattr(self, "_last_donor_reply", "") or "").strip().replace("\n", " ")[:140]
            if _reply:
                err_msg = f"{err_msg} | javob: {_reply}"
            self._last_donor_reply = ""
            logger.warning(f"❌ '{item.title}' bo'yicha @{target_bot} dan video olinmadi.")
            item.status = "failed"
            item.error_message = err_msg
            await QueueManager().update_status_async(item.id, "failed", error_message=err_msg)
            return False

        print(f"  📥 '{item.title}' videosi botdan qabul qilindi. AI va Topic jarayoni...", flush=True)
        return await self._process_pipeline(item=item, video_msg=video_msg, target_bot=target_bot, card_msg=self._last_card_msg)

    async def _get_topic_eps(self, target_chat: Any, thread_id: Optional[int]) -> set[Tuple[int, int]]:
        if not target_chat or not thread_id:
            return set()
        cache = getattr(self, "_topic_eps_cache", None)
        if cache is None:
            cache = {}
            self._topic_eps_cache = cache
        key = (str(target_chat), int(thread_id))
        if key not in cache:
            cache[key] = await scan_topic_existing_episodes(self.client, target_chat, int(thread_id))
        return cache[key]

    async def _guard_cross_source_or_abort(
        self,
        session: Any,
        item: QueueItem,
        series_id: Optional[int],
        incoming_source: str,
        series_obj: Any = None,
    ) -> bool:
        """Return True when cross-source conflict detected and mark queue item needs_review."""
        payload_d = item.payload if isinstance(getattr(item, "payload", None), dict) else {}
        allow_cross = bool(payload_d.get("allow_cross_source"))
        conflict, db_src = await check_series_source_conflict(
            session, series_id, incoming_source, allow_cross_source=allow_cross, series_obj=series_obj
        )
        if not conflict:
            return False
        err = f"cross_source_conflict:db={db_src},incoming={incoming_source}"
        logger.warning(f"🛡️ [MANBA IZOLYATSIYASI] Series ID={series_id} ({db_src}) topikiga '{incoming_source}' aralashishi bloklandi.")
        await QueueManager().update_status_async(item.id, "needs_review", error_message=err)
        return True

    async def _save_and_publish_anime_episode(
        self,
        *,
        item: QueueItem,
        title: str,
        thread_id: Optional[int],
        series_id: int,
        season_id: int,
        target_season_num: Optional[int],
        current_ep: int,
        total_ep_count: int,
        v_msg: Any,
        storage_chat: Any,
        downloaded_in_session: int,
        log_tag: str = "ANITOOB",
        tmdb_meta: Optional[Dict[str, Any]] = None,
        max_existing_episode: Optional[int] = None,
    ) -> str:
        """Validate, save DB episode+translation atomically BEFORE uploading to forum topic."""
        v_fname = getattr(getattr(v_msg, "file", None), "name", None) or ""
        v_cap = getattr(v_msg, "text", None) or getattr(v_msg, "message", None) or ""
        exp_season = target_season_num or 1
        cons_ok, cons_reason = verify_season_episode_consistency(
            btn_season=exp_season,
            btn_episode=current_ep,
            filename=v_fname,
            caption=v_cap,
        )
        if cons_ok:
            fn_anom = detect_text_episode_anomaly(v_fname, v_cap, expected_season=exp_season, expected_episode=current_ep)
            if fn_anom:
                cons_ok, cons_reason = False, fn_anom
        if cons_ok:
            sig_store = getattr(self, "_ep_sig_guard", None)
            if sig_store is None:
                sig_store = {}
                self._ep_sig_guard = sig_store
            run_sigs = sig_store.setdefault((str(title or "").lower(), int(exp_season)), {})
            dup_sig = detect_duplicate_episode_signature(
                run_sigs,
                getattr(getattr(v_msg, "file", None), "size", None),
                extract_message_duration(v_msg),
                current_ep,
            )
            if dup_sig:
                cons_ok, cons_reason = False, dup_sig
        if not cons_ok:
            logger.warning(f"⚠️ [{log_tag}] [4d ZIDDIYAT] S{exp_season}:E{current_ep}: {cons_reason}")
            return "rejected"

        target_chat = AUTO_TOPIC_CHAT_ID or storage_chat
        season_pfx = f"{target_season_num}-Mavsum, " if target_season_num else ""
        ep_caption = f"🎬 <b>{html.escape(title)}</b>\n🔢 <b>{season_pfx}{current_ep}-Qism</b>"

        storage_msg = v_msg
        if storage_chat and str(storage_chat) != str(target_chat):
            storage_msg = await self._upload_video_to_chat(
                video_msg=v_msg, target_chat=storage_chat, reply_to=None, caption=ep_caption
            )
            if not storage_msg:
                logger.warning(f"⚠️ [{log_tag}] {current_ep}-qism Storage kanalga yuklanmadi!")
                return "retry_skip"

        ep_bot_file_id = None
        try:
            from telethon.utils import pack_bot_file_id
            if storage_msg and storage_msg.media:
                ep_bot_file_id = pack_bot_file_id(storage_msg.media)
        except Exception:
            pass

        ep_lang = getattr(item, "voiceover", None) or getattr(item, "language", None) or "O'zbekcha"
        if str(ep_lang).strip().lower() in ("asosiy", "", "none"):
            ep_lang = "O'zbekcha"

        is_valid, defects = final_check("episode", {
            "telegram_file_id": ep_bot_file_id,
            "storage_channel_message_id": storage_msg.id,
            "language": ep_lang,
            "season_number": target_season_num,
            "episode_number": current_ep,
            "duration": extract_message_duration(storage_msg) or extract_message_duration(v_msg),
        })
        if is_valid:
            v_ok, v_err = await verify_autopilot_media_vision(
                client=self.client,
                verifier=self.verifier,
                storage_msg=storage_msg,
                title=title,
                kind="series",
                season_number=target_season_num,
                episode_number=current_ep,
                num_frames=3,
                chunk_size_mb=22,
            )
            if not v_ok:
                if (v_err or "").startswith("vision_unavailable:"):
                    logger.warning(f"⏸️ [{log_tag}] Vision Gate vaqtincha mavjud emas (S{target_season_num}:E{current_ep}): {v_err}")
                    return "vision_unavailable"
                is_valid = False
                defects = [{"code": "vision_content_mismatch", "message": v_err}]
                if self.notify_user:
                    await self._notify(
                        f"🛑 <b>Vision Gate Qism Chalkashligini Fosh Qildi!</b>\n"
                        f"🎬 <b>Serial:</b> {title} (S{target_season_num}:E{current_ep})\n"
                        f"⚠️ <b>Sabab:</b> {v_err}\n🚫 Ushbu qism bazaga kiritilmadi va rad etildi."
                    )

        ep_entity = None
        try:
            async with async_session_factory() as session:
                from sqlalchemy import select as sa_select
                from app.core.admission_gate import check_file_belongs_to_multiple_titles
                from app.infrastructure.db.models import EpisodeTranslationModel

                if is_valid:
                    multi_defect = await check_file_belongs_to_multiple_titles(
                        session=session,
                        telegram_file_id=ep_bot_file_id,
                        storage_channel_message_id=storage_msg.id,
                    )
                    if multi_defect:
                        is_valid = False
                        defects = [multi_defect]

                if not is_valid:
                    await record_rejection(
                        session=session,
                        media_type="episode",
                        source=getattr(item, "source", "scraper"),
                        source_key=f"ep_{series_id}_{current_ep}",
                        title=f"{title} (S{target_season_num or 1}:E{current_ep})",
                        payload={
                            "telegram_file_id": ep_bot_file_id,
                            "storage_channel_message_id": storage_msg.id,
                            "language": ep_lang,
                        },
                        defects=defects,
                        media_id=None,
                    )
                    await session.commit()
                    return "rejected"

                dup_ep_id = (
                    await session.execute(
                        sa_select(EpisodeModel.id)
                        .where(EpisodeModel.season_id == season_id, EpisodeModel.episode_number == current_ep)
                        .limit(1)
                    )
                ).scalar_one_or_none()
                if dup_ep_id:
                    tr_exists = (
                        await session.execute(
                            sa_select(EpisodeTranslationModel.id)
                            .where(EpisodeTranslationModel.episode_id == dup_ep_id)
                            .limit(1)
                        )
                    ).scalar_one_or_none()
                    if tr_exists:
                        logger.info(f"⏭ [{log_tag}] {current_ep}-qism bazada allaqachon bor, topic'ga yuklanmadi.")
                        return "already_exists"
                    ep_entity = await session.get(EpisodeModel, dup_ep_id)

                series_repo = SeriesRepository(session)
                series_service = SeriesService(repository=series_repo, telegram_api=telegram_client)
                if not ep_entity:
                    ep_entity = await series_service.create_episode(
                        EpisodeCreate(season_id=season_id, episode_number=current_ep, title=f"{current_ep}-qism")
                    )
                await series_repo.add_episode_translation(
                    episode_id=ep_entity.id,
                    language=ep_lang,
                    telegram_file_id=ep_bot_file_id,
                    storage_channel_message_id=storage_msg.id,
                )
                s_obj = await session.get(SeriesModel, series_id)
                if s_obj:
                    if s_obj.publish_status == "pending":
                        await promote_to_published(
                            session,
                            s_obj,
                            source=getattr(item, "source", "scraper"),
                            source_key=str(getattr(item, "source_id", series_id)),
                        )
                    s_obj.updated_at = datetime.utcnow()
                await session.commit()

                try:
                    from app.api.v1.series_subscriptions import broadcast_new_episode_notification
                    await broadcast_new_episode_notification(
                        db=session,
                        series_id=series_id,
                        season_number=target_season_num,
                        episode_number=current_ep,
                        display_code=getattr(ep_entity, "code", None) or ep_entity.display_code,
                    )
                except Exception as sub_err:
                    logger.warning(f"Error broadcasting episode notification: {sub_err}")
                await maybe_enqueue_channel_announcement(
                    session,
                    media_type="series",
                    media_id=series_id,
                    season_number=target_season_num or 1,
                    episode_number=current_ep,
                    episode_code=getattr(ep_entity, "short_code", None) or getattr(ep_entity, "code", None),
                    max_existing_episode=max_existing_episode,
                    tmdb_meta=tmdb_meta,
                )
                await session.commit()
        except Exception as db_err:
            logger.warning(f"⚠️ [{log_tag}] {current_ep}-qism DB saqlashda xatolik (topic'ga yuklanmadi): {db_err}")
            return "error"

        topic_eps = await self._get_topic_eps(target_chat, thread_id)
        topic_key = (int(target_season_num or 1), int(current_ep))
        topic_msg = None
        if topic_key in topic_eps:
            logger.info(f"⏭ [{log_tag}] {topic_key[0]}-Mavsum {current_ep}-qism topikda allaqachon mavjud, qayta yuklanmadi.")
        else:
            if thread_id and would_break_topic_order(topic_eps, topic_key[0], topic_key[1]):
                rebuild_map = getattr(self, "_topic_needs_rebuild", None)
                if rebuild_map is None:
                    rebuild_map = {}
                    self._topic_needs_rebuild = rebuild_map
                rebuild_map[int(series_id)] = True
            topic_msg = await self._upload_video_to_chat(
                video_msg=storage_msg, target_chat=target_chat, reply_to=thread_id, caption=ep_caption
            )
            if topic_msg:
                topic_eps.add(topic_key)
        print(f"  ✅ [{log_tag}] {current_ep}-qism saqlandi!", flush=True)
        ep_code_val = getattr(ep_entity, "code", None) or ep_entity.display_code
        season_pfx_conf = f"{target_season_num}-mavsum " if target_season_num else ""
        confirm_text = (
            f"🎬 <b>{html.escape(title)}</b> 🔢 <b>{season_pfx}{current_ep}-Qism</b>\n"
            f"✅ <b>{season_pfx_conf}{current_ep}-qism</b> saqlandi va indekslandi.\n"
            f"🔑 Qism kodi: <code>{ep_code_val}</code>\n"
            f"📺 Serial kodi: <code>s_{series_id}</code>"
        )
        if topic_msg:
            try:
                await self.client.send_message(
                    target_chat, message=confirm_text, reply_to=topic_msg.id, parse_mode="html"
                )
            except Exception as conf_err:
                logger.warning(f"Tasdiqlash xabari yuborilmadi: {conf_err}")
        if log_tag == "ANITOOB":
            await self._notify(
                f"✅ <b>[Qism saqlandi]</b> {html.escape(title)}\n"
                f"📌 <b>{season_pfx_conf}{current_ep}-qism</b> saqlandi va indekslandi.\n"
                f"🔑 Qism kodi: <code>{ep_code_val}</code>\n"
                f"📺 Serial kodi: <code>s_{series_id}</code>\n"
                f"📊 Progress: {downloaded_in_session + 1}/{total_ep_count}"
            )
        return "saved"

    async def _finalize_anime_series_status(
        self,
        *,
        item: QueueItem,
        thread_id: Optional[int],
        series_id: Optional[int],
        source: Any,
        existing_series_id: Optional[int],
        downloaded_in_session: int,
        new_uploaded_in_session: int,
        failed_ep_count: int,
        existing_episodes_set: set[int],
        total_ep_count: int,
        max_episodes: Optional[int],
        log_tag: str = "ANITOOB",
    ) -> tuple[bool, str]:
        """Clear cache and persist terminal QueueManager status so series never stays stuck in_progress."""
        try:
            await delete_cache_pattern("cache:series:*")
            await delete_cache_pattern("cache:episode:*")
        except Exception:
            pass

        if downloaded_in_session == 0:
            logger.warning(f"⚠️ [{log_tag}] Hech qanday qism yuklanmadi (0/{total_ep_count}). Topic va baza tozalanmoqda...")
            if thread_id and AUTO_TOPIC_CHAT_ID and not existing_series_id:
                await self._delete_topic_safe(AUTO_TOPIC_CHAT_ID, thread_id)
            async with async_session_factory() as del_sess:
                if series_id and not existing_series_id:
                    s_to_del = await del_sess.get(SeriesModel, series_id)
                    if s_to_del:
                        await del_sess.delete(s_to_del)
                if source and getattr(source, "id", None) and not existing_series_id:
                    src_to_del = await del_sess.get(SourceModel, source.id)
                    if src_to_del:
                        await del_sess.delete(src_to_del)
                await del_sess.commit()
            await QueueManager().update_status_async(item.id, "failed", error_message="Hech qanday qism yuklanmadi (0 qism)")
            return False, "failed"

        if max_episodes and new_uploaded_in_session > 0 and len(existing_episodes_set) < total_ep_count:
            final_status = "queued"
        elif new_uploaded_in_session == 0 and failed_ep_count > 0:
            final_status = "failed"
        elif new_uploaded_in_session == 0:
            final_status = "already_exists"
        else:
            final_status = "published"

        if new_uploaded_in_session > 0 and series_id:
            rebuild_map = getattr(self, "_topic_needs_rebuild", None) or {}
            if rebuild_map.pop(int(series_id), False) and AUTO_TOPIC_CHAT_ID and STORAGE_CHANNEL_ID:
                await rebuild_series_topic_in_order(
                    self, int(series_id), storage_chat=STORAGE_CHANNEL_ID, target_chat=AUTO_TOPIC_CHAT_ID
                )

        await QueueManager().update_status_async(
            item.id,
            final_status,
            downloaded_episodes=downloaded_in_session,
            episodes_count=total_ep_count,
            error_message="Yangi qism saqlanmadi (rad etildi/xatolik)" if final_status == "failed" else None,
        )
        print(f"🎉 [{log_tag}] Serial yakunlandi! Jami {downloaded_in_session} ta qism (Status: {final_status}).", flush=True)
        return (final_status != "failed"), final_status

    async def run_animeelar_anime(self, item: QueueItem, max_episodes: Optional[int] = None) -> bool:
        """
        Animeelar (@Animeelar_Bot) animesi bo'yicha to'liq moderator sikli:
        @Animeelar_Bot orqali anime va ko'p qismli seriallarni yuklash,
        Topic ochish, Storage kanalga saqlash va websayt bazasiga ulash.
        """
        target_bot = "Animeelar_Bot"
        logger.info("\n" + "="*55)
        logger.info(f"🎌 ANIMEELAR MODERATOR SIKLI: '{item.title}' | BOT: @{target_bot}")
        logger.info("="*55)
        print(f"\n🚀 [ANIMEELAR] '{item.title}' yuklash boshlanmoqda...", flush=True)

        # 1. Kodni aniqlash
        code = item.id.replace("animeelar_", "").strip() if item.id.startswith("animeelar_") else ""
        if not code and item.url and "start=" in item.url:
            code = item.url.split("start=")[-1].strip()
        if not code:
            num_match = re.search(r'\d+', item.id)
            code = num_match.group(0) if num_match else ""

        if not code:
            clean_q = item.title.split('/')[0].strip()
            clean_q = re.sub(r'\(.*?\)', '', clean_q).strip()
            logger.info(f"Kod yo'q, [@{target_bot}] dan nom bo'yicha qidirilmoqda: '{clean_q}'...")
            sent_s = await self.client.send_message(target_bot, clean_q)
            res_s = await poll_new_messages(self.client, target_bot, sent_s.id, timeout=6.0)
            for sm in res_s:
                if sm.buttons:
                    for row in sm.buttons:
                        for b in row:
                            if b.data and b.data.startswith(b"loadAnime="):
                                code = b.data.decode("utf-8").split("=")[-1].strip()
                                break
                        if code:
                            break
                if code:
                    break

        if not code:
            logger.error(f"❌ [@{target_bot}] '{item.title}' uchun kod topilmadi.")
            QueueManager().update_status(item.id, "failed", error_message="Anime kodi topilmadi")
            return False

        # 2. @Animeelar_Bot ga /start {code} yuborish
        req_cmd = f"/start {code}"
        logger.info(f"[@{target_bot}] botiga so'rov: '{req_cmd}'...")
        sent = await self.client.send_message(target_bot, req_cmd)

        card_msgs = await poll_new_messages(
            self.client,
            target_bot,
            sent.id,
            timeout=10.0,
            interval=0.35,
            condition=lambda msgs: any(m.buttons for m in msgs)
        )
        if not card_msgs:
            logger.error(f"❌ [@{target_bot}] Bot javob bermadi yoki kartada tugmalar yo'q.")
            QueueManager().update_status(item.id, "failed", error_message="Bot javob bermadi")
            return False

        card_msg = card_msgs[0]
        unlocked = await self.handle_sponsor_lock(target_bot, card_msg)
        if unlocked:
            card_msg = unlocked
        card_text = card_msg.text or ""

        if "Nomi:" not in card_text:
            logger.warning(f"❌ [@{target_bot}] Kod #{code} bo'yicha anime topilmadi.")
            print(f"❌ [ANIMEELAR] Kod #{code} bo'yicha anime topilmadi.", flush=True)
            QueueManager().update_status(item.id, "failed", error_message=f"Kod #{code} topilmadi")
            return False

        # 3. Kartadan metadata ajratib olish
        raw_title = item.title
        m_t = re.search(r'🎬?\s*Nomi:\s*([^\n\r]+)', card_text)
        if m_t:
            raw_title = m_t.group(1).strip()

        ep_count = 1
        m_ep = re.search(r'🎥?\s*Qismi:\s*(\d+)', card_text)
        if m_ep:
            ep_count = int(m_ep.group(1))

        year = item.year
        m_y = re.search(r'📆?\s*Yili:\s*(\d{4})', card_text)
        if m_y:
            year = int(m_y.group(1))

        genres_text = ""
        m_g = re.search(r'🎞?\s*Janri:\s*([^\n\r]+)', card_text)
        if m_g:
            genres_text = m_g.group(1).strip()

        # 4. Dublikat tekshiruvi
        dup_check = await self.dup_checker.check(
            title=raw_title,
            year=year,
            original_title=item.original_title,
            media_type="movie" if ep_count == 1 else "series",
            episodes_count=ep_count
        )
        existing_series_id = None
        if (dup_check.is_duplicate or getattr(dup_check, "is_incomplete", False)) and dup_check.matched_type == "series":
            existing_series_id = dup_check.matched_id

        if dup_check.is_duplicate:
            if dup_check.matched_type == "movie":
                logger.info(f"ℹ️ Anime film bazada allaqachon mavjud: ID={dup_check.matched_id} ('{dup_check.matched_title}'). O'tkazib yuborildi.")
                print(f"ℹ️ [ANIMEELAR] '{raw_title}' bazada film sifatida allaqachon mavjud, o'tkazib yuborildi.", flush=True)
                QueueManager().update_status(item.id, "already_exists")
                return True
            elif dup_check.matched_type == "series" and not getattr(dup_check, "is_incomplete", False):
                logger.info(f"ℹ️ Anime serial bazada to'liq mavjud: ID={dup_check.matched_id} ('{dup_check.matched_title}'). O'tkazib yuborildi.")
                print(f"ℹ️ [ANIMEELAR] '{raw_title}' bazada to'liq serial sifatida allaqachon mavjud, o'tkazib yuborildi.", flush=True)
                QueueManager().update_status(item.id, "already_exists")
                return True

        # 5. Metadata boyitish (AI + TMDB)
        meta = await enrich_movie_smart(
            raw_title=raw_title,
            year=year,
            original_title=item.original_title,
            source_poster=item.poster_url,
            caption=card_text,
            media_type="movie" if ep_count == 1 else "series",
            source="animeelar",
            tmdb_id=getattr(item, "tmdb_id", None)
        )
        title = meta.get("title") or raw_title
        year = meta.get("release_year") or meta.get("year") or year
        target_chat = AUTO_TOPIC_CHAT_ID or STORAGE_CHANNEL_ID
        storage_chat = STORAGE_CHANNEL_ID
        is_single_movie = _infer_anime_is_single_movie(meta, ep_count, title)

        # 5b. Qayta dublikat tekshiruvi (boyitilgandan so'ng aniqlangan toza nom va TMDb ID bo'yicha)
        target_tmdb_id = meta.get("tmdb_id") or getattr(item, "tmdb_id", None)
        target_season_num = (
            (item.payload.get("season_number") if isinstance(getattr(item, "payload", None), dict) else None)
            or extract_season_number_from_text(item.title)
            or extract_season_number_from_text(raw_title)
            or extract_season_number_from_text(card_text)
            or 1
        )

        if target_tmdb_id and not is_single_movie:
            try:
                from sqlalchemy import select as sa_select
                from sqlalchemy.orm import selectinload as sa_selectinload
                t_id_int = int(target_tmdb_id)
                async with async_session_factory() as session:
                    res_s = await session.execute(
                        sa_select(SeriesModel.id, SeriesModel.title).where(SeriesModel.tmdb_id == t_id_int)
                    )
                    s_row = res_s.first()
                    if s_row:
                        existing_series_id = s_row[0]
                        logger.info(f"🔗 [ANITOOB] Mavjud serial TMDb ID ({t_id_int}) orqali topildi: ID={existing_series_id} ('{s_row[1]}')")
            except Exception as e:
                logger.warning(f"DB Series TMDb lookup error: {e}")

        # Agar serial bazada mavjud bo'lsa, ayni shu fasl to'liq yuklanganligini tekshirish:
        if existing_series_id and not is_single_movie:
            try:
                from sqlalchemy import select as sa_select
                from sqlalchemy.orm import selectinload as sa_selectinload
                async with async_session_factory() as s_sess:
                    s_res = await s_sess.execute(
                        sa_select(SeasonModel).options(sa_selectinload(SeasonModel.episodes)).where(
                            SeasonModel.series_id == existing_series_id,
                            SeasonModel.season_number == target_season_num
                        )
                    )
                    existing_season = s_res.scalar_one_or_none()
                    if existing_season and len(existing_season.episodes) >= ep_count and ep_count > 0:
                        logger.info(f"ℹ️ [ANITOOB] Serial {target_season_num}-mavsumi allaqachon to'liq mavjud ({len(existing_season.episodes)}/{ep_count} qism). O'tkazib yuborildi.")
                        print(f"ℹ️ [ANITOOB] '{title}' (S{target_season_num}) bazada to'liq mavjud, o'tkazib yuborildi.", flush=True)
                        await self._notify(
                            f"⏩ <b>[Mavjud]</b> {html.escape(title)}\n"
                            f"ℹ️ {target_season_num}-mavsum bazada allaqachon to'liq mavjud ({len(existing_season.episodes)}/{ep_count} qism)."
                        )
                        QueueManager().update_status(item.id, "already_exists", downloaded_episodes=len(existing_season.episodes), episodes_count=ep_count)
                        return True
            except Exception as sea_chk_err:
                logger.warning(f"Fasl mavjudligini tekshirishda xatolik: {sea_chk_err}")

        sec_dup = await self.dup_checker.check(
            title=title,
            year=year,
            original_title=meta.get("original_title"),
            media_type="movie" if is_single_movie else "series",
            tmdb_id=meta.get("tmdb_id"),
            episodes_count=ep_count,
        )
        if sec_dup.matched_type == "series" and not is_single_movie:
            if not existing_series_id and sec_dup.matched_id:
                existing_series_id = sec_dup.matched_id
                async with async_session_factory() as s_sess2:
                    if await self._guard_cross_source_or_abort(s_sess2, item, existing_series_id, getattr(item, "source", "anitoob") or "anitoob"):
                        return False
                logger.info(f"🔄 [ANITOOB] Serial bazada mavjud (ID: {existing_series_id}). Fasl/qismlar qo'shiladi...")
        elif sec_dup.is_duplicate and is_single_movie and sec_dup.matched_type == "movie":
            logger.info(f"ℹ️ [ANITOOB] Film TMDb ID ({meta.get('tmdb_id')}) orqali bazada allaqachon mavjud: ID={sec_dup.matched_id} ('{sec_dup.matched_title}'). O'tkazib yuborildi.")
            print(f"ℹ️ [ANITOOB] '{title}' bazada film sifatida allaqachon mavjud (TMDb: {meta.get('tmdb_id')}), o'tkazib yuborildi.", flush=True)
            QueueManager().update_status(item.id, "already_exists")
            return True

        # 6. YUKLAB OLISH tugmasini topish
        download_btn_coords = None
        for r_idx, row in enumerate(card_msg.buttons or []):
            for c_idx, btn in enumerate(row):
                if btn.data and btn.data.startswith(b"yuklanolish="):
                    download_btn_coords = (r_idx, c_idx)
                    break
                elif "yuklab olish" in btn.text.lower():
                    download_btn_coords = (r_idx, c_idx)
                    break
            if download_btn_coords:
                break

        if not download_btn_coords:
            logger.error(f"❌ [@{target_bot}] 'YUKLAB OLISH' tugmasi topilmadi.")
            QueueManager().update_status(item.id, "failed", error_message="Yuklab olish tugmasi topilmadi")
            return False

        logger.info(f"[@{target_bot}] 'YUKLAB OLISH' tugmasi bosilmoqda...")
        await self.safe_click(card_msg, download_btn_coords[0], download_btn_coords[1])
        await asyncio.sleep(2.0)
        upd = await self.client.get_messages(target_bot, ids=card_msg.id)
        if upd and upd.buttons:
            card_msg = upd

        # 1-qism tugmasini bosib videoni olish
        ep1_btn_coords = None
        for r_i, r_row in enumerate(card_msg.buttons or []):
            for c_i, b in enumerate(r_row):
                b_txt = b.text.strip()
                b_data = getattr(b, "data", b"") or b""
                if b_txt == "1" or b_txt == "[💽] - 1" or (b_data and b"=1=" in b_data.lower()):
                    ep1_btn_coords = (r_i, c_i)
                    break
            if ep1_btn_coords:
                break

        if ep1_btn_coords:
            logger.info(f"[@{target_bot}] 1-qism tugmasi bosilmoqda...")
            await self.safe_click(card_msg, ep1_btn_coords[0], ep1_btn_coords[1])
            await asyncio.sleep(2.0)

        ep1_msgs = await poll_new_messages(
            self.client,
            target_bot,
            card_msg.id,
            timeout=10.0,
            interval=0.35,
            condition=lambda msgs: any(m.media and getattr(m.media, "document", None) for m in msgs)
        )
        if not ep1_msgs:
            recent = await self.client.get_messages(target_bot, limit=5)
            ep1_msgs = [m for m in recent if m.media and getattr(m.media, "document", None)]

        if not ep1_msgs:
            logger.error(f"❌ [@{target_bot}] Video xabari kelmadi.")
            QueueManager().update_status(item.id, "failed", error_message="Video xabari kelmadi")
            return False

        current_video_msg = ep1_msgs[0]
        is_single_movie = _infer_anime_is_single_movie(meta, ep_count, title)

        # ==========================================
        # A) KINO SIKLI (1 qism)
        # ==========================================
        if is_single_movie:
            print(f"🎬 [ANIMEELAR] '{title}' film sifatida yuklanmoqda...", flush=True)

            thread_id = None
            if AUTO_TOPIC_CHAT_ID:
                topic_title = f"🎬 {title[:100]}" + (f" ({year})" if year else "")
                thread_id = await self._create_topic(chat_id=AUTO_TOPIC_CHAT_ID, title=topic_title)

            if thread_id and AUTO_TOPIC_CHAT_ID:
                rating_str = f"⭐ <b>Reyting:</b> {meta.get('imdb_rating') or meta.get('tmdb_rating') or '7.0'}/10\n" if (meta.get('imdb_rating') or meta.get('tmdb_rating')) else ""
                director_str = f"🎬 <b>Rejissyor:</b> {html.escape(meta['director'])}\n" if meta.get("director") else ""
                cast_str = f"👥 <b>Aktyorlar:</b> {html.escape(meta['cast'][:120])}...\n" if meta.get("cast") else ""
                year_str = f" ({year})" if year else ""
                caption_text = (
                    f"🎬 <b>{html.escape(title)}</b> (Anime Film){year_str}\n"
                    f"🎭 <b>Janr:</b> {html.escape(meta.get('genres') or genres_text or 'Anime')}\n"
                    f"{rating_str}{director_str}{cast_str}"
                    f"\n📝 <b>Tavsif:</b>\n<i>{html.escape(meta.get('description') or '')}</i>\n\n"
                    f"⬇️ <i>Film yuklanmoqda...</i>"
                )
                poster_to_send = meta.get("poster_url") or item.poster_url
                if poster_to_send:
                    try:
                        await self.client.send_file(AUTO_TOPIC_CHAT_ID, file=poster_to_send, caption=caption_text, reply_to=thread_id, parse_mode="html")
                    except Exception:
                        await self.client.send_message(AUTO_TOPIC_CHAT_ID, message=caption_text, reply_to=thread_id, parse_mode="html")

            caption_video = (
                f"🎬 <b>{html.escape(title)}</b>" + (f" ({year})" if year else "") + "\n"
                f"🎭 <b>Janr:</b> {html.escape(meta.get('genres') or genres_text or 'Anime')}\n"
                f"⭐ <b>Reyting:</b> {meta.get('imdb_rating') or meta.get('tmdb_rating') or '7.0'}/10\n"
                f"🇺🇿 <b>Tili:</b> O'zbek tilida\n\n"
                f"🍿 @{os.getenv('BOT_USERNAME', 'kinochi_mvp_bot').lstrip('@')} orqali yuklandi."
            )
            topic_video_msg = await self._upload_video_to_chat(
                video_msg=current_video_msg,
                target_chat=target_chat,
                reply_to=thread_id,
                caption=caption_video
            )
            storage_msg = topic_video_msg or current_video_msg
            if storage_chat and str(storage_chat) != str(target_chat):
                s_msg = await self._upload_video_to_chat(
                    video_msg=topic_video_msg or current_video_msg,
                    target_chat=storage_chat,
                    reply_to=None,
                    caption=caption_video
                )
                if s_msg:
                    storage_msg = s_msg

            bot_file_id = None
            try:
                from telethon.utils import pack_bot_file_id
                if storage_msg and storage_msg.media:
                    bot_file_id = pack_bot_file_id(storage_msg.media)
            except Exception:
                pass

            async with async_session_factory() as session:
                pre_ok = await self._validate_and_pre_check(
                    session=session,
                    kind="movie",
                    title=title,
                    meta=meta,
                    item=item
                )
                if not pre_ok:
                    await delete_storage_message_safe(self.client, storage_chat, getattr(storage_msg, "id", None))
                    return False

                f_ok, fin_payload = await self._validate_movie_final_check_before_create(
                    session=session,
                    item=item,
                    title=title,
                    bot_file_id=bot_file_id,
                    storage_msg=storage_msg,
                    current_video_msg=current_video_msg,
                    storage_chat=storage_chat,
                    runtime_min=meta.get("runtime"),
                    default_source="animeelar",
                )
                if not f_ok:
                    await session.commit()
                    return False

                repo = MovieRepositoryImpl(session)
                service = MovieService(repo)
                created_movie = await service.create_movie(
                    title=title,
                    original_title=meta.get("original_title") or item.original_title,
                    title_ru=meta.get("title_ru"),
                    title_en=meta.get("title_en"),
                    search_aliases=meta.get("search_aliases"),
                    description=meta.get("description"),
                    imdb_rating=meta.get("imdb_rating"),
                    tmdb_rating=meta.get("tmdb_rating"),
                    tmdb_id=meta.get("tmdb_id"),
                    genres=meta.get("genres") or genres_text or "Anime",
                    cast=meta.get("cast"),
                    director=meta.get("director"),
                    release_year=year,
                    runtime=meta.get("runtime"),
                    poster_url=meta.get("poster_url") or item.poster_url,
                    trailer_url=meta.get("trailer_url"),
                    category_ids=[2] + [c for c in (meta.get("category_ids") or []) if c != 2],
                    page_ids=[1],
                    source_chat_id=int(AUTO_TOPIC_CHAT_ID) if AUTO_TOPIC_CHAT_ID else None,
                    source_topic_id=int(thread_id) if thread_id else None,
                    source_type=getattr(item, "source", "anitoob"),
                    is_18_plus=bool(meta.get("is_18_plus", False))
                )
                movie_id = created_movie.id
                await service.link_movie_video_from_message(
                    movie_id=movie_id,
                    message_id=storage_msg.id,
                    language="O'zbekcha",
                    telegram_file_id=bot_file_id
                )
                m_db_obj = await session.get(MovieModel, movie_id)
                if m_db_obj:
                    await promote_to_published(
                        session,
                        m_db_obj,
                        source=getattr(item, 'source', 'animeelar'),
                        source_key=str(getattr(item, 'code', None) or getattr(item, 'url', None) or title)
                    )
                await maybe_enqueue_smm_for_movie(session, movie_id=movie_id, movie_code=str(created_movie.code), title=title)
                await maybe_enqueue_channel_announcement(session, media_type="movie", media_id=movie_id)
                await session.commit()

            if f_ok:
                await localize_media_poster_safe(
                    "movie",
                    movie_id,
                    tmdb_id=meta.get("tmdb_id"),
                    poster_url=getattr(m_db_obj, "poster_url", None) if m_db_obj else meta.get("poster_url"),
                )

            try:
                await delete_cache_pattern("cache:movies:*")
            except Exception:
                pass

            QueueManager().update_status(item.id, "published")
            print(f"✅ [ANIMEELAR] Film muvaffaqiyatli saqlandi va websaytga ulandi! (ID: {movie_id})", flush=True)

            # Topic ichiga tasdiqlash xabari
            confirm_text = (
                f"✅ <b>Kino videosi saqlandi va indekslandi.</b>\n"
                f"🔑 Kod: <code>{created_movie.code}</code>\n"
                f"🌐 Websaytda onlayn tomosha qilishga tayyor!"
            )
            try:
                reply_target = topic_video_msg.id if topic_video_msg else thread_id
                await self.client.send_message(
                    target_chat,
                    message=confirm_text,
                    reply_to=reply_target,
                    parse_mode="html"
                )
            except Exception:
                pass

            return True

        # ==========================================
        # B) KO'P QISMLI SERIAL SIKLI
        # ==========================================
        logger.info(f"📺 '{title}' serial sifatida yuklanmoqda ({ep_count} qism)...")
        print(f"📺 [ANIMEELAR] '{title}' serial sifatida yuklanmoqda ({ep_count} qism)...", flush=True)

        series_id = None
        season_id = None
        thread_id = None
        existing_episodes_set = set()
        target_season_num = (
            (item.payload.get("season_number") if isinstance(getattr(item, "payload", None), dict) else None)
            or extract_season_number_from_text(item.title)
            or extract_season_number_from_text(raw_title)
            or extract_season_number_from_text(card_text)
            or 1
        )

        if existing_series_id:
            series_id = existing_series_id
            async with async_session_factory() as session:
                if await self._guard_cross_source_or_abort(session, item, series_id, getattr(item, "source", "animeelar") or "animeelar"):
                    return False
                series_repo = SeriesRepository(session)
                series_service = SeriesService(repository=series_repo, telegram_api=telegram_client)
                s_obj = await series_service.get_series_by_id(series_id)
                if s_obj:
                    title = s_obj.title
                    target_season = next((s for s in s_obj.seasons if s.season_number == target_season_num), None)
                    if not target_season:
                        created_sea = await series_service.create_season(SeasonCreate(
                            series_id=series_id,
                            season_number=target_season_num,
                            title=f"{target_season_num}-fasl"
                        ))
                        season_id = created_sea.id
                        existing_episodes_set = set()
                        await session.commit()
                        logger.info(f"🆕 [ANIMEELAR] Serialga yangi fasl yaratildi: S{target_season_num} (ID: {series_id})")
                    else:
                        season_id = target_season.id
                        existing_eps = await series_repo.get_episodes_by_season(season_id)
                        existing_episodes_set = {
                            ep.episode_number
                            for ep in existing_eps
                            if not hasattr(ep, "translations") or ep.translations
                        }
                        logger.info(f"🔄 Mavjud serial qayta tiklandi: ID={series_id}, S{target_season_num} qismlar: {sorted(list(existing_episodes_set))}")
                    if s_obj.source_id:
                        src_obj = await session.get(SourceModel, s_obj.source_id)
                        if src_obj and src_obj.topic_id:
                            thread_id = int(src_obj.topic_id)
                    if meta.get("is_18_plus") and not s_obj.is_18_plus:
                        db_s = await series_repo.get_series_by_id(series_id)
                        if db_s:
                            db_s.is_18_plus = True
                            cat_18 = next((c for c in db_s.categories if c.name == "18+" or c.slug == "18-plus"), None)
                            if not cat_18:
                                c18_res = await session.execute(select(CategoryModel).where(CategoryModel.id == 33))
                                c18_model = c18_res.scalar_one_or_none()
                                if c18_model and c18_model not in db_s.categories:
                                    db_s.categories.append(c18_model)
                            await session.commit()
                            logger.info(f"🔞 [ANIMEELAR] Mavjud serial 18+ sifatida belgilandi: '{title}' (ID: {series_id})")

            if not thread_id and AUTO_TOPIC_CHAT_ID:
                topic_title = f"📺 {title[:95]}" + (f" ({year})" if year else "")
                thread_id = await self._create_topic(chat_id=AUTO_TOPIC_CHAT_ID, title=topic_title)
                if thread_id:
                    async with async_session_factory() as session:
                        db_s = await session.get(SeriesModel, series_id)
                        if db_s:
                            if db_s.source_id:
                                src_obj = await session.get(SourceModel, db_s.source_id)
                                if src_obj:
                                    src_obj.topic_id = int(thread_id)
                            else:
                                new_src = SourceModel(
                                    name=title,
                                    type="superguruh",
                                    chat_id=int(AUTO_TOPIC_CHAT_ID),
                                    topic_id=int(thread_id)
                                )
                                session.add(new_src)
                                await session.flush()
                                db_s.source_id = new_src.id
                            await session.commit()
                    welcome_text = (
                        f"📺 <b>{html.escape(title)}</b> (Anime Serial)" + (f" ({year})" if year else "") + "\n"
                        f"🎭 <b>Janr:</b> {html.escape(meta.get('genres') or genres_text or 'Anime')}\n"
                        f"🔢 <b>Jami qismlar:</b> {ep_count} ta\n\n"
                        f"📝 <b>Tavsif:</b>\n<i>{html.escape(meta.get('description') or '')}</i>\n\n"
                        f"⬇️ <i>Qismlar yuklanmoqda...</i>"
                    )
                    poster_to_send = meta.get("poster_url") or item.poster_url
                    if poster_to_send:
                        try:
                            await self.client.send_file(AUTO_TOPIC_CHAT_ID, file=poster_to_send, caption=welcome_text, reply_to=thread_id, parse_mode="html")
                        except Exception:
                            await self.client.send_message(AUTO_TOPIC_CHAT_ID, message=welcome_text, reply_to=thread_id, parse_mode="html")

            if thread_id and target_season_num and target_season_num > 1 and len(existing_episodes_set) == 0:
                try:
                    season_banner = (
                        f"━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"🌟 <b>{target_season_num}-MAVSUM BOSHLANDI</b> 🌟\n"
                        f"🎬 <b>{html.escape(title)}</b>\n"
                        f"🔢 <b>Jami qismlar:</b> {ep_count} ta\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━"
                    )
                    await self.client.send_message(AUTO_TOPIC_CHAT_ID, message=season_banner, reply_to=thread_id, parse_mode="html")
                except Exception as banner_err:
                    logger.warning(f"Season banner yuborishda xatolik: {banner_err}")
        else:
            if AUTO_TOPIC_CHAT_ID:
                topic_title = f"📺 {title[:95]}" + (f" ({year})" if year else "")
                thread_id = await self._create_topic(chat_id=AUTO_TOPIC_CHAT_ID, title=topic_title)

            if thread_id and AUTO_TOPIC_CHAT_ID:
                welcome_text = (
                    f"📺 <b>{html.escape(title)}</b> (Anime Serial)" + (f" ({year})" if year else "") + "\n"
                    f"🎭 <b>Janr:</b> {html.escape(meta.get('genres') or genres_text or 'Anime')}\n"
                    f"🔢 <b>Jami qismlar:</b> {ep_count} ta\n\n"
                    f"📝 <b>Tavsif:</b>\n<i>{html.escape(meta.get('description') or '')}</i>\n\n"
                    f"⬇️ <i>Qismlar yuklanmoqda...</i>"
                )
                poster_to_send = meta.get("poster_url") or item.poster_url
                if poster_to_send:
                    try:
                        await self.client.send_file(AUTO_TOPIC_CHAT_ID, file=poster_to_send, caption=welcome_text, reply_to=thread_id, parse_mode="html")
                    except Exception:
                        await self.client.send_message(AUTO_TOPIC_CHAT_ID, message=welcome_text, reply_to=thread_id, parse_mode="html")

            async with async_session_factory() as session:
                series_repo = SeriesRepository(session)
                series_service = SeriesService(repository=series_repo, telegram_api=telegram_client)

                source = None
                if AUTO_TOPIC_CHAT_ID:
                    source = SourceModel(
                        name=title,
                        type="superguruh",
                        chat_id=int(AUTO_TOPIC_CHAT_ID) if (isinstance(AUTO_TOPIC_CHAT_ID, int) or (isinstance(AUTO_TOPIC_CHAT_ID, str) and AUTO_TOPIC_CHAT_ID.lstrip('-').isdigit())) else 0,
                        topic_id=int(thread_id) if thread_id else None
                    )
                    session.add(source)
                    await session.flush()

                anime_cat_ids = list(meta.get("category_ids") or [])
                if 2 not in anime_cat_ids:
                    anime_cat_ids.append(2)

                series_data = SeriesCreate(
                    title=title,
                    original_title=meta.get("original_title") or item.original_title,
                    title_ru=meta.get("title_ru"),
                    title_en=meta.get("title_en"),
                    search_aliases=meta.get("search_aliases"),
                    description=meta.get("description"),
                    poster_url=meta.get("poster_url") or item.poster_url,
                    trailer_url=meta.get("trailer_url"),
                    imdb_rating=meta.get("imdb_rating"),
                    tmdb_id=meta.get("tmdb_id"),
                    release_year=year,
                    director=meta.get("director"),
                    cast=meta.get("cast"),
                    category_ids=anime_cat_ids,
                    page_ids=[1],
                    source_id=source.id if source else None,
                    source_type="animeelar",
                    status=resolve_series_status_from_meta(meta),
                    publish_status="published",
                    is_18_plus=bool(meta.get("is_18_plus", False))
                )
                pre_ok = await self._validate_and_pre_check(
                    session=session,
                    kind="series",
                    title=title,
                    meta=meta,
                    item=item
                )
                if not pre_ok:
                    if thread_id and AUTO_TOPIC_CHAT_ID:
                        await self._delete_topic_safe(AUTO_TOPIC_CHAT_ID, thread_id)
                    if source and source.id:
                        await session.delete(source)
                        await session.commit()
                    return False

                created_series = await series_service.create_series(series_data)
                series_id = created_series.id

                created_season = await series_service.create_season(SeasonCreate(
                    series_id=series_id,
                    season_number=target_season_num,
                    title=f"{target_season_num}-fasl"
                ))
                season_id = created_season.id
                await session.commit()

        total_ep_count = ep_count
        downloaded_in_session = len(existing_episodes_set)
        new_uploaded_in_session = 0
        failed_ep_count = 0
        current_ep = 1

        latest_btn_msg = current_video_msg

        while current_ep <= total_ep_count:
            if max_episodes and downloaded_in_session >= max_episodes:
                logger.info(f"🛑 Belgilangan limitga ({max_episodes}) yetildi.")
                break

            if current_ep in existing_episodes_set:
                logger.info(f"⏩ {current_ep}-qism bazada allaqachon mavjud, o'tkazib yuborildi.")
                current_ep += 1
                continue

            print(f"  🎬 [ANIMEELAR] {current_ep}-qism yuklanmoqda...", flush=True)

            v_msg = None
            ep_match = re.search(r'(\d+)\s*[-_]?\s*qism', (latest_btn_msg.text or "") if latest_btn_msg else "", re.IGNORECASE)
            detected_ep = int(ep_match.group(1)) if ep_match else None
            
            if detected_ep == current_ep and latest_btn_msg and is_video_message(latest_btn_msg):
                v_msg = latest_btn_msg
            else:
                target_btn_coords = None
                
                for attempt in range(5):
                    if not latest_btn_msg or not latest_btn_msg.buttons:
                        break

                    for r_idx, row in enumerate(latest_btn_msg.buttons):
                        for c_idx, btn in enumerate(row):
                            b_txt = btn.text.strip()
                            b_data = btn.data.decode("utf-8", errors="ignore") if btn.data else ""
                            if b_txt == str(current_ep) or b_txt == f"[💽] - {current_ep}":
                                target_btn_coords = (r_idx, c_idx)
                                break
                            if b_data and f"yuklanolish={code}={current_ep}=" in b_data:
                                target_btn_coords = (r_idx, c_idx)
                                break
                        if target_btn_coords:
                            break

                    if target_btn_coords:
                        break

                    next_page_btn = None
                    for r_idx, row in enumerate(latest_btn_msg.buttons):
                        for c_idx, btn in enumerate(row):
                            if btn.text.strip() == "➡️" or (btn.data and b"next" in btn.data):
                                next_page_btn = (r_idx, c_idx)
                                break
                        if next_page_btn:
                            break

                    if next_page_btn:
                        logger.info(f"[{current_ep}-qism] Keyingi qismlar sahifasiga o'tilmoqda (➡️)...")
                        _, p_flood = await self.safe_click(latest_btn_msg, next_page_btn[0], next_page_btn[1])
                        if p_flood == -1:
                            logger.info(f"ℹ️ [{current_ep}-qism] Keyingi sahifa mavjud emas. Botdagi qismlar tugadi.")
                            break
                        await asyncio.sleep(2.0)
                        upd = await self.client.get_messages(target_bot, ids=latest_btn_msg.id)
                        if upd:
                            latest_btn_msg = upd
                    else:
                        break

                if not target_btn_coords:
                    logger.info(f"ℹ️ {current_ep}-qism tugmasi botda mavjud emas. Serialning mavjud qismlari yakunlandi.")
                    break

                await self.safe_click(latest_btn_msg, target_btn_coords[0], target_btn_coords[1])
                await asyncio.sleep(2.0)

                new_v_msgs = await poll_new_messages(
                    self.client,
                    target_bot,
                    latest_btn_msg.id,
                    timeout=30.0,
                    interval=1.5,
                    condition=lambda msgs: any(m.media and getattr(m.media, "document", None) for m in msgs)
                )
                if not new_v_msgs:
                    recent = await self.client.get_messages(target_bot, limit=5)
                    new_v_msgs = [m for m in recent if m.id > latest_btn_msg.id and m.media and getattr(m.media, "document", None)]
                if new_v_msgs:
                    matched = next((m for m in new_v_msgs if (re.search(r'(\d+)\s*[-_]?\s*qism', (m.text or '')) and int(re.search(r'(\d+)\s*[-_]?\s*qism', m.text).group(1)) == current_ep)), None)
                    v_msg = matched or new_v_msgs[0]
                    latest_btn_msg = v_msg

            if not v_msg or not is_video_message(v_msg):
                logger.warning(f"❌ {current_ep}-qism videosi olinmadi, tartib buzilmasligi uchun to'xtatildi.")
                failed_ep_count += 1
                break

            ep_outcome = await self._save_and_publish_anime_episode(
                item=item,
                title=title,
                thread_id=thread_id,
                series_id=series_id,
                season_id=season_id,
                target_season_num=target_season_num,
                current_ep=current_ep,
                total_ep_count=total_ep_count,
                v_msg=v_msg,
                storage_chat=storage_chat,
                downloaded_in_session=downloaded_in_session,
                log_tag="ANIMEELAR",
                tmdb_meta=meta,
                max_existing_episode=max(existing_episodes_set, default=0),
            )
            if ep_outcome == "vision_unavailable":
                await QueueManager().update_status_async(item.id, "queued", error_message="vision_unavailable: Vision API kvota/tarmoq kutishda")
                return False
            if ep_outcome == "already_exists":
                existing_episodes_set.add(current_ep)
                downloaded_in_session = max(downloaded_in_session, len(existing_episodes_set))
                current_ep += 1
                continue
            if ep_outcome in ("rejected", "error", "retry_skip"):
                failed_ep_count += 1
                break

            downloaded_in_session += 1
            new_uploaded_in_session += 1
            if new_uploaded_in_session == 1 and series_id and not existing_series_id:
                await localize_media_poster_safe(
                    "series",
                    series_id,
                    tmdb_id=meta.get("tmdb_id"),
                    poster_url=meta.get("poster_url") or item.poster_url,
                )
            existing_episodes_set.add(current_ep)
            item.downloaded_episodes = downloaded_in_session
            await QueueManager().update_status_async(
                item.id,
                "published" if (downloaded_in_session >= total_ep_count and not max_episodes) else "in_progress",
                downloaded_episodes=downloaded_in_session,
                episodes_count=total_ep_count,
            )

            current_ep += 1
            await asyncio.sleep(1.5)

        ok_final, _ = await self._finalize_anime_series_status(
            item=item,
            thread_id=thread_id,
            series_id=series_id,
            source=None if existing_series_id else locals().get("source"),
            existing_series_id=existing_series_id,
            downloaded_in_session=downloaded_in_session,
            new_uploaded_in_session=new_uploaded_in_session,
            failed_ep_count=failed_ep_count,
            existing_episodes_set=existing_episodes_set,
            total_ep_count=total_ep_count,
            max_episodes=max_episodes,
            log_tag="ANIMEELAR",
        )
        return ok_final

    async def run_anitoob_anime(self, item: QueueItem, max_episodes: Optional[int] = None) -> bool:
        """
        AniToob (@ANITOOBUZ_BOT / bot.anitoobtv.uz) animesi bo'yicha to'liq moderator sikli:
        @ANITOOBUZ_BOT orqali anime va ko'p qismli seriallarni yuklash,
        Topic ochish, Storage kanalga saqlash va websayt bazasiga ulash.
        """
        target_bot = "ANITOOBUZ_BOT"
        logger.info("\n" + "="*55)
        logger.info(f"🎌 ANITOOB ANIME MODERATOR SIKLI: '{item.title}' | BOT: @{target_bot}")
        logger.info("="*55)
        print(f"\n🚀 [ANITOOB] '{item.title}' yuklash boshlanmoqda...", flush=True)

        # 1. Kodni aniqlash
        code = item.id.replace("anitoob_", "").strip() if item.id.startswith("anitoob_") else ""
        if not code and item.url and "start=" in item.url:
            code = item.url.split("start=")[-1].strip()
        if not code:
            num_match = re.search(r'\d+', item.id)
            code = num_match.group(0) if num_match else ""

        if not code:
            from scraper.anitoob_parser import get_anitoob_catalog
            cat = get_anitoob_catalog()
            c_low = item.title.lower()
            for c_k, c_v in cat.items():
                if c_v.get("title", "").lower() in c_low or c_low in c_v.get("title", "").lower():
                    code = c_k
                    break

        if not code:
            logger.error(f"❌ [@{target_bot}] '{item.title}' uchun AniToob kodi topilmadi.")
            QueueManager().update_status(item.id, "failed", error_message="AniToob kodi topilmadi")
            return False

        # 2. @ANITOOBUZ_BOT ga /start {code} yuborish
        req_cmd = f"/start {code}"
        logger.info(f"[@{target_bot}] botiga so'rov: '{req_cmd}'...")
        sent = await self.client.send_message(target_bot, req_cmd)

        card_msgs = await poll_new_messages(
            self.client,
            target_bot,
            sent.id,
            timeout=10.0,
            interval=0.35,
            condition=lambda msgs: any(m.buttons for m in msgs)
        )
        if not card_msgs:
            recent = await self.client.get_messages(target_bot, limit=3)
            card_msgs = [m for m in recent if m.buttons]

        if not card_msgs:
            logger.error(f"❌ [@{target_bot}] Bot javob bermadi yoki kartada tugmalar yo'q.")
            QueueManager().update_status(item.id, "failed", error_message="Bot javob bermadi")
            return False

        card_msg = card_msgs[0]
        unlocked = await self.handle_sponsor_lock(target_bot, card_msg)
        if unlocked:
            card_msg = unlocked
        card_text = card_msg.text or ""

        if "Nomi:" not in card_text and "Kod:" not in card_text:
            logger.info(f"[@{target_bot}] Homiy tekshiruvidan keyin qayta /start {code} so'rovi yuborilmoqda...")
            sent_retry = await self.client.send_message(target_bot, req_cmd)
            retry_msgs = await poll_new_messages(
                self.client,
                target_bot,
                sent_retry.id,
                timeout=10.0,
                interval=0.8,
                condition=lambda msgs: any(m.buttons for m in msgs)
            )
            if retry_msgs:
                card_msg = retry_msgs[0]
                card_text = card_msg.text or ""

        if "Nomi:" not in card_text and "Kod:" not in card_text:
            logger.warning(f"❌ [@{target_bot}] Kod #{code} bo'yicha anime topilmadi (javob: {card_text[:150]!r}).")
            print(f"❌ [ANITOOB] Kod #{code} bo'yicha anime topilmadi.", flush=True)
            QueueManager().update_status(item.id, "failed", error_message=f"Kod #{code} topilmadi")
            return False

        # 3. Kartadan metadata ajratib olish
        raw_title = item.title
        m_t = re.search(r'Nomi\s*:\s*([^\n\r]+)', card_text)
        if m_t:
            raw_title = m_t.group(1).strip()

        ep_count = 1
        m_ep = re.search(r'Qismi\s*:\s*(\d+)', card_text)
        if m_ep:
            ep_count = int(m_ep.group(1))

        year = item.year
        m_y = re.search(r'Yili?\s*:\s*(\d{4})', card_text)
        if m_y:
            year = int(m_y.group(1))

        genres_text = ""
        m_g = re.search(r'Janri?\s*:\s*([^\n\r]+)', card_text)
        if m_g:
            genres_text = m_g.group(1).strip()

        if not year or not genres_text:
            try:
                from scraper.anitoob_parser import fetch_anitoob_metadata_async, get_anitoob_catalog
                cat = get_anitoob_catalog()
                c_info = cat.get(str(code), {})
                if not year:
                    year = c_info.get("year")
                if not genres_text and c_info.get("genres"):
                    genres_text = ", ".join(c_info.get("genres", []))
                if not year or not genres_text:
                    html_info = await fetch_anitoob_metadata_async(str(code))
                    if isinstance(html_info, dict):
                        year = year or html_info.get("year")
                        if not genres_text and html_info.get("genres"):
                            genres_text = ", ".join(html_info.get("genres", []))
            except Exception:
                pass

        # 4. Dublikat tekshiruvi
        dup_check = await self.dup_checker.check(
            title=raw_title,
            year=year,
            original_title=item.original_title,
            media_type="movie" if ep_count == 1 else "series",
            episodes_count=ep_count
        )
        payload_dict = item.payload if isinstance(getattr(item, "payload", None), dict) else {}
        raw_target_series_id = payload_dict.get("target_series_id")
        locked_series_id = int(raw_target_series_id) if str(raw_target_series_id or "").isdigit() else None
        target_eps_set = _parse_target_episodes(payload_dict)

        existing_series_id = locked_series_id
        if not existing_series_id and (dup_check.is_duplicate or getattr(dup_check, "is_incomplete", False)) and dup_check.matched_type == "series":
            existing_series_id = dup_check.matched_id

        cand_s_num = (
            payload_dict.get("season_number")
            or extract_season_number_from_text(item.title)
            or extract_season_number_from_text(raw_title)
            or extract_season_number_from_text(card_text)
            or 1
        )
        if dup_check.is_duplicate and not target_eps_set and not locked_series_id:
            if dup_check.matched_type == "movie":
                logger.info(f"ℹ️ Anime film bazada allaqachon mavjud: ID={dup_check.matched_id} ('{dup_check.matched_title}'). O'tkazib yuborildi.")
                print(f"ℹ️ [ANITOOB] '{raw_title}' bazada film sifatida allaqachon mavjud, o'tkazib yuborildi.", flush=True)
                QueueManager().update_status(item.id, "already_exists")
                return True
            elif dup_check.matched_type == "series" and not getattr(dup_check, "is_incomplete", False):
                if cand_s_num and cand_s_num > 1:
                    logger.info(f"🔄 [ANITOOB] Serial bazada mavjud (ID: {dup_check.matched_id}), ammo bu {cand_s_num}-mavsum. Mavjud serialga fasl tekshiriladi...")
                else:
                    logger.info(f"ℹ️ Anime serial bazada to'liq mavjud: ID={dup_check.matched_id} ('{dup_check.matched_title}'). O'tkazib yuborildi.")
                    print(f"ℹ️ [ANITOOB] '{raw_title}' bazada to'liq serial sifatida allaqachon mavjud, o'tkazib yuborildi.", flush=True)
                    QueueManager().update_status(item.id, "already_exists")
                    return True

        # 5. Metadata boyitish (AI + TMDB)
        meta = await enrich_movie_smart(
            raw_title=raw_title,
            year=year,
            original_title=item.original_title,
            source_poster=item.poster_url,
            caption=card_text,
            media_type="movie" if ep_count == 1 else "series",
            source="anitoob",
            tmdb_id=getattr(item, "tmdb_id", None)
        )
        title = meta.get("title") or raw_title
        year = meta.get("release_year") or meta.get("year") or year
        target_chat = AUTO_TOPIC_CHAT_ID or STORAGE_CHANNEL_ID
        storage_chat = STORAGE_CHANNEL_ID
        is_single_movie = False if (locked_series_id or target_eps_set) else _infer_anime_is_single_movie(meta, ep_count, title)

        # 5b. Qayta dublikat tekshiruvi (boyitilgandan so'ng aniqlangan toza nom va TMDb ID bo'yicha)
        target_tmdb_id = meta.get("tmdb_id") or getattr(item, "tmdb_id", None)
        target_season_num = (
            payload_dict.get("season_number")
            or extract_season_number_from_text(item.title)
            or extract_season_number_from_text(raw_title)
            or extract_season_number_from_text(card_text)
            or 1
        )

        if not locked_series_id and target_tmdb_id and not is_single_movie:
            try:
                from sqlalchemy import select as sa_select
                from sqlalchemy.orm import selectinload as sa_selectinload
                t_id_int = int(target_tmdb_id)
                async with async_session_factory() as session:
                    res_s = await session.execute(
                        sa_select(SeriesModel.id, SeriesModel.title).where(SeriesModel.tmdb_id == t_id_int)
                    )
                    s_row = res_s.first()
                    if s_row:
                        existing_series_id = s_row[0]
                        logger.info(f"🔗 [ANITOOB] Mavjud serial TMDb ID ({t_id_int}) orqali topildi: ID={existing_series_id} ('{s_row[1]}')")
            except Exception as e:
                logger.warning(f"DB Series TMDb lookup error: {e}")

        # Agar serial bazada mavjud bo'lsa, ayni shu fasl to'liq yuklanganligini tekshirish:
        if existing_series_id and not is_single_movie:
            try:
                from sqlalchemy import select as sa_select
                from sqlalchemy.orm import selectinload as sa_selectinload
                async with async_session_factory() as s_sess:
                    if await self._guard_cross_source_or_abort(s_sess, item, existing_series_id, getattr(item, "source", "anitoob") or "anitoob"):
                        return False
                    s_res = await s_sess.execute(
                        sa_select(SeasonModel).options(sa_selectinload(SeasonModel.episodes)).where(
                            SeasonModel.series_id == existing_series_id,
                            SeasonModel.season_number == target_season_num
                        )
                    )
                    existing_season = s_res.scalar_one_or_none()
                    existing_ep_nums = {
                        int(ep.episode_number)
                        for ep in (existing_season.episodes or [])
                        if getattr(ep, "episode_number", None) is not None
                    } if existing_season else set()
                    missing_needed = _missing_episodes_in_range(existing_ep_nums, ep_count, target_eps_set)
                    should_skip_existing = bool(existing_season) and (
                        (bool(target_eps_set) and not missing_needed)
                        or (not target_eps_set and ep_count > 0 and not missing_needed)
                    )
                    if should_skip_existing:
                        logger.info(f"ℹ️ [ANITOOB] Serial {target_season_num}-mavsumi allaqachon to'liq mavjud ({len(existing_season.episodes)}/{ep_count} qism). O'tkazib yuborildi.")
                        print(f"ℹ️ [ANITOOB] '{title}' (S{target_season_num}) bazada to'liq mavjud, o'tkazib yuborildi.", flush=True)
                        await self._notify(
                            f"⏩ <b>[Mavjud]</b> {html.escape(title)}\n"
                            f"ℹ️ {target_season_num}-mavsum bazada allaqachon to'liq mavjud ({len(existing_season.episodes)}/{ep_count} qism)."
                        )
                        QueueManager().update_status(item.id, "already_exists", downloaded_episodes=len(existing_season.episodes), episodes_count=ep_count)
                        return True
            except Exception as sea_chk_err:
                logger.warning(f"Fasl mavjudligini tekshirishda xatolik: {sea_chk_err}")

        sec_dup = await self.dup_checker.check(
            title=title,
            year=year,
            original_title=meta.get("original_title"),
            media_type="movie" if is_single_movie else "series",
            tmdb_id=meta.get("tmdb_id"),
            episodes_count=ep_count,
        )
        if sec_dup.matched_type == "series" and not is_single_movie:
            if not existing_series_id and sec_dup.matched_id:
                existing_series_id = sec_dup.matched_id
                async with async_session_factory() as s_sess2:
                    if await self._guard_cross_source_or_abort(s_sess2, item, existing_series_id, getattr(item, "source", "anitoob") or "anitoob"):
                        return False
                logger.info(f"🔄 [ANITOOB] Serial bazada mavjud (ID: {existing_series_id}). Fasl/qismlar qo'shiladi...")
        elif sec_dup.is_duplicate and is_single_movie and sec_dup.matched_type == "movie":
            logger.info(f"ℹ️ [ANITOOB] Film TMDb ID ({meta.get('tmdb_id')}) orqali bazada allaqachon mavjud: ID={sec_dup.matched_id} ('{sec_dup.matched_title}'). O'tkazib yuborildi.")
            print(f"ℹ️ [ANITOOB] '{title}' bazada film sifatida allaqachon mavjud (TMDb: {meta.get('tmdb_id')}), o'tkazib yuborildi.", flush=True)
            QueueManager().update_status(item.id, "already_exists")
            return True

        # 6. 'Tez yuklash' yoki 'Tomosha qilish' tugmasini topish va bosish
        watch_btn_coords = None

        # 6. 'Tez yuklash' yoki 'Tomosha qilish' tugmasini topish va bosish
        watch_btn_coords = None

        # 1-ustuvorlik: 'Tomosha qilish' yoki 'yuklanolish=' tugmasi (AniToob da bevosita qismlar menyusini ochadi!)
        for r_idx, row in enumerate(card_msg.buttons or []):
            for c_idx, btn in enumerate(row):
                b_txt = btn.text.strip().lower()
                b_data = (btn.data or b"").decode("utf-8", errors="ignore").lower()
                if "tomosha qilish" in b_txt or "yuklanolish=" in b_data:
                    watch_btn_coords = (r_idx, c_idx)
                    break
            if watch_btn_coords:
                break

        # 2-ustuvorlik: fasl tugmasi (masalan: '1-FASL', '2-fasl')
        if not watch_btn_coords:
            for r_idx, row in enumerate(card_msg.buttons or []):
                for c_idx, btn in enumerate(row):
                    b_txt = btn.text.strip().lower()
                    if f"{target_season_num}-fasl" in b_txt or f"{target_season_num} - fasl" in b_txt:
                        watch_btn_coords = (r_idx, c_idx)
                        break
                if watch_btn_coords:
                    break

        # 3-ustuvorlik: 'Tez yuklash' tugmasi (faqat agar fastload_check bo'lmasa!)
        if not watch_btn_coords:
            for r_idx, row in enumerate(card_msg.buttons or []):
                for c_idx, btn in enumerate(row):
                    b_txt = btn.text.strip().lower()
                    b_data = (btn.data or b"").decode("utf-8", errors="ignore").lower()
                    if "tez yuklash" in b_txt and "fastload_check" not in b_data:
                        watch_btn_coords = (r_idx, c_idx)
                        break
                if watch_btn_coords:
                    break

        if not watch_btn_coords:
            logger.error(f"❌ [@{target_bot}] 'Tez yuklash' yoki 'Tomosha qilish' tugmasi topilmadi.")
            QueueManager().update_status(item.id, "failed", error_message="Tugma topilmadi")
            return False

        logger.info(f"[@{target_bot}] AniToob tugmasi bosilmoqda (coords: {watch_btn_coords})...")
        await self.safe_click(card_msg, watch_btn_coords[0], watch_btn_coords[1])
        await asyncio.sleep(2.0)

        ep1_msgs = await poll_new_messages(
            self.client,
            target_bot,
            card_msg.id,
            timeout=10.0,
            interval=0.35,
            condition=lambda msgs: any(m.id > card_msg.id and is_video_message(m) for m in msgs)
        )
        if not ep1_msgs:
            recent = await self.client.get_messages(target_bot, limit=6)
            ep1_msgs = [m for m in recent if m.id > card_msg.id and is_video_message(m)]

        if not ep1_msgs:
            # Fallback: Agar birinchi urinishda video kelmagan bo'lsa, 'Tomosha qilish' yoki 'Tez yuklash' ni sinab ko'rish
            tomosha_coords = None
            for r_idx, row in enumerate(card_msg.buttons or []):
                for c_idx, btn in enumerate(row):
                    b_txt = btn.text.strip().lower()
                    b_data = (btn.data or b"").decode("utf-8", errors="ignore").lower()
                    if (r_idx, c_idx) == watch_btn_coords:
                        continue
                    if "tomosha qilish" in b_txt or "yuklanolish=" in b_data or ("tez yuklash" in b_txt and "fastload_check" not in b_data):
                        tomosha_coords = (r_idx, c_idx)
                        break
                if tomosha_coords:
                    break

            if tomosha_coords:
                logger.info(f"[@{target_bot}] Oldingi tugma javob bermadi. 'Tomosha qilish' (coords: {tomosha_coords}) sinab ko'rilmoqda...")
                await self.safe_click(card_msg, tomosha_coords[0], tomosha_coords[1])
                await asyncio.sleep(2.0)
                ep1_msgs = await poll_new_messages(
                    self.client,
                    target_bot,
                    card_msg.id,
                    timeout=8.0,
                    interval=0.35,
                    condition=lambda msgs: any(m.id > card_msg.id and is_video_message(m) for m in msgs)
                )
                if not ep1_msgs:
                    recent = await self.client.get_messages(target_bot, limit=6)
                    ep1_msgs = [m for m in recent if m.id > card_msg.id and is_video_message(m)]
                    ep1_msgs = [m for m in recent if m.media and getattr(m.media, "document", None)]

        if not ep1_msgs:
            logger.error(f"❌ [@{target_bot}] Video xabari kelmadi.")
            QueueManager().update_status(item.id, "failed", error_message="Video xabari kelmadi")
            return False

        current_video_msg = ep1_msgs[0]
        is_single_movie = _infer_anime_is_single_movie(meta, ep_count, title)

        # ==========================================
        # A) KINO SIKLI (1 qism)
        # ==========================================
        if is_single_movie:
            print(f"🎬 [ANITOOB] '{title}' film sifatida yuklanmoqda...", flush=True)
            v_ok_pre, v_err_pre = await verify_autopilot_media_vision(
                client=self.client,
                verifier=self.verifier,
                storage_msg=current_video_msg,
                title=title,
                kind="movie",
                num_frames=3,
                chunk_size_mb=22,
            )
            if not v_ok_pre:
                QueueManager().update_status(item.id, "needs_review", error_message=f"vision_content_mismatch: {v_err_pre}")
                return False

            thread_id = None
            if AUTO_TOPIC_CHAT_ID:
                topic_title = f"🎬 {title[:100]}" + (f" ({year})" if year else "")
                thread_id = await self._create_topic(chat_id=AUTO_TOPIC_CHAT_ID, title=topic_title)

            if thread_id and AUTO_TOPIC_CHAT_ID:
                rating_str = f"⭐ <b>Reyting:</b> {meta.get('imdb_rating') or meta.get('tmdb_rating') or '7.0'}/10\n" if (meta.get('imdb_rating') or meta.get('tmdb_rating')) else ""
                director_str = f"🎬 <b>Rejissyor:</b> {html.escape(meta['director'])}\n" if meta.get("director") else ""
                cast_str = f"👥 <b>Aktyorlar:</b> {html.escape(meta['cast'][:120])}...\n" if meta.get("cast") else ""
                year_str = f" ({year})" if year else ""
                caption_text = (
                    f"🎬 <b>{html.escape(title)}</b> (Anime Film){year_str}\n"
                    f"🎭 <b>Janr:</b> {html.escape(meta.get('genres') or genres_text or 'Anime')}\n"
                    f"{rating_str}{director_str}{cast_str}"
                    f"\n📝 <b>Tavsif:</b>\n<i>{html.escape(meta.get('description') or '')}</i>\n\n"
                    f"⬇️ <i>Film yuklanmoqda...</i>"
                )
                poster_to_send = meta.get("poster_url") or item.poster_url
                if poster_to_send:
                    try:
                        await self.client.send_file(AUTO_TOPIC_CHAT_ID, file=poster_to_send, caption=caption_text, reply_to=thread_id, parse_mode="html")
                    except Exception:
                        await self.client.send_message(AUTO_TOPIC_CHAT_ID, message=caption_text, reply_to=thread_id, parse_mode="html")

            caption_video = (
                f"🎬 <b>{html.escape(title)}</b>" + (f" ({year})" if year else "") + "\n"
                f"🎭 <b>Janr:</b> {html.escape(meta.get('genres') or genres_text or 'Anime')}\n"
                f"⭐ <b>Reyting:</b> {meta.get('imdb_rating') or meta.get('tmdb_rating') or '7.0'}/10\n"
                f"🇺🇿 <b>Tili:</b> O'zbek tilida\n\n"
                f"🍿 @{os.getenv('BOT_USERNAME', 'kinochi_mvp_bot').lstrip('@')} orqali yuklandi."
            )
            topic_video_msg = await self._upload_video_to_chat(
                video_msg=current_video_msg,
                target_chat=target_chat,
                reply_to=thread_id,
                caption=caption_video
            )
            storage_msg = topic_video_msg or current_video_msg
            if storage_chat and str(storage_chat) != str(target_chat):
                s_msg = await self._upload_video_to_chat(
                    video_msg=topic_video_msg or current_video_msg,
                    target_chat=storage_chat,
                    reply_to=None,
                    caption=caption_video
                )
                if s_msg:
                    storage_msg = s_msg

            bot_file_id = None
            try:
                from telethon.utils import pack_bot_file_id
                if storage_msg and storage_msg.media:
                    bot_file_id = pack_bot_file_id(storage_msg.media)
            except Exception:
                pass

            async with async_session_factory() as session:
                pre_ok = await self._validate_and_pre_check(
                    session=session,
                    kind="movie",
                    title=title,
                    meta=meta,
                    item=item
                )
                if not pre_ok:
                    await delete_storage_message_safe(self.client, storage_chat, getattr(storage_msg, "id", None))
                    return False

                f_ok, fin_payload = await self._validate_movie_final_check_before_create(
                    session=session,
                    item=item,
                    title=title,
                    bot_file_id=bot_file_id,
                    storage_msg=storage_msg,
                    current_video_msg=current_video_msg,
                    storage_chat=storage_chat,
                    runtime_min=meta.get("runtime"),
                    default_source="anitoob",
                )
                if not f_ok:
                    await session.commit()
                    return False

                repo = MovieRepositoryImpl(session)
                service = MovieService(repo)
                created_movie = await service.create_movie(
                    title=title,
                    original_title=meta.get("original_title") or item.original_title,
                    title_ru=meta.get("title_ru"),
                    title_en=meta.get("title_en"),
                    search_aliases=meta.get("search_aliases"),
                    description=meta.get("description"),
                    imdb_rating=meta.get("imdb_rating"),
                    tmdb_rating=meta.get("tmdb_rating"),
                    tmdb_id=meta.get("tmdb_id"),
                    genres=meta.get("genres") or genres_text or "Anime",
                    cast=meta.get("cast"),
                    director=meta.get("director"),
                    release_year=year,
                    runtime=meta.get("runtime"),
                    poster_url=meta.get("poster_url") or item.poster_url,
                    trailer_url=meta.get("trailer_url"),
                    category_ids=[2] + [c for c in (meta.get("category_ids") or []) if c != 2],
                    page_ids=[1],
                    source_chat_id=int(AUTO_TOPIC_CHAT_ID) if AUTO_TOPIC_CHAT_ID else None,
                    source_topic_id=int(thread_id) if thread_id else None,
                    source_type=getattr(item, "source", "anitoob"),
                    is_18_plus=bool(meta.get("is_18_plus", False))
                )
                movie_id = created_movie.id
                await service.link_movie_video_from_message(
                    movie_id=movie_id,
                    message_id=storage_msg.id,
                    language="O'zbekcha",
                    telegram_file_id=bot_file_id
                )
                m_db_obj = await session.get(MovieModel, movie_id)
                if m_db_obj:
                    await promote_to_published(
                        session,
                        m_db_obj,
                        source=getattr(item, 'source', 'anitoob'),
                        source_key=str(getattr(item, 'code', None) or getattr(item, 'url', None) or title)
                    )
                await maybe_enqueue_smm_for_movie(session, movie_id=movie_id, movie_code=str(created_movie.code), title=title)
                await maybe_enqueue_channel_announcement(session, media_type="movie", media_id=movie_id)
                await session.commit()

            if f_ok:
                await localize_media_poster_safe(
                    "movie",
                    movie_id,
                    tmdb_id=meta.get("tmdb_id"),
                    poster_url=getattr(m_db_obj, "poster_url", None) if m_db_obj else meta.get("poster_url"),
                )

            try:
                await delete_cache_pattern("cache:movies:*")
            except Exception:
                pass

            QueueManager().update_status(item.id, "published")
            print(f"✅ [ANITOOB] Film muvaffaqiyatli saqlandi va websaytga ulandi! (ID: {movie_id})", flush=True)

            # Topic ichiga tasdiqlash xabari
            confirm_text = (
                f"✅ <b>Kino videosi saqlandi va indekslandi.</b>\n"
                f"🔑 Kod: <code>{created_movie.code}</code>\n"
                f"🌐 Websaytda onlayn tomosha qilishga tayyor!"
            )
            try:
                reply_target = topic_video_msg.id if topic_video_msg else thread_id
                await self.client.send_message(
                    target_chat,
                    message=confirm_text,
                    reply_to=reply_target,
                    parse_mode="html"
                )
            except Exception:
                pass

            return True

        # ==========================================
        # B) KO'P QISMLI SERIAL SIKLI
        # ==========================================
        logger.info(f"📺 '{title}' serial sifatida yuklanmoqda ({ep_count} qism)...")
        print(f"📺 [ANITOOB] '{title}' serial sifatida yuklanmoqda ({ep_count} qism)...", flush=True)

        series_id = None
        season_id = None
        thread_id = None
        existing_episodes_set = set()
        target_season_num = (
            (item.payload.get("season_number") if isinstance(getattr(item, "payload", None), dict) else None)
            or extract_season_number_from_text(item.title)
            or extract_season_number_from_text(raw_title)
            or extract_season_number_from_text(card_text)
            or 1
        )

        if existing_series_id:
            series_id = existing_series_id
            async with async_session_factory() as session:
                series_repo = SeriesRepository(session)
                series_service = SeriesService(repository=series_repo, telegram_api=telegram_client)
                s_obj = await series_service.get_series_by_id(series_id)
                if s_obj:
                    title = s_obj.title
                    target_season = next((s for s in s_obj.seasons if s.season_number == target_season_num), None)
                    if not target_season:
                        created_sea = await series_service.create_season(SeasonCreate(
                            series_id=series_id,
                            season_number=target_season_num,
                            title=f"{target_season_num}-fasl"
                        ))
                        season_id = created_sea.id
                        existing_episodes_set = set()
                        await session.commit()
                        logger.info(f"🆕 [ANITOOB] Serialga yangi fasl yaratildi: S{target_season_num} (ID: {series_id})")
                    else:
                        season_id = target_season.id
                        existing_eps = await series_repo.get_episodes_by_season(season_id)
                        existing_episodes_set = {
                            ep.episode_number
                            for ep in existing_eps
                            if not hasattr(ep, "translations") or ep.translations
                        }
                        logger.info(f"🔄 Mavjud serial qayta tiklandi: ID={series_id}, S{target_season_num} qismlar: {sorted(list(existing_episodes_set))}")
                    if s_obj.source_id:
                        src_obj = await session.get(SourceModel, s_obj.source_id)
                        if src_obj and src_obj.topic_id:
                            thread_id = int(src_obj.topic_id)
                    if meta.get("is_18_plus") and not s_obj.is_18_plus:
                        db_s = await series_repo.get_series_by_id(series_id)
                        if db_s:
                            db_s.is_18_plus = True
                            cat_18 = next((c for c in db_s.categories if c.name == "18+" or c.slug == "18-plus"), None)
                            if not cat_18:
                                c18_res = await session.execute(select(CategoryModel).where(CategoryModel.id == 33))
                                c18_model = c18_res.scalar_one_or_none()
                                if c18_model and c18_model not in db_s.categories:
                                    db_s.categories.append(c18_model)
                            await session.commit()
                            logger.info(f"🔞 [ANITOOB] Mavjud serial 18+ sifatida belgilandi: '{title}' (ID: {series_id})")

            if not thread_id and AUTO_TOPIC_CHAT_ID:
                topic_title = f"📺 {title[:95]}" + (f" ({year})" if year else "")
                thread_id = await self._create_topic(chat_id=AUTO_TOPIC_CHAT_ID, title=topic_title)
                if thread_id:
                    async with async_session_factory() as session:
                        db_s = await session.get(SeriesModel, series_id)
                        if db_s:
                            if db_s.source_id:
                                src_obj = await session.get(SourceModel, db_s.source_id)
                                if src_obj:
                                    src_obj.topic_id = int(thread_id)
                            else:
                                new_src = SourceModel(
                                    name=title,
                                    type="superguruh",
                                    chat_id=int(AUTO_TOPIC_CHAT_ID),
                                    topic_id=int(thread_id)
                                )
                                session.add(new_src)
                                await session.flush()
                                db_s.source_id = new_src.id
                            await session.commit()
                    welcome_text = (
                        f"📺 <b>{html.escape(title)}</b> (Anime Serial)" + (f" ({year})" if year else "") + "\n"
                        f"🎭 <b>Janr:</b> {html.escape(meta.get('genres') or genres_text or 'Anime')}\n"
                        f"🔢 <b>Jami qismlar:</b> {ep_count} ta\n\n"
                        f"📝 <b>Tavsif:</b>\n<i>{html.escape(meta.get('description') or '')}</i>\n\n"
                        f"⬇️ <i>Qismlar yuklanmoqda...</i>"
                    )
                    poster_to_send = meta.get("poster_url") or item.poster_url
                    if poster_to_send:
                        try:
                            await self.client.send_file(AUTO_TOPIC_CHAT_ID, file=poster_to_send, caption=welcome_text, reply_to=thread_id, parse_mode="html")
                        except Exception:
                            await self.client.send_message(AUTO_TOPIC_CHAT_ID, message=welcome_text, reply_to=thread_id, parse_mode="html")

            if thread_id and target_season_num and target_season_num > 1 and len(existing_episodes_set) == 0:
                try:
                    season_banner = (
                        f"━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"🌟 <b>{target_season_num}-MAVSUM BOSHLANDI</b> 🌟\n"
                        f"🎬 <b>{html.escape(title)}</b>\n"
                        f"🔢 <b>Jami qismlar:</b> {ep_count} ta\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━"
                    )
                    await self.client.send_message(AUTO_TOPIC_CHAT_ID, message=season_banner, reply_to=thread_id, parse_mode="html")
                except Exception as banner_err:
                    logger.warning(f"Season banner yuborishda xatolik: {banner_err}")
        else:
            if AUTO_TOPIC_CHAT_ID:
                topic_title = f"📺 {title[:95]}" + (f" ({year})" if year else "")
                thread_id = await self._create_topic(chat_id=AUTO_TOPIC_CHAT_ID, title=topic_title)

            if thread_id and AUTO_TOPIC_CHAT_ID:
                welcome_text = (
                    f"📺 <b>{html.escape(title)}</b> (Anime Serial)" + (f" ({year})" if year else "") + "\n"
                    f"🎭 <b>Janr:</b> {html.escape(meta.get('genres') or genres_text or 'Anime')}\n"
                    f"🔢 <b>Jami qismlar:</b> {ep_count} ta\n\n"
                    f"📝 <b>Tavsif:</b>\n<i>{html.escape(meta.get('description') or '')}</i>\n\n"
                    f"⬇️ <i>Qismlar yuklanmoqda...</i>"
                )
                poster_to_send = meta.get("poster_url") or item.poster_url
                if poster_to_send:
                    try:
                        await self.client.send_file(AUTO_TOPIC_CHAT_ID, file=poster_to_send, caption=welcome_text, reply_to=thread_id, parse_mode="html")
                    except Exception:
                        await self.client.send_message(AUTO_TOPIC_CHAT_ID, message=welcome_text, reply_to=thread_id, parse_mode="html")

            async with async_session_factory() as session:
                series_repo = SeriesRepository(session)
                series_service = SeriesService(repository=series_repo, telegram_api=telegram_client)

                source = None
                if AUTO_TOPIC_CHAT_ID:
                    source = SourceModel(
                        name=title,
                        type="superguruh",
                        chat_id=int(AUTO_TOPIC_CHAT_ID),
                        topic_id=int(thread_id) if thread_id else None
                    )
                    session.add(source)
                    await session.flush()

                anime_cat_ids = list(meta.get("category_ids") or [])
                if 2 not in anime_cat_ids:
                    anime_cat_ids.append(2)

                pre_ok = await self._validate_and_pre_check(
                    session=session,
                    kind="series",
                    title=title,
                    meta=meta,
                    item=item
                )
                if not pre_ok:
                    if thread_id and AUTO_TOPIC_CHAT_ID:
                        await self._delete_topic_safe(AUTO_TOPIC_CHAT_ID, thread_id)
                    if source and source.id:
                        await session.delete(source)
                        await session.commit()
                    return False

                created_series = await series_service.create_series(SeriesCreate(
                    title=title,
                    original_title=meta.get("original_title") or item.original_title,
                    title_ru=meta.get("title_ru"),
                    title_en=meta.get("title_en"),
                    search_aliases=meta.get("search_aliases"),
                    description=meta.get("description"),
                    imdb_rating=meta.get("imdb_rating"),
                    tmdb_id=meta.get("tmdb_id"),
                    release_year=year,
                    director=meta.get("director"),
                    cast=meta.get("cast"),
                    poster_url=meta.get("poster_url") or item.poster_url,
                    category_ids=anime_cat_ids,
                    page_ids=[1],
                    source_id=source.id if source else None,
                    source_type="anitoob",
                    status=resolve_series_status_from_meta(meta),
                    publish_status="published",
                    is_18_plus=bool(meta.get("is_18_plus", False))
                ))
                series_id = created_series.id
                s_season = await series_service.create_season(SeasonCreate(
                    series_id=series_id,
                    season_number=target_season_num,
                    title=f"{target_season_num}-fasl"
                ))
                season_id = s_season.id
                await session.commit()

        total_ep_count = ep_count
        downloaded_in_session = len(existing_episodes_set)
        new_uploaded_in_session = 0
        failed_ep_count = 0
        current_ep = 1
        consecutive_missing = 0

        latest_btn_msg = current_video_msg

        # AniToob yuborgan barcha video xabarlarni xaritaga yig'ish (Tez yuklash / Tomosha qilish burst)
        ep_video_map = {}
        try:
            burst_limit = min(max(total_ep_count + 50, 200), 1000)
            await asyncio.sleep(2.5)
            recent_bot_msgs = await self.client.get_messages(target_bot, limit=burst_limit)
            for m in reversed(recent_bot_msgs):
                if m.id > card_msg.id and is_video_message(m):
                    ep_k = _extract_anitoob_cap_ep(m.message or "", target_season=target_season_num)
                    if ep_k:
                        ep_video_map[ep_k] = m
            if ep_video_map:
                logger.info(f"📦 [ANITOOB] Botdan {len(ep_video_map)} ta qism xabari aniqlandi: {sorted(list(ep_video_map.keys()))}")
                total_ep_count = max(total_ep_count, max(ep_video_map.keys()))
        except Exception as map_err:
            logger.warning(f"AniToob video xaritasi olishda ogohlantirish: {map_err}")

        remaining_target_eps = set(target_eps_set - existing_episodes_set) if target_eps_set else set()
        if target_eps_set:
            total_ep_count = max(total_ep_count, max(target_eps_set))

        await self._notify(
            f"🚀 <b>[Boshlandi]</b> {html.escape(title)}\n"
            f"🌟 Mavsum: {target_season_num}-mavsum\n"
            f"🔢 Jami qismlar: {total_ep_count} ta (Bazada bor: {len(existing_episodes_set)} ta)\n"
            f"📺 Serial kodi: <code>s_{series_id}</code>\n"
            f"💬 Topic: <code>{thread_id}</code>"
        )

        while current_ep <= total_ep_count:
            if target_eps_set and not remaining_target_eps:
                logger.info("🎯 [ANITOOB] Barcha belgilangan yetishmayotgan qismlar yuklandi.")
                break
            if max_episodes and not target_eps_set and downloaded_in_session >= max_episodes:
                logger.info(f"🛑 Belgilangan limitga ({max_episodes}) yetildi.")
                break
            if target_eps_set and current_ep not in target_eps_set:
                current_ep += 1
                continue

            if current_ep in existing_episodes_set:
                logger.info(f"⏩ {current_ep}-qism bazada allaqachon mavjud, o'tkazib yuborildi.")
                if target_eps_set:
                    remaining_target_eps.discard(current_ep)
                current_ep += 1
                consecutive_missing = 0
                continue
            if target_eps_set:
                remaining_target_eps.discard(current_ep)

            print(f"  🎬 [ANITOOB] {current_ep}-qism yuklanmoqda...", flush=True)
            await self._notify(
                f"🎬 <b>[Yuklanmoqda]</b> {html.escape(title)}\n"
                f"📌 <b>{target_season_num}-mavsum {current_ep}-qism</b> yuklash boshlandi..."
            )

            v_msg = ep_video_map.get(current_ep)
            if not v_msg:
                try:
                    recent_check = await self.client.get_messages(target_bot, limit=60)
                    for m in reversed(recent_check):
                        if m.id > card_msg.id and is_video_message(m):
                            ep_k = _extract_anitoob_cap_ep(m.message or "", target_season=target_season_num)
                            if ep_k and ep_k not in ep_video_map:
                                ep_video_map[ep_k] = m
                    v_msg = ep_video_map.get(current_ep)
                except Exception:
                    pass

            if not v_msg and current_ep == 1 and current_video_msg and is_video_message(current_video_msg):
                resume_ep = _extract_anitoob_cap_ep(
                    getattr(current_video_msg, "text", None) or getattr(current_video_msg, "message", None) or "",
                    target_season=target_season_num,
                )
                if resume_ep is None or resume_ep == 1:
                    v_msg = current_video_msg
                else:
                    logger.warning(f"⚠️ [ANITOOB] 1-qism o'rniga {resume_ep}-qism xabari keldi (Davom ettirish), tugma/qismlar ro'yxatidan 1-qism olinmoqda...")

            if not v_msg:
                target_btn_coords = None

                max_page_attempts = max(35, (total_ep_count // 5) + 5)
                for attempt in range(max_page_attempts):
                    if not latest_btn_msg or not latest_btn_msg.buttons:
                        break

                    for r_idx, row in enumerate(latest_btn_msg.buttons):
                        for c_idx, btn in enumerate(row):
                            b_txt = btn.text.strip()
                            matched_ep = False
                            if b_txt == str(current_ep) or b_txt == f"{current_ep}-qism" or b_txt == f"[💽] - {current_ep}" or b_txt == f"[{current_ep}] - 💽":
                                matched_ep = True
                            elif re.match(rf'^(\[|\()?\s*{current_ep}\s*(\]|\))?(\s*-\s*qism|\s*qism|\s*💽)?$', b_txt, re.IGNORECASE):
                                matched_ep = True
                            elif btn.data and (btn.data == f"ep_{current_ep}".encode() or btn.data == f"ep:{current_ep}".encode() or btn.data == f"episode_{current_ep}".encode()):
                                matched_ep = True

                            if matched_ep:
                                target_btn_coords = (r_idx, c_idx)
                                break
                        if target_btn_coords:
                            break

                    if target_btn_coords:
                        break

                    # Sahifa navigatsiyasi (⬅️ orqaga yoki ➡️ oldinga)
                    visible_ep_numbers = []
                    next_page_btn = None
                    prev_page_btn = None
                    for r_idx, row in enumerate(latest_btn_msg.buttons):
                        for c_idx, btn in enumerate(row):
                            b_txt = btn.text.strip()
                            b_low = b_txt.lower()
                            if b_txt in ("➡️", "▶️", "»") or "keyingi" in b_low or (btn.data and b"next" in btn.data):
                                next_page_btn = (r_idx, c_idx)
                            elif b_txt in ("⬅️", "◀️", "«") or any(w in b_low for w in ("oldingi", "ortga", "orqaga")) or (btn.data and b"prev" in btn.data):
                                prev_page_btn = (r_idx, c_idx)
                            else:
                                m_num = re.search(r'\b(\d+)\b', b_txt)
                                if m_num:
                                    visible_ep_numbers.append(int(m_num.group(1)))

                    nav_btn = None
                    nav_icon = ""
                    if visible_ep_numbers:
                        min_vis = min(visible_ep_numbers)
                        max_vis = max(visible_ep_numbers)
                        if current_ep < min_vis and prev_page_btn:
                            nav_btn = prev_page_btn
                            nav_icon = "⬅️"
                        elif current_ep > max_vis and next_page_btn:
                            nav_btn = next_page_btn
                            nav_icon = "➡️"

                    if not nav_btn:
                        if next_page_btn and (not visible_ep_numbers or current_ep > max(visible_ep_numbers)):
                            nav_btn = next_page_btn
                            nav_icon = "➡️"
                        elif prev_page_btn:
                            nav_btn = prev_page_btn
                            nav_icon = "⬅️"

                    if nav_btn:
                        logger.info(f"[{current_ep}-qism] Qismlar sahifasi almashtirilmoqda ({nav_icon})...")
                        old_buttons_repr = [[b.text for b in row] for row in (latest_btn_msg.buttons or [])]
                        click_ok, click_wait = await self.safe_click(latest_btn_msg, nav_btn[0], nav_btn[1])
                        if click_wait == -1:
                            logger.info("Oxirgi sahifaga yetildi.")
                            break
                        if click_wait > 0:
                            logger.warning(f"⚠️ Flood wait ({click_wait}s) tufayli sahifa almashtirish to'xtatildi.")
                            break
                        await asyncio.sleep(1.8)
                        try:
                            recent_after = await self.client.get_messages(target_bot, limit=3)
                            for ram in recent_after:
                                if ram.buttons:
                                    latest_btn_msg = ram
                                    if is_video_message(ram) and f"{current_ep}-qism" in (ram.text or ""):
                                        v_msg = ram
                                    break
                        except Exception:
                            pass
                        new_buttons_repr = [[b.text for b in row] for row in (latest_btn_msg.buttons or [])]
                        if old_buttons_repr == new_buttons_repr:
                            await asyncio.sleep(1.2)
                            try:
                                recent_after = await self.client.get_messages(target_bot, limit=3)
                                for ram in recent_after:
                                    if ram.buttons:
                                        latest_btn_msg = ram
                                        break
                            except Exception:
                                pass
                            new_buttons_repr = [[b.text for b in row] for row in (latest_btn_msg.buttons or [])]
                            if old_buttons_repr == new_buttons_repr:
                                logger.info(f"Sahifa o'zgarmadi, qidiruv to'xtatildi.")
                                break
                    else:
                        break

                if not target_btn_coords and not v_msg:
                    consecutive_missing += 1
                    err_msg = f"⚠️ {current_ep}-qism tugmasi botda topilmadi!"
                    logger.warning(err_msg)
                    await self._notify(
                        f"🛑 <b>[Jarayon to'xtatildi]</b> {html.escape(title)}\n"
                        f"⚠️ <b>{target_season_num}-mavsum {current_ep}-qism</b> botda topilmadi!\n"
                        f"Qismlar tartibi buzilmasligi uchun jarayon to'xtatildi."
                    )
                    break

                if not v_msg and target_btn_coords:
                    await self.safe_click(latest_btn_msg, target_btn_coords[0], target_btn_coords[1])
                    await asyncio.sleep(1.8)

                    new_v_msgs = await poll_new_messages(
                        self.client,
                        target_bot,
                        latest_btn_msg.id,
                        timeout=10.0,
                        interval=0.35,
                        condition=lambda msgs: any(m.media and getattr(m.media, "document", None) for m in msgs)
                    )
                    if new_v_msgs:
                        matched_v = next(
                            (
                                m for m in new_v_msgs
                                if (re.search(r'(\d+)\s*[-_]?\s*qism', (m.text or '')) and int(re.search(r'(\d+)\s*[-_]?\s*qism', m.text).group(1)) == current_ep)
                            ),
                            None,
                        )
                        v_msg = matched_v or new_v_msgs[0]
                        latest_btn_msg = v_msg
                    else:
                        recent_check = await self.client.get_messages(target_bot, limit=2)
                        for rcm in recent_check:
                            if rcm.id > latest_btn_msg.id and rcm.media and getattr(rcm.media, "document", None):
                                v_msg = rcm
                                latest_btn_msg = v_msg
                                break

            if not v_msg or not is_video_message(v_msg):
                logger.warning(f"❌ {current_ep}-qism videosi olinmadi!")
                await self._notify(
                    f"🛑 <b>[Jarayon to'xtatildi]</b> {html.escape(title)}\n"
                    f"⚠️ <b>{target_season_num}-mavsum {current_ep}-qism</b> videosi olinmadi!\n"
                    f"Qismlar tartibi buzilmasligi uchun jarayon to'xtatildi."
                )
                break

            if not thread_id and AUTO_TOPIC_CHAT_ID:
                try:
                    topic_title = f"📺 {title[:95]}" + (f" ({year})" if year else "")
                    thread_id = await self._create_topic(chat_id=AUTO_TOPIC_CHAT_ID, title=topic_title)
                    if thread_id:
                        welcome_text = (
                            f"📺 <b>{html.escape(title)}</b> (Anime Serial)" + (f" ({year})" if year else "") + "\n"
                            f"🎭 <b>Janr:</b> {html.escape(meta.get('genres') or genres_text or 'Anime')}\n"
                            f"🔢 <b>Jami qismlar:</b> {total_ep_count} ta\n\n"
                            f"📝 <b>Tavsif:</b>\n<i>{html.escape(meta.get('description') or '')}</i>\n\n"
                            f"⬇️ <i>Qismlar yuklanmoqda...</i>"
                        )
                        poster_to_send = meta.get("poster_url") or item.poster_url
                        if poster_to_send:
                            try:
                                await self.client.send_file(AUTO_TOPIC_CHAT_ID, file=poster_to_send, caption=welcome_text, reply_to=thread_id, parse_mode="html")
                            except Exception:
                                await self.client.send_message(AUTO_TOPIC_CHAT_ID, message=welcome_text, reply_to=thread_id, parse_mode="html")

                        if series_id:
                            async with async_session_factory() as update_session:
                                upd_s = await update_session.get(SeriesModel, series_id)
                                if upd_s:
                                    if upd_s.source_id:
                                        upd_src = await update_session.get(SourceModel, upd_s.source_id)
                                        if upd_src:
                                            upd_src.topic_id = int(thread_id)
                                    else:
                                        new_src = SourceModel(name=title, type="superguruh", chat_id=int(AUTO_TOPIC_CHAT_ID), topic_id=int(thread_id))
                                        update_session.add(new_src)
                                        await update_session.flush()
                                        upd_s.source_id = new_src.id
                                    await update_session.commit()
                except Exception as top_err:
                    logger.warning(f"Topic ochishda xatolik: {top_err}")

            ep_outcome = await self._save_and_publish_anime_episode(
                item=item,
                title=title,
                thread_id=thread_id,
                series_id=series_id,
                season_id=season_id,
                target_season_num=target_season_num,
                current_ep=current_ep,
                total_ep_count=total_ep_count,
                v_msg=v_msg,
                storage_chat=storage_chat,
                downloaded_in_session=downloaded_in_session,
                log_tag="ANITOOB",
                tmdb_meta=meta,
                max_existing_episode=max(existing_episodes_set, default=0),
            )
            if ep_outcome == "vision_unavailable":
                await QueueManager().update_status_async(item.id, "queued", error_message="vision_unavailable: Vision API kvota/tarmoq kutishda")
                return False
            if ep_outcome == "already_exists":
                existing_episodes_set.add(current_ep)
                downloaded_in_session = max(downloaded_in_session, len(existing_episodes_set))
                consecutive_missing = 0
                current_ep += 1
                continue
            if ep_outcome in ("rejected", "error", "retry_skip"):
                failed_ep_count += 1
                break

            downloaded_in_session += 1
            new_uploaded_in_session += 1
            if new_uploaded_in_session == 1 and series_id and not existing_series_id:
                await localize_media_poster_safe(
                    "series",
                    series_id,
                    tmdb_id=meta.get("tmdb_id"),
                    poster_url=meta.get("poster_url") or item.poster_url,
                )
            existing_episodes_set.add(current_ep)
            item.downloaded_episodes = downloaded_in_session
            consecutive_missing = 0
            await QueueManager().update_status_async(
                item.id,
                "published" if (downloaded_in_session >= total_ep_count and not max_episodes and not remaining_target_eps) else "in_progress",
                downloaded_episodes=downloaded_in_session,
                episodes_count=total_ep_count,
            )

            current_ep += 1
            await asyncio.sleep(1.0)

        ok_final, final_status = await self._finalize_anime_series_status(
            item=item,
            thread_id=thread_id,
            series_id=series_id,
            source=None if existing_series_id else locals().get("source"),
            existing_series_id=existing_series_id,
            downloaded_in_session=downloaded_in_session,
            new_uploaded_in_session=new_uploaded_in_session,
            failed_ep_count=failed_ep_count,
            existing_episodes_set=existing_episodes_set,
            total_ep_count=total_ep_count,
            max_episodes=max_episodes,
            log_tag="ANITOOB",
        )
        if not ok_final:
            return False
        await self._notify(
            f"🎉 <b>[Tugatildi]</b> {html.escape(title)}\n"
            f"✅ <b>{target_season_num}-mavsum</b> muvaffaqiyatli yakunlandi ({final_status})!\n"
            f"📦 Saqlangan qismlar: {downloaded_in_session}/{total_ep_count}\n"
            f"📺 Serial kodi: <code>s_{series_id}</code>\n"
            f"💬 Topic ID: <code>{thread_id}</code>"
        )
        return True

    async def run_by_code(self, code: str, target_bot: str = "asilmediabot", max_episodes: Optional[int] = None) -> bool:
        clean_code = str(code).strip()
        self._last_card_msg = None
        self._last_chosen_quality = None
        logger.info("\n" + "="*55)
        logger.info(f"🎬 MODERATOR SIKLI: KOD #{clean_code} | BOT: @{target_bot}")
        logger.info("="*55)

        # 0. Navbatdan ushbu kodga tegishli item bormi tekshiramiz
        qm = QueueManager()
        queued_item = qm.get_item_by_code(clean_code)

        t_bot_lower = str(target_bot).lower()
        # AniToob bot tekshiruvi: faqat maqsadli bot anitoob bo'lsa yoki default asilmedia bo'lib queued_item anitoob bo'lsa
        is_anitoob = t_bot_lower in ("anitoob", "anitoobuz_bot") or (t_bot_lower in ("asilmediabot", "asilmedia") and queued_item and getattr(queued_item, "source", None) in ("anitoob", "anitoobuz_bot"))
        if is_anitoob:
            if queued_item and getattr(queued_item, "source", None) in ("anitoob", "anitoobuz_bot"):
                return await self.run_anitoob_anime(item=queued_item, max_episodes=max_episodes)
            from scraper.anitoob_parser import get_anitoob_catalog
            cat = get_anitoob_catalog()
            c_info = cat.get(clean_code, {})
            c_title = c_info.get("title") or f"AniToob Anime #{clean_code}"
            dummy = QueueItem(
                id=f"anitoob_{clean_code}",
                source="anitoob",
                title=c_title,
                original_title=None,
                year=c_info.get("year"),
                media_type="series",
                url=f"https://t.me/ANITOOBUZ_BOT?start={clean_code}",
                poster_url=c_info.get("poster_url")
            )
            return await self.run_anitoob_anime(item=dummy, max_episodes=max_episodes)

        # Animeelar bot tekshiruvi: faqat maqsadli bot animeelar bo'lsa yoki default asilmedia bo'lib queued_item animeelar bo'lsa
        is_animeelar = t_bot_lower in ("animeelar", "animeelar_bot", "anime") or (t_bot_lower in ("asilmediabot", "asilmedia") and queued_item and getattr(queued_item, "source", None) in ("animeelar", "anime"))
        if is_animeelar:
            if queued_item and getattr(queued_item, "source", None) in ("animeelar", "anime"):
                return await self.run_animeelar_anime(item=queued_item, max_episodes=max_episodes)
            from scraper.animeelar_parser import get_animeelar_catalog
            cat = get_animeelar_catalog()
            c_title = cat.get(clean_code) or f"Animeelar Anime #{clean_code}"
            dummy = QueueItem(
                id=f"animeelar_{clean_code}",
                source="animeelar",
                title=c_title,
                original_title=None,
                year=None,
                media_type="series",
                url=f"https://t.me/Animeelar_Bot?start={clean_code}"
            )
            return await self.run_animeelar_anime(item=dummy, max_episodes=max_episodes)

        # Agar queued_item topilgan bo'lsa, lekin u boshqa manbaga tegishli bo'lsa (masalan Uzmovi kodi berilganida anitoob itemi chiqsa), uni bekor qilamiz
        if queued_item:
            item_src = str(getattr(queued_item, "source", "")).lower()
            if "uzmovi" in t_bot_lower and item_src != "uzmovi":
                queued_item = None
            elif "asil" in t_bot_lower and item_src != "asilmedia":
                queued_item = None

        if queued_item and queued_item.media_type == "series":
            logger.info(f"ℹ️ Kod #{clean_code} navbatda serial sifatida qayd etilgan ('{queued_item.title}'). Serial sikliga yo'naltirilmoqda...")
            return await self.run_single_series(item=queued_item, target_bot=target_bot, max_episodes=max_episodes)

        video_msg = await self._fetch_video(code=clean_code, target_bot=target_bot)
        if not video_msg:
            if self._last_card_msg and self._last_card_msg.buttons:
                has_eps = any(
                    b for row in self._last_card_msg.buttons for b in row
                    if b.text.strip().isdigit() or "qism" in b.text.lower() or "fasl" in b.text.lower() or "mavsum" in b.text.lower()
                    or (getattr(b, "data", None) and b"episodes" in b.data.lower()) or "ko'rish" in b.text.lower()
                )
                if has_eps:
                    logger.info(f"ℹ️ Kod #{clean_code} bot tomonidan serial sifatida aniqlandi. Serial sikliga yo'naltirilmoqda...")
                    raw_text = self._last_card_msg.text or ""
                    caption_title_m = re.search(r'🎬\s*([^\n\r–]+)', raw_text)
                    raw_title = caption_title_m.group(1).strip() if caption_title_m else f"Serial #{clean_code}"
                    raw_title = clean_movie_title(raw_title)

                    caption_year = None
                    year_m = re.search(r'Yil:\s*(\d{4})', raw_text, re.I)
                    if year_m:
                        caption_year = int(year_m.group(1))

                    series_item = queued_item or QueueItem(
                        id=f"{target_bot.lower()}_{clean_code}",
                        source="asilmedia" if "asil" in target_bot.lower() else "uzmovi",
                        source_id=clean_code,
                        title=raw_title,
                        year=caption_year,
                        media_type="series"
                    )
                    return await self.run_single_series(item=series_item, target_bot=target_bot, max_episodes=max_episodes)

            logger.warning(f"❌ Kod #{clean_code} bo'yicha botdan video olinmadi.")
            return False

        caption = video_msg.text or ""
        caption_title_m = re.search(r'🎬\s*([^\n\r–]+)', caption)
        raw_title = caption_title_m.group(1).strip() if caption_title_m else f"Film #{clean_code}"
        raw_title = clean_movie_title(raw_title)

        caption_year = None
        year_m = re.search(r'Yil:\s*(\d{4})', caption, re.I)
        if year_m:
            caption_year = int(year_m.group(1))
        else:
            year_fallback = re.search(r'\b(19\d{2}|20\d{2})\b', caption)
            if year_fallback:
                caption_year = int(year_fallback.group(1))

        item = queued_item or QueueItem(
            id=f"{target_bot.lower()}_{clean_code}",
            source="asilmedia" if "asil" in target_bot.lower() else "uzmovi",
            title=raw_title,
            year=caption_year,
            media_type="movie"
        )

        return await self._process_pipeline(item=item, video_msg=video_msg, target_bot=target_bot, card_msg=self._last_card_msg)

    async def _process_pipeline(
        self,
        item: QueueItem,
        video_msg: Message,
        target_bot: str,
        card_msg: Optional[Message] = None,
        extra_parts: Optional[List[Tuple[int, Any, Optional[str]]]] = None,
        primary_part_number: Optional[int] = None,
        primary_quality: Optional[str] = None,
    ) -> bool:
        card_text = card_msg.text if (card_msg and card_msg.text) else ""
        full_context_caption = card_text or video_msg.text or ""

        caption_title_m = re.search(r'🎬\s*([^\n\r–]+)', full_context_caption)
        caption_title = clean_movie_title(caption_title_m.group(1)) if caption_title_m else clean_movie_title(item.title)

        caption_year = item.year
        year_m = re.search(r'Yil:\s*(\d{4})', full_context_caption, re.I)
        if year_m:
            caption_year = int(year_m.group(1))
        elif not caption_year:
            year_fallback = re.search(r'\b(19\d{2}|20\d{2})\b', full_context_caption)
            if year_fallback:
                caption_year = int(year_fallback.group(1))

        # Dublikat tekshiruvi (video sarlavhasi bo'yicha)
        dup_check = await self.dup_checker.check(
            title=caption_title or item.title,
            year=caption_year,
            original_title=item.original_title,
            media_type=item.media_type,
            url=getattr(item, "url", None)
        )
        if dup_check.match_type == "possible_duplicate":
            QueueManager().update_status(item.id, "needs_review", error_message=dup_check.reason or "possible_duplicate")
            return False
        if dup_check.is_duplicate:
            logger.warning(
                f"⚠️ [DUBLIKAT] '{caption_title}' bazada mavjud: "
                f"[{dup_check.matched_type}] '{dup_check.matched_title}' "
                f"(ID: {dup_check.matched_id}, Kod: {dup_check.matched_code}). O'tkazib yuborildi."
            )
            QueueManager().update_status(
                item.id,
                "already_exists",
                error_message=f"Bazada mavjud: {dup_check.reason} (ID: {dup_check.matched_id})"
            )
            return False

        # ── 1. AI (Gemini Vision + vision_gate + Matn) + TMDb boyitish ──
        logger.info("ℹ️ 1-QADAM: Kino ma'lumotlari AI (Gemini Vision) + TMDb orqali shakllantirilmoqda...")
        v_frames = []
        vg_movie_res = {}
        try:
            v_frames = await self.verifier.extract_frames_from_message(self.client, video_msg, num_frames=3, chunk_size_mb=12)
            if v_frames:
                vg_movie_res = await self.verifier.verify_content(
                    frames_b64=v_frames,
                    expected_title=caption_title or item.title,
                    expected_type="movie",
                ) or {}
        except Exception as vf_err:
            logger.debug(f"Could not extract frames for enrich_movie_smart: {vf_err}")
        v_fname = getattr(getattr(video_msg, "file", None), "name", None)
        meta = await enrich_movie_smart(
            raw_title=caption_title or item.title,
            year=caption_year or getattr(item, "year", None),
            original_title=getattr(item, "original_title", None),
            source_poster=item.poster_url,
            source_desc=card_text or None,
            caption=full_context_caption,
            item_url=item.url,
            media_type=getattr(item, "media_type", "movie"),
            tmdb_id=getattr(item, "tmdb_id", None),
            video_frames_b64=v_frames,
            video_filename=v_fname,
            target_duration_sec=extract_message_duration(video_msg),
            vision_gate={
                "detected_title": vg_movie_res.get("detected_title"),
                "confidence": vg_movie_res.get("confidence", "HIGH"),
                "frames_b64": v_frames,
                "filename": v_fname,
            },
        )

        # M6: Tur (movie/series/anime) regex'dan emas: TMDb natijasi + donor tarkibi bo'yicha. Ziddiyat bo'lsa needs_review.
        tmdb_ctype = meta.get("tmdb_content_type")
        if tmdb_ctype == "tv":
            logger.warning(f"⚠️ [M6 ZIDDIYAT]: Donor bitta film berdi, ammo TMDb 'tv' (serial) qaytardi ('{item.title}') -> needs_review")
            QueueManager().update_status(item.id, "needs_review", error_message="media_type_conflict:donor=movie,tmdb=tv")
            return False

        title = meta["title"]
        year = meta["release_year"]
        year_str = f" ({year})" if year else ""

        # Qayta dublikat tekshiruvi (boyitilgandan so'ng aniqlangan toza nom va TMDb ID bo'yicha)
        sec_dup = await self.dup_checker.check(
            title=title,
            year=year,
            original_title=meta.get("original_title"),
            media_type="movie",
            tmdb_id=meta.get("tmdb_id"),
            url=getattr(item, "url", None)
        )
        if sec_dup.match_type == "possible_duplicate":
            QueueManager().update_status(item.id, "needs_review", error_message=sec_dup.reason or "possible_duplicate")
            return False
        if sec_dup.is_duplicate:
            logger.warning(
                f"⚠️ [DUBLIKAT (boyitishdan so'ng)] '{title}' bazada mavjud: "
                f"[{sec_dup.matched_type}] '{sec_dup.matched_title}' (ID: {sec_dup.matched_id}). O'tkazib yuborildi."
            )
            QueueManager().update_status(
                item.id,
                "already_exists",
                error_message=f"Bazada mavjud: {sec_dup.reason} (ID: {sec_dup.matched_id})"
            )
            return False

        # ── Sifat nazorati (Quality Guard & Autopilot 2.0) ──
        GENERIC_WORDS = {"kino", "film", "serial", "tarjima kino", "premyera", "yangi kino", "noma'lum", "movie"}
        if (title.strip().lower() in GENERIC_WORDS or len(title.strip()) < 3) and item.status != "manually_verified":
            logger.warning(
                f"⚠️ [MODERATSIYA]: '{title}' nomi yetarli emas. Baza va kanal buzilmasligi uchun 'needs_review' holatiga o'tkazildi."
            )
            QueueManager().update_status(
                item.id,
                "needs_review",
                error_message=f"⚠️ Nomi noaniq ('{title}'). Moderatsiya bo'limida to'g'ri nomini kiriting."
            )
            return False

        v_size = 0
        if hasattr(video_msg, "file") and video_msg.file:
            v_size = getattr(video_msg.file, "size", 0) or 0
        elif hasattr(video_msg, "video") and video_msg.video:
            v_size = getattr(video_msg.video, "size", 0) or 0

        if item.status != "manually_verified":
            movie_eval = {
                "id": item.id,
                "title": title,
                "original_title": meta.get("original_title") or title,
                "tmdb_id": meta.get("tmdb_id"),
                "source": getattr(item, "source", "asilmedia") or "asilmedia",
                "poster_url": meta.get("poster_url") or item.poster_url,
                "description": meta.get("description") or "Kinochi tafsilotlari",
                "genres": meta.get("genres") or "Badiiy film",
                "voiceover": meta.get("voiceover") or "O'zbek tilida",
                "file_size": v_size,
                "quality": getattr(item, "quality", "720p") or "720p",
                "media_type": "movie"
            }
            ap_ok, ap_msg, _ = autopilot_engine.process_incoming_media(movie_eval)
            if not ap_ok:
                logger.warning(f"🛡️ [AUTOPILOT 2.0]: Film '{title}' karantinga olindi: {ap_msg}")
                await self.set_queue_status_async(item.id, "needs_review", error_message=f"Karantin: {ap_msg}")
                return False

        # ── 2. Admission Gate pre_check (DB ga yozuv yozilmaydi!) ──
        logger.info(f"ℹ️ 2-QADAM: Admission Gate pre_check: '{title}'...")
        async with async_session_factory() as session:
            pre_ok = await self._validate_and_pre_check(
                session=session,
                kind="movie",
                title=title,
                meta=meta,
                item=item
            )
            if not pre_ok:
                return False

        # ── 3. Private Storage kanalga yuklash va final_check ──
        logger.info(f"ℹ️ 3-QADAM: Video Private Storage kanalga yuklanmoqda...")
        storage_chat = STORAGE_CHANNEL_ID
        storage_caption = (
            f"🍿 <b>{html.escape(title)}</b>\n"
            + (f"📅 <b>Yili:</b> {year}\n" if year else "")
        )
        storage_msg = await self._upload_video_to_chat(
            video_msg=video_msg,
            target_chat=storage_chat,
            reply_to=None,
            caption=storage_caption
        )
        if not storage_msg:
            logger.error("❌ Videoni Storage kanalga yuklab bo'lmadi!")
            item.status = "failed"
            item.error_message = "storage_upload_failed"
            await QueueManager().update_status_async(item.id, "failed", error_message="storage_upload_failed")
            return False

        bot_file_id = None
        try:
            from telethon.utils import pack_bot_file_id
            if storage_msg and storage_msg.media:
                bot_file_id = pack_bot_file_id(storage_msg.media)
        except Exception as e:
            logger.warning(f"Could not pack bot file id: {e}")
        if not bot_file_id and getattr(storage_msg, "id", None):
            bot_file_id = getattr(storage_msg, "file_id", None) or f"tg_file_{storage_msg.id}"

        base_movie_lang = getattr(item, "voiceover", None) or getattr(item, "language", None) or "O'zbekcha"
        if str(base_movie_lang).strip().lower() in ("asosiy", "", "none"):
            base_movie_lang = "O'zbekcha"
        q_tag = getattr(self, "_last_chosen_quality", None) or (getattr(item, "payload", {}) or {}).get("quality_tag") or primary_quality
        movie_lang = format_part_language(primary_part_number, str(base_movie_lang), q_tag)

        actual_duration = extract_message_duration(storage_msg) or extract_message_duration(video_msg)
        if extra_parts:
            actual_duration = (actual_duration or 0) + sum((extract_message_duration(pm) or 0) for _, pm, _ in extra_parts)
        actual_size = (
            getattr(getattr(storage_msg, "file", None), "size", None)
            or getattr(getattr(storage_msg, "video", None), "size", None)
            or v_size
        )
        fin_payload = {
            "telegram_file_id": bot_file_id,
            "storage_channel_message_id": getattr(storage_msg, "id", None),
            "language": movie_lang,
            "part_number": primary_part_number,
            "duration": actual_duration,
            "file_size": actual_size,
        }
        fin_meta = {
            "runtime": meta.get("runtime"),
            "duration": actual_duration,
            "file_size": actual_size,
        }
        from scraper.telegram_channel_parser import classify_movie_runtime_fit

        dur_minutes = (float(actual_duration) / 60.0) if actual_duration else None
        rt_fit = classify_movie_runtime_fit(dur_minutes, meta.get("runtime"))
        strict_runtime_vision = False
        if rt_fit == "vision_fallback":
            fin_meta["runtime_tolerance_percent"] = 30
            strict_runtime_vision = True
        src_name = str(getattr(item, "source", "scraper") or "scraper").lower()
        src_id = str(getattr(item, "source_id", None) or str(getattr(item, "id", "")).replace(f"{src_name}_", ""))
        unified_source_key = f"{src_name}:{src_id}"

        is_valid, defects = final_check("movie", fin_payload, fin_meta)
        if is_valid:
            v_ok, v_err = await verify_autopilot_media_vision(
                client=self.client,
                verifier=self.verifier,
                storage_msg=storage_msg,
                title=title,
                kind="movie",
                num_frames=3,
                chunk_size_mb=12,
                pre_extracted_frames=v_frames or None,
                pre_verified_result=vg_movie_res or None,
                strict_identity=strict_runtime_vision,
            )
            if not v_ok:
                if (v_err or "").startswith("vision_unavailable:"):
                    logger.warning(f"⏸️ Vision Gate film uchun vaqtincha mavjud emas ('{title}'): {v_err} -> queued")
                    await delete_storage_message_safe(self.client, storage_chat, getattr(storage_msg, "id", None))
                    await QueueManager().update_status_async(item.id, "queued", error_message=(v_err or "vision_unavailable")[:300])
                    return False
                is_valid = False
                defects = [{"code": "vision_content_mismatch", "defect": "vision_content_mismatch", "message": v_err}]
                if self.notify_user:
                    await self._notify(
                        f"🛑 <b>Vision Gate Film Chalkashligini Fosh Qildi!</b>\n"
                        f"🎬 <b>Film:</b> {title}\n"
                        f"⚠️ <b>Sabab:</b> {v_err}\n"
                        f"🚫 Film rad etildi va bazaga kiritilmadi."
                    )
        if not is_valid:
            logger.warning(f"🛑 Admission Gate final_check rad etildi ('{title}'): {defects}")
            async with async_session_factory() as session:
                await record_rejection(
                    session=session,
                    media_type="movie",
                    source=src_name,
                    source_key=unified_source_key,
                    title=title,
                    payload=fin_payload,
                    defects=defects,
                    media_id=None,
                )
                await session.commit()
            await delete_storage_message_safe(self.client, storage_chat, getattr(storage_msg, "id", None))
            defect_names = ",".join((d.get("defect") or d.get("code") or "unknown") for d in defects)
            item.status = "rejected"
            item.error_message = f"final_check_failed:{defect_names}"
            await QueueManager().update_status_async(item.id, "rejected", error_message=f"final_check_failed:{defect_names}")
            return False

        # ── 4. 'manba' superguruhida Forum Topic ochish va poster/video yuborish ──
        target_chat = AUTO_TOPIC_CHAT_ID
        is_adult = bool(meta.get("is_18_plus", False))
        topic_icon = "🔞" if is_adult else "🎬"
        topic_name = f"{topic_icon} {title}{year_str}"
        logger.info(f"ℹ️ 4-QADAM: Guruhda Forum Topic ochilmoqda: '{topic_name}'...")
        thread_id = await self._create_topic(chat_id=target_chat, title=topic_name)
        if not thread_id:
            logger.error("Topic ochib bo'lmadi!")
            QueueManager().update_status(item.id, "failed", error_message="topic_creation_failed")
            return False
        logger.info(f"✅ Topic muvaffaqiyatli ochildi! Thread ID: {thread_id}")

        target_chat_int = int(target_chat) if (isinstance(target_chat, int) or (isinstance(target_chat, str) and str(target_chat).lstrip('-').isdigit())) else 0
        QueueManager().update_status(
            item.id,
            "in_progress",
            topic_chat_id=target_chat_int,
            topic_id=int(thread_id),
            storage_message_id=int(storage_msg.id),
        )

        rating_str = f"⭐ <b>IMDb:</b> {meta['imdb_rating']}/10\n" if meta.get("imdb_rating") else ""
        director_str = f"🎬 <b>Rejissyor:</b> {html.escape(meta['director'])}\n" if meta.get("director") else ""
        cast_str = f"👥 <b>Aktyorlar:</b> {html.escape(meta['cast'][:120])}...\n" if meta.get("cast") else ""
        trailer_str = f"🍿 <b>Treyler:</b> <a href=\"{meta['trailer_url']}\">YouTube</a>\n" if meta.get("trailer_url") else ""
        adult_prefix = "🔞 <b>18+ Kattalar uchun</b>\n\n" if is_adult else ""

        welcome_text = (
            f"{adult_prefix}🎬 <b>{html.escape(title)}</b>{year_str}\n"
            f"🎭 <b>Janr:</b> {html.escape(meta.get('genres') or 'Tarjima kino')}\n"
            f"{rating_str}{director_str}{cast_str}{trailer_str}"
            f"\n📝 <b>Tavsif:</b>\n<i>{html.escape((meta.get('description') or '')[:400])}...</i>\n\n"
            f"⬇️ <i>Kino videosi shu yerga yuklanmoqda...</i>"
        )
        try:
            poster_to_send = meta.get("poster_url")
            if not poster_to_send and card_msg and getattr(card_msg, "photo", None):
                poster_to_send = card_msg.photo

            if poster_to_send:
                try:
                    await self.client.send_file(
                        target_chat,
                        file=poster_to_send,
                        caption=welcome_text,
                        reply_to=thread_id,
                        parse_mode="html"
                    )
                except Exception as pe:
                    logger.warning(f"Poster yuborishda xatolik: {pe}, matn yuborilmoqda...")
                    await self.client.send_message(
                        target_chat,
                        message=welcome_text,
                        reply_to=thread_id,
                        parse_mode="html"
                    )
            else:
                await self.client.send_message(
                    target_chat,
                    message=welcome_text,
                    reply_to=thread_id,
                    parse_mode="html"
                )
        except Exception as e:
            logger.warning(f"Kirish postini yuborishda xatolik: {e}")

        clean_caption = f"🍿 <b>{title}</b>{year_str}" + (f"\n📌 <b>{primary_part_number}-qism</b>" if primary_part_number else "")
        topic_video_msg = await self._upload_video_to_chat(
            video_msg=storage_msg,
            target_chat=target_chat,
            reply_to=thread_id,
            caption=clean_caption
        )
        if not topic_video_msg:
            logger.error("Videoni Topic ichiga yuklab bo'lmadi!")
            await self._delete_topic_safe(target_chat, thread_id)
            QueueManager().update_status(item.id, "failed", error_message=f"topic_video_upload_failed (topic_id={thread_id})")
            return False

        uploaded_extra: List[Tuple[int, str, str, Any]] = []
        for p_num, p_vmsg, p_q in (extra_parts or []):
            p_cap = f"🍿 <b>{html.escape(title)}</b>\n📌 <b>{p_num}-qism</b>"
            p_smsg = await self._upload_video_to_chat(video_msg=p_vmsg, target_chat=storage_chat, reply_to=None, caption=p_cap)
            if not p_smsg:
                await self._delete_topic_safe(target_chat, thread_id)
                QueueManager().update_status(item.id, "failed", error_message=f"storage_upload_failed_part_{p_num}")
                return False
            p_fid = None
            try:
                from telethon.utils import pack_bot_file_id
                if getattr(p_smsg, "media", None):
                    p_fid = pack_bot_file_id(p_smsg.media)
            except Exception:
                p_fid = None
            p_fid = p_fid or getattr(p_smsg, "file_id", None) or f"tg_file_{p_smsg.id}"
            p_topic = await self._upload_video_to_chat(
                video_msg=p_smsg, target_chat=target_chat, reply_to=thread_id,
                caption=f"🍿 <b>{title}</b>{year_str}\n📌 <b>{p_num}-qism</b>",
            )
            if not p_topic:
                await self._delete_topic_safe(target_chat, thread_id)
                QueueManager().update_status(item.id, "failed", error_message=f"topic_upload_failed_part_{p_num}")
                return False
            uploaded_extra.append((p_num, format_part_language(p_num, str(base_movie_lang), p_q), p_fid, p_smsg))

        # ── 5. M1: Atomik DB tranzaksiya (Movie + MovieTranslation + publish_status='published') ──
        logger.info(f"ℹ️ 5-QADAM: Atomik tranzaksiyada kino va tarjima bazaga yozilmoqda: '{title}'...")
        try:
            async with async_session_factory() as session:
                from app.core.admission_gate import check_file_belongs_to_multiple_titles
                multi_defect = await check_file_belongs_to_multiple_titles(
                    session=session,
                    telegram_file_id=bot_file_id,
                    storage_channel_message_id=storage_msg.id,
                )
                if multi_defect:
                    await record_rejection(
                        session=session,
                        media_type="movie",
                        source=src_name,
                        source_key=unified_source_key,
                        title=title,
                        payload=fin_payload,
                        defects=[multi_defect],
                    )
                    await session.commit()
                    await self._delete_topic_safe(target_chat, thread_id)
                    QueueManager().update_status(item.id, "rejected", error_message="file_belongs_to_multiple_titles")
                    return False

                repo = MovieRepositoryImpl(session)
                service = MovieService(repo)
                created_movie = await service.create_movie(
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
                    runtime=meta.get("runtime"),
                    poster_url=meta.get("poster_url"),
                    trailer_url=meta.get("trailer_url"),
                    category_ids=meta.get("category_ids"),
                    is_18_plus=is_adult,
                    page_ids=resolve_page_ids(item, meta),
                    source_chat_id=target_chat_int,
                    source_topic_id=int(thread_id),
                    source_type=src_name,
                    publish_status="published",
                )
                movie_id = created_movie.id
                movie_code = created_movie.code
                link_kw: Dict[str, Any] = {
                    "language": movie_lang,
                    "telegram_file_id": bot_file_id,
                    "file_size_bytes": int(actual_size) if actual_size else None,
                    "quality": extract_quality_label(q_tag, movie_lang),
                }
                if primary_part_number is not None:
                    link_kw["part_number"] = primary_part_number
                await service.link_movie_video_from_message(movie_id=movie_id, message_id=storage_msg.id, **link_kw)
                for p_num, p_lang, p_fid, p_smsg in uploaded_extra:
                    p_sz = getattr(getattr(p_smsg, "file", None), "size", None) or getattr(getattr(p_smsg, "video", None), "size", None)
                    await service.link_movie_video_from_message(
                        movie_id=movie_id, message_id=p_smsg.id, language=p_lang, telegram_file_id=p_fid, part_number=p_num,
                        file_size_bytes=int(p_sz) if p_sz else None, quality=extract_quality_label(None, p_lang),
                    )
                m_obj = await session.get(MovieModel, movie_id)
                if m_obj:
                    await promote_to_published(
                        session, m_obj,
                        source=src_name,
                        source_key=unified_source_key
                    )
                await maybe_enqueue_smm_for_movie(session, movie_id=movie_id, movie_code=str(movie_code), title=title)
                await maybe_enqueue_channel_announcement(session, media_type="movie", media_id=movie_id)
                await maybe_enqueue_channel_digest(session, media_type="movie", media_id=movie_id)
                await session.commit()
                logger.info(f"🎉 WEBSAYTDA VIDEO TO'LIQ FAOLLASHTIRILDI! ID: {movie_id} | Kod: #{movie_code}")
                await localize_media_poster_safe(
                    "movie",
                    movie_id,
                    tmdb_id=getattr(m_obj, "tmdb_id", None) if m_obj else meta.get("tmdb_id"),
                    poster_url=getattr(m_obj, "poster_url", None) if m_obj else meta.get("poster_url"),
                )
        except Exception as db_err:
            logger.error(f"❌ Atomik DB tranzaksiyada xatolik: {db_err}")
            await self._delete_topic_safe(target_chat, thread_id)
            QueueManager().update_status(
                item.id,
                "failed",
                error_message=f"db_transaction_failed:{db_err} (topic_id={thread_id})"
            )
            return False

        # Dedup keshga darhol qo'shish (5f)
        try:
            if hasattr(self.dup_checker, "record_added"):
                self.dup_checker.record_added(
                    item_id=movie_id,
                    title=title,
                    original_title=meta.get("original_title"),
                    year=year,
                    media_type="movie",
                    code=movie_code,
                    tmdb_id=meta.get("tmdb_id"),
                    url=getattr(item, "url", None),
                )
        except Exception:
            pass

        QueueManager().update_status(
            item.id,
            "published",
            topic_chat_id=target_chat_int,
            topic_id=int(thread_id),
            storage_message_id=int(storage_msg.id),
            media_id=int(movie_id),
        )

        # Keshni tozalash
        try:
            from app.core.cache import delete_cache_pattern
            await delete_cache_pattern("cache:movies:*")
        except Exception:
            pass

        # Topic ichiga tasdiqlash xabari
        confirm_text = (
            f"✅ <b>Kino videosi saqlandi va indekslandi.</b>\n"
            f"🔑 Kod: <code>{movie_code}</code>\n"
            f"🌐 Websaytda onlayn tomosha qilishga tayyor!"
        )
        try:
            await self.client.send_message(
                target_chat,
                message=confirm_text,
                reply_to=thread_id,
                parse_mode="html"
            )
        except Exception:
            pass

        return True

    async def _delete_topic_safe(self, chat_id: Any, topic_id: Optional[int]) -> bool:
        if not chat_id or not topic_id:
            return False
        try:
            peer = await self.client.get_input_entity(chat_id)
            await self.client(DeleteTopicHistoryRequest(peer=peer, top_msg_id=int(topic_id)))
            logger.info(f"🧹 Yaratilgan Topic (ID: {topic_id}) muvaffaqiyatli o'chirildi.")
            return True
        except Exception as e:
            logger.warning(f"Topic (ID: {topic_id}) o'chirishda xatolik: {e}")
            return False

    async def _create_topic(self, chat_id: int, title: str) -> Optional[int]:
        try:
            peer = await self.client.get_input_entity(chat_id)
            r_id = random.randint(1, 2**31 - 1)
            res = await self.client(CreateForumTopicRequest(
                peer=peer,
                title=title[:128],
                random_id=r_id
            ))
            topic_id = None
            for u in getattr(res, 'updates', []):
                if hasattr(u, 'message') and hasattr(u.message, 'id'):
                    topic_id = u.message.id
                    break
                elif hasattr(u, 'id'):
                    topic_id = u.id
            if topic_id:
                cache = getattr(self, "_topic_eps_cache", None)
                if cache is None:
                    cache = {}
                    self._topic_eps_cache = cache
                cache[(str(chat_id), int(topic_id))] = set()
            return topic_id
        except Exception as e:
            logger.error(f"Topic ochishda xatolik: {e}")
            return None


    async def _fetch_video_with_quality_ladder(
        self,
        card_msg: Message,
        bot: str,
        max_file_size_mb: Optional[float] = None
    ) -> Tuple[Optional[Message], str]:
        """
        Sifatlar kaskadi (Quality Ladder):
        4K -> 2K -> 1080p -> 720p -> 480p -> 360p
        Eng yuqori sifatdan boshlab tekshiradi. Agar video hajmi Telegram limitidan
        (2000 MB non-premium, 4000 MB premium) katta bo'lsa, avtomatik bitta pastki sifatga tushadi.
        """
        if max_file_size_mb is None:
            max_file_size_mb = 1980.0

        prefer_max_rank = 720 if "asilmedia" in (bot or "").lower() else None
        ladder = extract_quality_ladder(card_msg.buttons, prefer_max_rank=prefer_max_rank)
        if not ladder:
            for r_idx, row in enumerate(card_msg.buttons or []):
                for c_idx, btn in enumerate(row):
                    if btn.data:
                        ladder.append({
                            "row": r_idx, "col": c_idx, "text": btn.text, "rank": 720, "label": "720p", "btn": btn
                        })
                        break
                if ladder:
                    break

        if not ladder:
            logger.warning(f"[@{bot}] Sifat tugmalari topilmadi!")
            return None, "720p"

        filtered_ladder = [
            q for q in ladder
            if (_parse_button_size_mb(q.get("text", "")) or 0.0) <= max_file_size_mb
        ]
        if filtered_ladder:
            ladder = filtered_ladder
        logger.info(f"[@{bot}] Sifatlar kaskadi (yuqoridan pastga): {[q['label'] for q in ladder]}")

        def is_valid_vid(m):
            if not m or not getattr(m, 'file', None):
                return False
            if m.file.name and m.file.name.lower().endswith(('.mp4', '.mkv', '.avi', '.mov')):
                return True
            if getattr(m, 'video', None) is not None:
                return True
            mime = getattr(getattr(m, 'document', None), 'mime_type', '')
            return bool(mime and mime.startswith('video/'))

        def is_sponsor_msg(m):
            if not m:
                return False
            txt = (m.text or "").lower()
            is_sp = any(w in txt for w in ["obuna bo'ling", "homiy", "kanalga a'zo", "obuna bo'lmagansiz", "obuna talab", "a'zo bo'ling"])
            has_btn = bool(m.buttons and any(any(any(w in b.text.lower() for w in ["tekshirish", "a'zo bo'ldim", "tasdiqlash", "davom etish"]) for b in row) for row in m.buttons))
            return is_sp or has_btn

        def has_vid_or_flood(msgs):
            return any(is_bot_flood_text(vm.text) or is_valid_vid(vm) or is_sponsor_msg(vm) for vm in msgs)

        last_checked_msg_id = card_msg.id
        for q_idx, q_item in enumerate(ladder):
            r_idx, c_idx = q_item["row"], q_item["col"]
            q_label = q_item["label"]
            logger.info(f"🎯 Sifat tanlanmoqda ({q_idx+1}/{len(ladder)}): '{q_label}' ('{q_item['text']}')...")

            quality_click_id = max(card_msg.id, last_checked_msg_id)
            await asyncio.sleep(2.0)
            _, q_flood = await self.safe_click(card_msg, r_idx, c_idx)
            if q_flood > 0:
                await handle_bot_flood_wait(bot, q_flood, context="Sifat bosishda")
                await self.safe_click(card_msg, r_idx, c_idx)

            video_replies = await poll_new_messages(self.client, bot, quality_click_id, timeout=10.0, interval=0.8, condition=has_vid_or_flood)
            v_flood = get_flood_wait_seconds(video_replies)
            if v_flood > 0:
                await handle_bot_flood_wait(bot, v_flood, context="Video kutishda")
                await self.safe_click(card_msg, r_idx, c_idx)
                video_replies = await poll_new_messages(self.client, bot, quality_click_id, timeout=10.0, interval=0.8, condition=has_vid_or_flood)

            valid_vm = None
            for vm in reversed(video_replies):
                if is_valid_vid(vm):
                    valid_vm = vm
                    break

            if not valid_vm:
                async for chk_m in self.client.iter_messages(bot, limit=4):
                    if chk_m.id > quality_click_id and is_valid_vid(chk_m):
                        valid_vm = chk_m
                        break

            if not valid_vm:
                sponsor_msg = next((vm for vm in video_replies if is_sponsor_msg(vm) and not is_valid_vid(vm)), None)
                if not sponsor_msg:
                    async for chk_m in self.client.iter_messages(bot, limit=4):
                        if chk_m.id > quality_click_id and is_sponsor_msg(chk_m) and not is_valid_vid(chk_m):
                            sponsor_msg = chk_m
                            break
                if sponsor_msg:
                    logger.info(f"🛡️ [@{bot}] Sifat tanlashdan so'ng homiy kanal talabi aniqlandi. Ulanmoqda...")
                    unlocked = await self.handle_sponsor_lock(bot, sponsor_msg)
                    if is_valid_vid(unlocked):
                        valid_vm = unlocked
                    else:
                        async for chk_m in self.client.iter_messages(bot, limit=4):
                            if chk_m.id > quality_click_id and is_valid_vid(chk_m):
                                valid_vm = chk_m
                                break

            if valid_vm:
                last_checked_msg_id = max(last_checked_msg_id, valid_vm.id)
                vid_batch = [vm for vm in video_replies if is_valid_vid(vm)]
                if is_split_part_video_message(valid_vm) or any(is_split_part_video_message(vm) for vm in vid_batch):
                    await asyncio.sleep(1.5)
                    async for chk_m in self.client.iter_messages(bot, limit=4):
                        if chk_m.id > last_checked_msg_id:
                            last_checked_msg_id = max(last_checked_msg_id, chk_m.id)
                    logger.warning(
                        f"⚠️ Video '{q_label}' ({valid_vm.file.name or 'part'}) bo'lingan qismli (_part) fayl! "
                        f"Kaskad bo'yicha pastki yaxlit sifatga o'tilmoqda..."
                    )
                    print(f"  ⚠️ Video '{q_label}' bo'lingan (_part) fayl ekan! Pastroq yaxlit sifat sinab ko'rilmoqda...", flush=True)
                    try:
                        refreshed = await self.client.get_messages(bot, ids=card_msg.id)
                        if refreshed and refreshed.buttons:
                            card_msg = refreshed
                    except Exception:
                        pass
                    continue
                size_mb = round((valid_vm.file.size or 0) / (1024 * 1024), 1)
                logger.info(f"🎬 Video keldi: {valid_vm.file.name or 'video.mp4'} ({size_mb} MB) [Sifat: {q_label}]")
                if size_mb <= max_file_size_mb:
                    logger.info(f"✅ Sifat qabul qilindi: {q_label} ({size_mb} MB <= {max_file_size_mb} MB limit)")
                    return valid_vm, q_label
                else:
                    logger.warning(
                        f"⚠️ Video '{q_label}' hajmi ({size_mb} MB) limitdan ({max_file_size_mb} MB) katta! "
                        f"Kaskad bo'yicha pastki sifatga o'tilmoqda..."
                    )
                    print(f"  ⚠️ Video '{q_label}' ({size_mb} MB) {int(max_file_size_mb)}MB limitdan katta! Pastroq sifat sinab ko'rilmoqda...", flush=True)
                    try:
                        refreshed = await self.client.get_messages(bot, ids=card_msg.id)
                        if refreshed and refreshed.buttons:
                            card_msg = refreshed
                    except Exception:
                        pass
                    continue

        logger.warning(f"[@{bot}] Telegram limitiga sig'adigan sifat topilmadi!")
        return None, "720p"

    async def _fetch_kinochilar_video(
        self,
        item: Optional[QueueItem] = None,
        query: str = "",
        year: Optional[int] = None,
        max_file_size_mb: Optional[float] = None
    ) -> Optional[Message]:
        """
        kinochilar.com / @kinochilar_fast_bot orqali kino olish.
        Saytdan olingan start_hash orqali to'g'ridan-to'g'ri /start <hash> yuboradi.
        """
        bot = "kinochilar_fast_bot"
        start_hash = None
        if item:
            start_hash = (item.payload or {}).get("start_hash")
            if not start_hash and getattr(item, "url", None):
                try:
                    from scraper.kinochilar_parser import fetch_kinochilar_start_hash
                    start_hash = fetch_kinochilar_start_hash(item.url)
                except Exception as e:
                    logger.warning(f"Kinochilar start_hash olishda xatolik: {e}")

        if not start_hash:
            logger.warning(f"[@{bot}] Kinochilar start_hash topilmadi ({getattr(item, 'id', query)}) -> needs_review")
            if item:
                item.status = "needs_review"
                item.reason = "missing_start_hash"
                item.error_message = "missing_start_hash"
                try:
                    await QueueManager().update_status_async(item.id, "needs_review", error_message="missing_start_hash")
                except Exception:
                    pass
            return None

        msg_to_send = f"/start {start_hash}"

        logger.info(f"[@{bot}] ga so'rov yuborilmoqda: '{msg_to_send}'...")
        sent = await self.client.send_message(bot, msg_to_send)

        recent_msgs = await poll_new_messages(
            self.client,
            bot,
            sent.id,
            timeout=8.0,
            condition=lambda msgs: any(m.buttons or m.file for m in msgs)
        )

        # Homiy kanallar talabi tekshiruvi
        for m in recent_msgs:
            if m.buttons and any("obuna" in b.text.lower() or "kanal" in b.text.lower() for row in m.buttons for b in row):
                await self.handle_sponsor_lock(bot, m)
                recent_msgs = await poll_new_messages(self.client, bot, sent.id, timeout=8.0)
                break

        card_msg = None
        for m in recent_msgs:
            if m.buttons and extract_quality_ladder(m.buttons):
                card_msg = m
                break
            elif is_video_message(m):
                self._last_chosen_quality = "720p"
                return m

        if not card_msg:
            async for nm in self.client.iter_messages(bot, limit=4):
                if nm.id > sent.id and nm.buttons and extract_quality_ladder(nm.buttons):
                    card_msg = nm
                    break
                elif nm.id > sent.id and is_video_message(nm):
                    self._last_chosen_quality = "720p"
                    return nm

        if not card_msg:
            logger.warning(f"[@{bot}] Sifat tugmalari topilmadi: '{msg_to_send}'")
            return None

        self._last_card_msg = card_msg
        vm, q_name = await self._fetch_video_with_quality_ladder(card_msg, bot, max_file_size_mb=max_file_size_mb)
        self._last_chosen_quality = q_name
        return vm

    async def _fetch_video(
        self,
        item: Optional[QueueItem] = None,
        target_bot: str = "asilmediabot",
        code: Optional[str] = None
    ) -> Optional[Message]:
        self._last_card_msg = None
        self._current_fetch_item = item
        actual_bot = target_bot
        if item and getattr(item, "source", None) == "asilmedia":
            actual_bot = "asilmediabot"
        elif item and getattr(item, "source", None) == "uzmovi":
            actual_bot = "UzmovieTV_Bot"
        elif item and getattr(item, "source", None) == "kinochilar":
            actual_bot = "kinochilar_fast_bot"
        is_uzmovie = "uzmovie" in actual_bot.lower() or (item and getattr(item, "source", None) == "uzmovi")
        is_kinochilar = "kinochilar" in actual_bot.lower() or (item and getattr(item, "source", None) == "kinochilar")

        search_query = ""
        exact_code = str(code).strip() if code else ""
        if not exact_code and item:
            payload_code = (getattr(item, "payload", None) or {}).get("bot_code") or (getattr(item, "payload", None) or {}).get("code")
            if payload_code and str(payload_code).strip().isdigit():
                exact_code = str(payload_code).strip()
            elif getattr(item, "source_id", None) and str(item.source_id).strip().isdigit():
                exact_code = str(item.source_id).strip()
            else:
                id_str = str(getattr(item, "id", "")).strip()
                for pref in ("uzmovi_", "asilmedia_", "kinochilar_"):
                    if id_str.startswith(pref):
                        rem = id_str[len(pref):].strip()
                        if rem.isdigit():
                            exact_code = rem
                        break

        if is_kinochilar:
            return await self._fetch_kinochilar_video(
                item=item,
                query=exact_code or (item.title if item else ""),
                year=item.year if item else None,
                max_file_size_mb=self.allow_local_download_max_mb,
            )

        if is_uzmovie:
            # M3: Sayt ID si kodga ega bo'lmasa needs_review ('no_exact_code'); faqat tg_inline:// bot-inline ruxsat etiladi
            is_bot_inline_item = bool(item and str(getattr(item, "url", "") or "").startswith("tg_inline://"))
            if (not exact_code or not exact_code.isdigit()) and not is_bot_inline_item:
                logger.warning(f"[@UzmovieTV_Bot] Aniq kod topilmadi ({getattr(item, 'id', None)}) -> needs_review ('no_exact_code')")
                if item:
                    item.status = "needs_review"
                    item.reason = "no_exact_code"
                    item.error_message = "no_exact_code"
                    QueueManager().update_status(item.id, "needs_review", error_message="no_exact_code")
                return None
            if not is_uzmovi_bot_code_verified():
                logger.warning(f"[@UzmovieTV_Bot] UZMOVI_BOT_CODE_VERIFIED=False ({getattr(item, 'id', None)}) -> needs_review ('uzmovi_code_unverified')")
                if item:
                    item.status = "needs_review"
                    item.reason = "uzmovi_code_unverified"
                    item.error_message = "uzmovi_code_unverified"
                    QueueManager().update_status(item.id, "needs_review", error_message="uzmovi_code_unverified")
                return None
            return await self._fetch_uzmovie_video(query=exact_code or (getattr(item, "title", None) or ""), code=exact_code, item=item)

        # Asilmedia (faqat asilmedia source uchun)
        if not exact_code:
            logger.warning(f"[@asilmediabot] Aniq kod topilmadi ({getattr(item, 'id', None)}) -> needs_review ('no_exact_code')")
            if item:
                item.status = "needs_review"
                item.reason = "no_exact_code"
                item.error_message = "no_exact_code"
                QueueManager().update_status(item.id, "needs_review", error_message="no_exact_code")
            return None
        return await self._fetch_asilmedia_video(query=exact_code, year=item.year if item else None)

    async def _open_uzmovie_card(
        self,
        bot: str,
        msg: Any,
        has_reply_fn: Any,
        bot_code: str = "",
        item: Optional[QueueItem] = None,
        timeout: float = 12.0,
    ) -> Optional[Message]:
        """Unlock sponsor locks, click watch/quality buttons, and catch new or in-place edited replies."""
        unlocked = await self.handle_sponsor_lock(bot, msg)
        if _is_forwardable_video_msg(unlocked):
            return unlocked
        card = unlocked if unlocked is not None else msg
        if _has_uzmovie_episode_buttons(card):
            if item is not None and bot_code:
                item.payload = {**(getattr(item, "payload", None) or {}), "bot_code": bot_code}
            self._last_card_msg = card
            return None
        btns = getattr(card, "buttons", None)
        if not isinstance(btns, (list, tuple)):
            return None
        for r_i, r_row in enumerate(btns):
            if not isinstance(r_row, (list, tuple)):
                continue
            for c_i, b in enumerate(r_row):
                if not _is_uzmovie_action_button(b):
                    continue
                await card.click(r_i, c_i)
                await asyncio.sleep(1.5)
                if isinstance(getattr(card, "id", None), int):
                    try:
                        upd = await self.client.get_messages(bot, ids=card.id)
                    except Exception:
                        upd = None
                    if isinstance(getattr(upd, "id", None), int) and upd is not card:
                        if _is_forwardable_video_msg(upd):
                            return upd
                        if _has_uzmovie_episode_buttons(upd):
                            if item is not None and bot_code:
                                item.payload = {**(getattr(item, "payload", None) or {}), "bot_code": bot_code}
                            self._last_card_msg = upd
                            return None
                post = await poll_new_messages(self.client, bot, getattr(card, "id", 0) or 0, timeout=timeout, condition=has_reply_fn)
                for pm in post:
                    if _is_forwardable_video_msg(pm):
                        return pm
                    if _has_uzmovie_episode_buttons(pm):
                        if item is not None and bot_code:
                            item.payload = {**(getattr(item, "payload", None) or {}), "bot_code": bot_code}
                        self._last_card_msg = pm
                        return None
                    if isinstance(getattr(pm, "buttons", None), (list, tuple)):
                        self._last_card_msg = pm
                        return None
                self._last_card_msg = card
                return None
        return None

    async def _fetch_uzmovie_video(
        self,
        query: str,
        code: Optional[str] = None,
        item: Optional[QueueItem] = None,
    ) -> Optional[Message]:
        bot = "UzmovieTV_Bot"

        # M3: Faqat aniq raqamli kod, yoki bot-inline navbat elementlari uchun to'g'ridan-to'g'ri inline qidiruv.
        clean_code = str(code or query or "").strip()
        is_bot_inline_item = bool(item and str(getattr(item, "url", "") or "").startswith("tg_inline://"))
        if (not clean_code or not clean_code.isdigit()) and not is_bot_inline_item:
            logger.warning(f"[@{bot}] Uzmovi uchun aniq raqamli kod yo'q ('{clean_code}') -> needs_review ('no_exact_code')")
            if item:
                item.status = "needs_review"
                item.reason = "no_exact_code"
                item.error_message = "no_exact_code"
                QueueManager().update_status(item.id, "needs_review", error_message="no_exact_code")
            return None
        if not is_uzmovi_bot_code_verified():
            logger.warning(f"[@{bot}] UZMOVI_BOT_CODE_VERIFIED=False ('{clean_code}') -> needs_review ('uzmovi_code_unverified')")
            if item:
                item.status = "needs_review"
                item.reason = "uzmovi_code_unverified"
                item.error_message = "uzmovi_code_unverified"
                QueueManager().update_status(item.id, "needs_review", error_message="uzmovi_code_unverified")
            return None

        recent: list[Any] = []
        self._last_donor_reply = ""

        def has_uzmovie_reply(msgs):
            return any(m.file or m.buttons or "topilmadi" in (m.text or "").lower() for m in msgs)

        if clean_code.isdigit():
            logger.info(f"[@{bot}] botiga aniq kod yuborilmoqda: '{clean_code}'...")
            sent = await self.client.send_message(bot, clean_code)
            recent = await poll_new_messages(self.client, bot, sent.id, timeout=6.0, condition=has_uzmovie_reply)
            self._last_donor_reply = " / ".join((m.text or "")[:80] for m in recent) or "javob kelmadi"
        for m in recent:
            if m.file:
                logger.info(f"✅ [@{bot}] dan video muvaffaqiyatli qabul qilindi (Kod #{clean_code})!")
                return m
            elif m.buttons:
                unlocked = await self.handle_sponsor_lock(bot, m)
                if unlocked and unlocked is not m:
                    m = unlocked
                elif unlocked is None:
                    sent = await self.client.send_message(bot, clean_code)
                    retry_msgs = await poll_new_messages(self.client, bot, sent.id, timeout=6.0, condition=has_uzmovie_reply)
                    for rm in retry_msgs:
                        if rm.file:
                            return rm
                        if rm.buttons:
                            m = rm
                            break
                if m.file:
                    return m
                for r_i, r_row in enumerate(m.buttons or []):
                    for c_i, b in enumerate(r_row):
                        b_data = getattr(b, "data", b"") or b""
                        if (b_data and b"episodes" in b_data.lower()) or "ko'rish" in b.text.lower():
                            logger.info(f"[@{bot}] Serial 'Ko'rish' tugmasi bosilmoqda...")
                            await m.click(r_i, c_i)
                            await asyncio.sleep(2.0)
                            upd = await self.client.get_messages(bot, ids=m.id)
                            if upd and upd.buttons:
                                m = upd
                            break
                self._last_card_msg = m
                logger.info(f"[@{bot}] Serial kartasi/tugmalari aniqlandi.")
                return None

        # Sayt ID si (9219) bot kodiga (2451) mos kelmasa, xavfsiz inline qidiruv fallback (title + Vision Gate)
        item_title = (getattr(item, "title", None) or "").strip() if item else ""
        if item_title and hasattr(self.client, "inline_query"):
            try:
                q_words = _uzmovie_word_tokens(item_title)
                results = await self.client.inline_query(bot, item_title)
                if not results:
                    clean_words = [w for w in re.split(r"\s+", re.sub(r"[`'ʻ’‘.,:!?]", " ", item_title)) if len(w) >= 3]
                    short_q = " ".join(clean_words)[:32].strip()
                    if short_q and short_q.lower() != item_title.lower():
                        results = await self.client.inline_query(bot, short_q)
                    if not results and len(clean_words) >= 2:
                        two_words = " ".join(clean_words[:2])
                        if two_words.lower() not in {item_title.lower(), short_q.lower()}:
                            results = await self.client.inline_query(bot, two_words)
                    if not results and q_words:
                        results = await self.client.inline_query(bot, max(q_words, key=len))
                best_res = None
                best_overlap = 0.0
                for res in results or []:
                    r_text = f"{getattr(res, 'title', '') or ''} {getattr(res, 'description', '') or ''}"
                    r_words = _uzmovie_word_tokens(r_text)
                    overlap = len(q_words & r_words) / len(q_words) if q_words else 0.0
                    if overlap >= 0.5 and overlap > best_overlap:
                        best_overlap = overlap
                        best_res = res
                if best_res is not None:
                    pre_top_id = 0
                    if hasattr(self.client, "iter_messages"):
                        try:
                            it = self.client.iter_messages(bot, limit=1)
                            if hasattr(it, "__aiter__"):
                                async for lm in it:
                                    if isinstance(getattr(lm, "id", None), int):
                                        pre_top_id = lm.id
                            elif asyncio.iscoroutine(it):
                                it.close()
                        except Exception:
                            pass
                    clicked = await best_res.click(bot)
                    if _is_forwardable_video_msg(clicked):
                        logger.info(f"✅ [@{bot}] Inline qidiruv orqali video topildi ('{item_title}')!")
                        return clicked
                    if isinstance(getattr(clicked, "id", None), int):
                        try:
                            refetched = await self.client.get_messages(bot, ids=clicked.id)
                            if isinstance(getattr(refetched, "id", None), int) and _is_forwardable_video_msg(refetched):
                                logger.info(f"✅ [@{bot}] Inline xabardan video olindi ('{item_title}')!")
                                return refetched
                        except Exception:
                            pass
                    cand_msgs = [clicked] if clicked is not None else []
                    clicked_raw = str(getattr(clicked, "raw_text", None) or getattr(clicked, "text", "") or "").lower()
                    if not getattr(clicked, "buttons", None) and "kodi" not in _UZ_MD_RE.sub("", clicked_raw):
                        after_click_id = getattr(clicked, "id", None) or pre_top_id or 0
                        cand_msgs.extend(await poll_new_messages(self.client, bot, after_click_id, timeout=4.0, condition=has_uzmovie_reply))
                    for cm in cand_msgs:
                        if _is_forwardable_video_msg(cm):
                            logger.info(f"✅ [@{bot}] Inline javob xabaridan video olindi ('{item_title}')!")
                            return cm
                    m_code_str = _extract_uzmovie_bot_code(cand_msgs, best_res)
                    if m_code_str:
                        sent2 = await self.client.send_message(bot, m_code_str)
                        msgs2 = await poll_new_messages(self.client, bot, sent2.id, timeout=12.0, condition=has_uzmovie_reply)
                        for m2 in msgs2:
                            if _is_forwardable_video_msg(m2):
                                return m2
                            if getattr(m2, "buttons", None):
                                vid2 = await self._open_uzmovie_card(bot, m2, has_uzmovie_reply, bot_code=m_code_str, item=item, timeout=10.0)
                                if vid2 is not None or self._last_card_msg is not None:
                                    return vid2
                            elif (getattr(m2, "text", "") or "").strip():
                                self._last_donor_reply = (getattr(m2, "text", "") or "")[:80]
                    for cm in cand_msgs:
                        if getattr(cm, "buttons", None):
                            vid_c = await self._open_uzmovie_card(bot, cm, has_uzmovie_reply, bot_code=m_code_str, item=item, timeout=10.0)
                            if vid_c is not None or self._last_card_msg is not None:
                                return vid_c
                    self._last_donor_reply = f"{self._last_donor_reply} | inline: video emas"
                elif not results:
                    self._last_donor_reply = f"{self._last_donor_reply} | inline: Hech narsa topilmadi"
                else:
                    self._last_donor_reply = f"{self._last_donor_reply} | inline: mos natija topilmadi"
            except Exception as inl_err:
                self._last_donor_reply = f"{self._last_donor_reply} | inline xato: {str(inl_err)[:60]}"
                logger.warning(f"[@{bot}] Inline qidiruv zaxirasi xatosi: {inl_err}")

        # 3-bosqich: Agar kod ham, inline ham topilmasa — to'g'ridan-to'g'ri nom (title) yuborib qidirish
        if item_title and not self._last_card_msg:
            try:
                logger.info(f"[@{bot}] Kod topilmadi, nom bilan qidirilmoqda: '{item_title}'...")
                sent_t = await self.client.send_message(bot, item_title)
                msgs_t = await poll_new_messages(self.client, bot, sent_t.id, timeout=12.0, condition=has_uzmovie_reply)
                for mt in msgs_t:
                    if _is_forwardable_video_msg(mt):
                        logger.info(f"✅ [@{bot}] Nom bilan qidiruvdan video topildi ('{item_title}')!")
                        return mt
                    if getattr(mt, "buttons", None):
                        unlocked_t = await self.handle_sponsor_lock(bot, mt)
                        if _is_forwardable_video_msg(unlocked_t):
                            return unlocked_t
                        target_m = unlocked_t if unlocked_t is not None else mt
                        mt_txt = str(getattr(target_m, "raw_text", None) or getattr(target_m, "text", "") or "")
                        if "quyidagilardan birini tanlang" in mt_txt.lower():
                            self._last_donor_reply = f"{mt_txt[:60]} {self._last_donor_reply}".strip()
                            continue
                        q_words = _uzmovie_word_tokens(item_title)
                        for r_i, r_row in enumerate(getattr(target_m, "buttons", None) or []):
                            for c_i, b in enumerate(r_row):
                                b_words = _uzmovie_word_tokens(getattr(b, "text", "") or "")
                                if q_words and (len(q_words & b_words) / len(q_words)) >= 0.5:
                                    await target_m.click(r_i, c_i)
                                    await asyncio.sleep(1.5)
                                    post_click = await poll_new_messages(self.client, bot, target_m.id, timeout=10.0, condition=has_uzmovie_reply)
                                    for pm in post_click:
                                        if _is_forwardable_video_msg(pm):
                                            return pm
                                        if getattr(pm, "buttons", None):
                                            vid_p = await self._open_uzmovie_card(bot, pm, has_uzmovie_reply, item=item, timeout=10.0)
                                            if vid_p is not None or self._last_card_msg is not None:
                                                return vid_p
                                            self._last_card_msg = pm
                                            return None
                                    upd_t = await self.client.get_messages(bot, ids=target_m.id)
                                    if upd_t and isinstance(getattr(upd_t, "buttons", None), (list, tuple)):
                                        self._last_card_msg = upd_t
                                        return None
                                    break
                        vid_t = await self._open_uzmovie_card(bot, target_m, has_uzmovie_reply, item=item, timeout=10.0)
                        if vid_t is not None or self._last_card_msg is not None:
                            return vid_t
                        self._last_card_msg = target_m
                        return None
            except Exception as txt_err:
                logger.warning(f"[@{bot}] Nom bilan matnli qidiruv xatosi: {txt_err}")

        if item and "topilmadi" in (self._last_donor_reply or "").lower() and not self._last_card_msg:
            msg_reason = f"not_in_donor_bot | {self._last_donor_reply}"
            item.status = "needs_review"
            item.reason = msg_reason
            item.error_message = msg_reason
            QueueManager().update_status(item.id, "needs_review", error_message=msg_reason)
        return None

    async def _fetch_asilmedia_video(
        self,
        query: str,
        year: Optional[int] = None,
        max_file_size_mb: float = 1980.0
    ) -> Optional[Message]:
        bot = "asilmediabot"
        clean_query = query.split('/')[0].split('|')[0].strip()
        clean_query = re.sub(r'\(.*?\)', '', clean_query).strip()
        clean_query = re.sub(r'^\d+\s+', '', clean_query).strip()

        if clean_query.isdigit():
            msg_to_send = f"/start {clean_query}"
        else:
            msg_to_send = clean_query

        logger.info(f"[@{bot}] ga so'rov yuborilmoqda: '{msg_to_send}'...")
        sent = await self.client.send_message(bot, msg_to_send)

        # 0.35s tezkor poller orqali kutamiz (3.5s qotib turish yo'q)
        recent_msgs = await poll_new_messages(self.client, bot, sent.id, timeout=8.0)
        self._last_donor_reply = " / ".join((m.text or "")[:80] for m in recent_msgs) or "javob kelmadi"

        if not recent_msgs:
            logger.warning(f"[@{bot}] dan javob kelmadi: '{clean_query}'")
            return None

        for idx, m in enumerate(recent_msgs):
            if m.buttons and any(w in (m.text or "").lower() for w in ("obuna", "homiy", "a'zo")):
                unlocked = await self.handle_sponsor_lock(bot, m)
                if unlocked is None:
                    sent = await self.client.send_message(bot, msg_to_send)
                    recent_msgs = await poll_new_messages(self.client, bot, sent.id, timeout=8.0)
                elif unlocked is not m:
                    recent_msgs[idx] = unlocked
                break

        # 1. To'g'ridan-to'g'ri video
        for m in recent_msgs:
            if m.file and m.file.name and m.file.name.endswith(('.mp4', '.mkv', '.avi')):
                logger.info(f"To'g'ridan-to'g'ri video topildi: {m.file.name} ({round(m.file.size/1024/1024, 1)}MB)")
                return m

        # 2. Qidiruv ro'yxati (Search results) yoki Film kartasi
        card_msg = None
        for m in recent_msgs:
            if not m.buttons:
                continue

            if "topildi" in (m.text or "").lower():
                best_btn = None
                target_year_str = str(year) if year else ""
                for row_idx, row in enumerate(m.buttons):
                    for col_idx, btn in enumerate(row):
                        b_text = btn.text.lower()
                        if target_year_str and target_year_str in b_text:
                            best_btn = (row_idx, col_idx, btn.text)
                            break
                        if clean_query.lower() in b_text:
                            best_btn = (row_idx, col_idx, btn.text)
                    if best_btn:
                        break

                if not best_btn and m.buttons and m.buttons[0]:
                    best_btn = (0, 0, m.buttons[0][0].text)

                if best_btn:
                    r_idx, c_idx, b_name = best_btn
                    logger.info(f"Qidiruv natijasidan film tanlanmoqda: '{b_name}'...")
                    click_id = m.id
                    await m.click(r_idx, c_idx)
                    await asyncio.sleep(2.0)
                    def has_card(msgs):
                        return any(nm.buttons and any(b for row in nm.buttons for b in row if any(q in b.text for q in ["1080", "720", "480"])) for nm in msgs)
                    nm_list = await poll_new_messages(self.client, bot, click_id, timeout=8.0, condition=has_card)
                    for nm in nm_list:
                        if nm.buttons and any(b for row in nm.buttons for b in row if any(q in b.text for q in ["1080", "720", "480"])):
                            card_msg = nm
                            break
                    if not card_msg:
                        async for nm in self.client.iter_messages(bot, limit=4):
                            if nm.id > click_id and nm.buttons and any(b for row in nm.buttons for b in row if any(q in b.text for q in ["1080", "720", "480"])):
                                card_msg = nm
                                break
                break

            if any(b for row in m.buttons for b in row if any(q in b.text for q in ["1080", "720", "480"])):
                card_msg = m
                break

        if not card_msg:
            async for nm in self.client.iter_messages(bot, limit=4):
                if nm.id > sent.id and nm.buttons and any(b for row in nm.buttons for b in row if any(q in b.text for q in ["1080", "720", "480"])):
                    card_msg = nm
                    break

        if not card_msg or not card_msg.buttons:
            for m in recent_msgs:
                if m.buttons:
                    has_series_btn = any(b for row in m.buttons for b in row if b.text.strip().isdigit() or "qism" in b.text.lower() or "fasl" in b.text.lower() or "mavsum" in b.text.lower())
                    if has_series_btn:
                        self._last_card_msg = m
                        logger.info(f"[@{bot}] Serial kartasi/tugmalari aniqlandi.")
                        return None
                    has_pending = any("tayyor bo'lganda" in b.text.lower() for row in m.buttons for b in row) or ("yuklanmoqda" in (m.text or "").lower())
                    if has_pending:
                        self._last_unreleased_notice = "Film hali botga yuklanmagan (Tez kunda / 'Tayyor bo'lganda yuboring' holatida)"
                        logger.warning(f"[@{bot}] {self._last_unreleased_notice}")
                        return None
            _btns = [b.text for m in recent_msgs if m.buttons for row in m.buttons for b in row][:8]
            self._last_donor_reply = f"tugmalar: {_btns}" if _btns else self._last_donor_reply
            logger.warning(f"[@{bot}] Film kartasi yoki sifat tugmalari topilmadi. {_btns}")
            return None

        self._last_card_msg = card_msg

        # 2b. Zero-waste Preflight: card_msg asosida TMDb va dublikat tekshiruvi (@asilmediabot sifat tugmasini bosishdan OLDIN)
        cur_item = getattr(self, "_current_fetch_item", None)
        if self.copy_only and cur_item is not None and getattr(cur_item, "status", None) != "manually_verified":
            card_text = getattr(card_msg, "text", None) or ""
            pre_meta = await enrich_movie_smart(
                raw_title=clean_movie_title(cur_item.title) or cur_item.title,
                year=year or getattr(cur_item, "year", None),
                original_title=getattr(cur_item, "original_title", None),
                source_poster=getattr(cur_item, "poster_url", None),
                source_desc=card_text or None,
                caption=card_text,
                item_url=getattr(cur_item, "url", None),
                media_type=getattr(cur_item, "media_type", "movie"),
                tmdb_id=getattr(cur_item, "tmdb_id", None),
            )
            if isinstance(pre_meta, dict):
                if pre_meta.get("tmdb_content_type") == "tv" and getattr(cur_item, "media_type", "movie") == "movie":
                    cur_item.status = "needs_review"
                    QueueManager().update_status(cur_item.id, "needs_review", error_message="media_type_conflict:preflight=movie,tmdb=tv")
                    return None
                if not pre_meta.get("tmdb_id"):
                    logger.warning(f"🛡️ [PREFLIGHT TMDB]: '{cur_item.title}' TMDb topilmadi -> needs_review (@asilmediabot video limiti saqlandi)")
                    cur_item.status = "needs_review"
                    QueueManager().update_status(cur_item.id, "needs_review", error_message="missing_tmdb_id_preflight")
                    return None
                sec_dup = await self.dup_checker.check(
                    title=pre_meta.get("title") or cur_item.title,
                    year=pre_meta.get("release_year") or year,
                    original_title=pre_meta.get("original_title"),
                    media_type="movie",
                    tmdb_id=pre_meta.get("tmdb_id"),
                    url=getattr(cur_item, "url", None),
                )
                if sec_dup.match_type == "possible_duplicate":
                    cur_item.status = "needs_review"
                    QueueManager().update_status(cur_item.id, "needs_review", error_message=sec_dup.reason or "possible_duplicate")
                    return None
                if sec_dup.is_duplicate:
                    cur_item.status = "already_exists"
                    QueueManager().update_status(
                        cur_item.id, "already_exists", error_message=f"Bazada mavjud: {sec_dup.reason} (ID: {sec_dup.matched_id})"
                    )
                    return None

        # 3. Sifatlar kaskadi (Quality Ladder): 4K -> 1080p -> 720p -> 480p
        vm, q_name = await self._fetch_video_with_quality_ladder(card_msg, bot, max_file_size_mb=max_file_size_mb)
        self._last_chosen_quality = q_name
        return vm

    async def _upload_video_to_chat(
        self,
        video_msg: Message,
        target_chat: int,
        reply_to: Optional[int],
        caption: str
    ) -> Optional[Message]:
        """
        Telegram serverlaridan vaqtinchalik yuklab olib, belgilangan chat/topicga yuboradi.
        Diskdagi vaqtinchalik fayl finally: blokida darhol o'chiriladi (0 bayt qoldiq).
        """
        file_path = None
        try:
            # 0. Server-side copy uchun 3980 MB gacha ruxsat (yuklab-yuklash esa max_upload_mb bilan cheklanadi)
            file_bytes = getattr(getattr(video_msg, "file", None), "size", 0) or 0
            if file_bytes > 3980 * 1024 * 1024:
                file_mb = round(file_bytes / 1024 / 1024, 1)
                logger.warning(f"⚠️ Fayl hajmi juda katta ({file_mb} MB > 3980 MB). O'tkazib yuborildi.")
                return None

            peer = await self.client.get_input_entity(target_chat)
            # Server-side copy (juda tez va tejamkor - 1 soniya):
            try:
                media_to_send = getattr(video_msg.media, "document", video_msg.media) if hasattr(video_msg, "media") and video_msg.media else video_msg
                try:
                    sent_msg = await self.client.send_file(
                        peer,
                        file=media_to_send,
                        caption=caption,
                        reply_to=reply_to,
                        supports_streaming=True,
                        parse_mode="html"
                    )
                except Exception:
                    clean_cap = re.sub(r'<[^>]+>', '', caption) if caption else None
                    sent_msg = await self.client.send_file(
                        peer,
                        file=media_to_send,
                        caption=clean_cap,
                        reply_to=reply_to,
                        supports_streaming=True
                    )
                if sent_msg:
                    logger.info("⚡ Server-side nusxalash muvaffaqiyatli bajarildi!")
                    print("⚡ Server-side tezkor nusxalandi!", flush=True)
                    return sent_msg
            except Exception as copy_err:
                logger.info(f"Server-side nusxalab bo'lmadi ({copy_err}), yuklab yuklash usuli bajarilmoqda...")

            if self.copy_only:
                logger.warning("⛔ copy_only rejimi faol: server-side nusxalash bajarilmadi, lokal yuklash bekor qilindi.")
                return None

            max_upload_mb = (
                float(self.allow_local_download_max_mb)
                if self.allow_local_download_max_mb is not None
                else await self.get_max_file_size_mb()
            )
            if file_bytes > max_upload_mb * 1024 * 1024:
                file_mb = round(file_bytes / 1024 / 1024, 1)
                logger.warning(f"⚠️ Fayl hajmi juda katta ({file_mb} MB > {max_upload_mb} MB). Limit tufayli o'tkazib yuborildi.")
                print(f"⚠️ Fayl hajmi juda katta ({file_mb} MB > {max_upload_mb} MB). Limit tufayli o'tkazib yuborildi.", flush=True)
                return None

            # Yuklab yuklash (himoyalangan botlar uchun MTProto yo'li)
            downloads_dir = os.path.join(BASE_DIR, "scraper", "downloads")
            os.makedirs(downloads_dir, exist_ok=True)

            last_logged = [0.0]
            def dl_progress(current, total):
                now = time.time()
                if now - last_logged[0] >= 3.0 or current == total:
                    pct = round(current / total * 100, 1) if total else 0
                    mb_cur = round(current / 1024 / 1024, 1)
                    mb_tot = round(total / 1024 / 1024, 1)
                    logger.info(f"  📥 Yuklab olish: {pct}% ({mb_cur}MB / {mb_tot}MB)")
                    print(f"  📥 Yuklab olish: {pct}% ({mb_cur}MB / {mb_tot}MB)", flush=True)
                    last_logged[0] = now

            logger.info("⚡ Parallel tezkor yuklab olish boshlandi...")
            print("⚡ Katta faylni tezkor yuklab olish boshlandi...", flush=True)
            raw_filename = video_msg.file.name if (video_msg.file and video_msg.file.name) else f"video_{video_msg.id}.mp4"
            target_file_path = os.path.join(downloads_dir, raw_filename)

            try:
                file_path = await fast_download(
                    client=self.client,
                    location_or_msg=video_msg,
                    out_file_path=target_file_path,
                    progress_callback=dl_progress,
                    connection_count=self.mtproto_connection_count,
                    part_size_kb=512
                )
            except Exception as dl_err:
                logger.warning(f"Fast download da xatolik ({dl_err}), standart usulga o'tilmoqda...")
                try:
                    file_path = await self.client.download_media(video_msg, file=downloads_dir, progress_callback=dl_progress)
                except Exception as std_err:
                    logger.error(f"Standart download da ham xatolik: {std_err}")
                    file_path = None

            if not file_path or not os.path.exists(file_path):
                logger.error("Videoni yuklab olib bo'lmadi!")
                return None

            total_mb = round(os.path.getsize(file_path) / 1024 / 1024, 1)
            logger.info(f"⚡ Parallel chatga yuklash boshlandi ({total_mb} MB)...")
            print(f"⚡ Telegramga yuklash boshlandi ({total_mb} MB)...", flush=True)

            last_ul = [0.0]
            def ul_progress(current, total):
                now = time.time()
                if now - last_ul[0] >= 3.0 or current == total:
                    pct = round(current / total * 100, 1) if total else 0
                    mb_cur = round(current / 1024 / 1024, 1)
                    mb_tot = round(total / 1024 / 1024, 1)
                    logger.info(f"  📤 Yuklash: {pct}% ({mb_cur}MB / {mb_tot}MB)")
                    print(f"  📤 Telegramga yuklash: {pct}% ({mb_cur}MB / {mb_tot}MB)", flush=True)
                    last_ul[0] = now

            peer = await self.client.get_input_entity(target_chat)
            sent_msg = None
            try:
                uploaded_input_file = await fast_upload(
                    client=self.client,
                    file_path=file_path,
                    progress_callback=ul_progress,
                    connection_count=self.mtproto_connection_count,
                    part_size_kb=512
                )
                # Original video atributlaridan foydalanish (aniq duration, width, height va streaming saqlanadi):
                if hasattr(video_msg, "document") and video_msg.document and video_msg.document.attributes:
                    attrs = video_msg.document.attributes
                    mime = getattr(video_msg.document, "mime_type", None) or "video/mp4"
                else:
                    attrs, mime = utils.get_attributes(file_path, supports_streaming=True)

                sent_msg = await self.client.send_file(
                    peer,
                    file=uploaded_input_file,
                    attributes=attrs,
                    mime_type=mime,
                    caption=caption,
                    reply_to=reply_to,
                    supports_streaming=True,
                    parse_mode="html"
                )
            except Exception as ul_err:
                logger.warning(f"Fast upload da xatolik ({ul_err}), standart send_file ga o'tilmoqda...")
                sent_msg = await self.client.send_file(
                    peer,
                    file=file_path,
                    caption=caption,
                    reply_to=reply_to,
                    supports_streaming=True,
                    parse_mode="html",
                    progress_callback=ul_progress
                )
            return sent_msg

        except Exception as e:
            logger.error(f"Videoni ko'chirishda xatolik: {e}")
            return None
        finally:
            # QAT'IY TALAB: Diskda hech qanday fayl qolmasligi va tozalanishi
            if file_path and os.path.exists(file_path):
                try:
                    os.remove(file_path)
                    logger.info(f"🧹 Vaqtinchalik fayl diskdan to'liq o'chirildi: {os.path.basename(file_path)}")
                except Exception as del_err:
                    logger.warning(f"Vaqtinchalik faylni o'chirishda xatolik: {del_err}")


async def main_cli():
    import argparse
    parser = argparse.ArgumentParser(description="Telethon Moderator Pipeline")
    parser.add_argument("--code", type=str, default=None, help="Film ID yoki kodi (masalan: 18506)")
    parser.add_argument("--movie", type=str, default=None, help="Film nomi (masalan: Shiddatli Hujum)")
    parser.add_argument("--series", type=str, default=None, help="Serial nomi (masalan: Erta bahor)")
    parser.add_argument("--year", type=int, default=None, help="Film/Serial yili (masalan: 2026)")
    parser.add_argument("--target", type=str, default="asilmedia", help="Target bot (asilmedia yoki uzmovi)")
    parser.add_argument("--max-episodes", type=int, default=None, help="Maksimal yuklanadigan qismlar soni")
    parser.add_argument("--notify-user", type=int, default=1990156236, help="Admin Telegram ID")
    args = parser.parse_args()

    bot_username = TARGET_BOTS.get(args.target, args.target)
    checker = DuplicateChecker()
    await checker.refresh_cache(force=True)

    client = create_telethon_client()
    await client.connect()
    pipeline = TelethonModeratorPipeline(client=client, duplicate_checker=checker, notify_user=args.notify_user)
    try:
        if args.code:
            await pipeline.run_by_code(code=args.code, target_bot=bot_username, max_episodes=args.max_episodes)
        elif args.series:
            item = QueueItem(
                id=f"{args.target}_{int(time.time())}",
                source=args.target,
                title=args.series,
                year=args.year,
                media_type="series"
            )
            await pipeline.run_single_series(item=item, target_bot=bot_username)
        elif args.movie:
            item = QueueItem(
                id=f"{args.target}_{int(time.time())}",
                source=args.target,
                title=args.movie,
                year=args.year,
                media_type="movie"
            )
            await pipeline.run_single_movie(item=item, target_bot=bot_username)
        else:
            print("Iltimos, --movie, --series yoki --code parametrini kiriting.")
    finally:
        await client.disconnect()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    asyncio.run(main_cli())

