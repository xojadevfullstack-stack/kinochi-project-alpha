import html
import logging
import re
import time
import uuid
import asyncio
from dataclasses import dataclass, field
import httpx
from aiogram import Router, F, Bot
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.types import Message
import os
from config import settings
from services.api_client import api_client

router = Router()
logger = logging.getLogger(__name__)
_ACTIVE_FLUSH_TASKS: set[asyncio.Task] = set()


def _register_flush_task(task: asyncio.Task) -> None:
    _ACTIVE_FLUSH_TASKS.add(task)
    task.add_done_callback(_ACTIVE_FLUSH_TASKS.discard)


async def drain_active_flush_tasks(timeout: float = 15.0) -> None:
    """Await in-flight auto_index batch tasks before shutting down the shared HTTP client."""
    pending = [t for t in list(_ACTIVE_FLUSH_TASKS) if not t.done()]
    if not pending:
        return
    try:
        await asyncio.wait_for(asyncio.gather(*pending, return_exceptions=True), timeout=timeout)
    except asyncio.TimeoutError:
        logger.warning("[AUTO_INDEX] Shutdown drain timed out after %.1fs with %d active task(s)", timeout, len(pending))


async def _api_request_resilient(method: str, path: str, **kwargs):
    """Call api_client.client, retrying once via a fresh httpx.AsyncClient if closed during shutdown."""
    client = getattr(api_client, "client", None)
    m_low = method.lower()
    if client is not None and not getattr(client, "is_closed", False):
        try:
            return await getattr(client, m_low)(path, **kwargs)
        except RuntimeError as exc:
            if "client has been closed" not in str(exc).lower():
                raise
    base_url = str(getattr(client, "base_url", None) or getattr(api_client, "base_url", "") or settings.BACKEND_API_URL).rstrip("/")
    raw_headers = getattr(client, "headers", None)
    headers = dict(raw_headers) if raw_headers is not None else {}
    if not headers and getattr(settings, "BOT_API_SECRET", ""):
        headers["X-Bot-Secret"] = settings.BOT_API_SECRET
    async with httpx.AsyncClient(base_url=base_url, timeout=25.0, headers=headers) as tmp_client:
        return await getattr(tmp_client, m_low)(path, **kwargs)


def _parse_int_list(val) -> list[int]:
    if not val:
        return []
    if isinstance(val, str):
        return [int(x.strip()) for x in val.split(",") if x.strip().lstrip("-").isdigit()]
    if isinstance(val, (list, tuple, set)):
        out = []
        for x in val:
            try:
                out.append(int(x))
            except (ValueError, TypeError):
                logger.warning("invalid chat id in config: %r", x)
        return out
    return []


def get_scraper_account_ids(settings_obj=None) -> set[int]:
    """Return configured userbot/scraper account IDs that auto_index must ignore (M4)."""
    cfg = settings_obj or settings
    ids = set(_parse_int_list(getattr(cfg, "SCRAPER_ACCOUNT_IDS", None)))
    env_ids = _parse_int_list(os.environ.get("SCRAPER_ACCOUNT_IDS", ""))
    ids.update(env_ids)
    return ids


def verify_auto_index_scraper_guard(settings_obj=None) -> None:
    """
    M4 Guard: If AUTO_TOPIC_CHAT_ID is in AUTO_INDEX_ALLOWED_CHAT_IDS,
    SCRAPER_ACCOUNT_IDS must be configured and non-empty so scraper/userbot
    messages are never re-indexed by auto_index.
    """
    cfg = settings_obj or settings
    allowed_chats = set(_parse_int_list(getattr(cfg, "AUTO_INDEX_ALLOWED_CHAT_IDS", None)))
    auto_topic_raw = getattr(cfg, "AUTO_TOPIC_CHAT_ID", None) or os.environ.get("AUTO_TOPIC_CHAT_ID")
    if auto_topic_raw is not None and str(auto_topic_raw).strip():
        try:
            auto_topic_id = int(str(auto_topic_raw).strip())
        except ValueError:
            auto_topic_id = None
        if auto_topic_id is not None and auto_topic_id in allowed_chats:
            scraper_ids = get_scraper_account_ids(cfg)
            if not scraper_ids:
                raise RuntimeError(
                    "AUTO_TOPIC_CHAT_ID is inside AUTO_INDEX_ALLOWED_CHAT_IDS, "
                    "but SCRAPER_ACCOUNT_IDS is empty! Configure SCRAPER_ACCOUNT_IDS "
                    "to prevent auto_index from re-indexing scraper uploads (M4)."
                )


def is_scraper_account_message(message: Message, settings_obj=None) -> bool:
    """Check if the message was sent by a scraper/userbot account."""
    scraper_ids = get_scraper_account_ids(settings_obj)
    if not scraper_ids:
        return False
    from_user = getattr(message, "from_user", None)
    if from_user and getattr(from_user, "id", None) in scraper_ids:
        return True
    sender_chat = getattr(message, "sender_chat", None)
    if sender_chat and getattr(sender_chat, "id", None) in scraper_ids:
        return True
    return False


def is_donor_indexed_topic_message(message: Message) -> bool:
    """Ignore archive videos posted into topics by the donor parser (already indexed in DB)."""
    body = (getattr(message, "caption", None) or getattr(message, "text", None) or "").lower()
    return "bazaga avtomatik indekslandi" in body


def _sync_diag_config() -> None:
    try:
        from app.core.bot_status import set_auto_index_config
        set_auto_index_config(
            auto_content_enabled=bool(getattr(settings, "AUTO_CONTENT_ENABLED", False)),
            auto_index_dry_run=bool(getattr(settings, "AUTO_INDEX_DRY_RUN", True)),
            allowed_chat_ids=_parse_int_list(getattr(settings, "AUTO_INDEX_ALLOWED_CHAT_IDS", None)),
            scraper_account_ids=sorted(get_scraper_account_ids()),
            storage_channel_set=bool(getattr(settings, "STORAGE_CHANNEL_ID", None)),
            backend_api_url=str(getattr(settings, "BACKEND_API_URL", "") or ""),
            bot_api_secret_set=bool(getattr(settings, "BOT_API_SECRET", "")),
        )
    except Exception:
        pass


def _record_diag(message: Message | None, decision: str, reason: str) -> None:
    try:
        from app.core.bot_status import record_auto_index_decision
        chat_id = getattr(getattr(message, "chat", None), "id", None)
        topic_id = getattr(message, "message_thread_id", None)
        from_id = getattr(getattr(message, "from_user", None), "id", None)
        record_auto_index_decision(chat_id, topic_id, from_id, decision, reason)
    except Exception:
        pass


verify_auto_index_scraper_guard()
_sync_diag_config()

# Source-based locks to ensure strict sequential processing per channel/topic
source_locks: dict[str, asyncio.Lock] = {}

def get_source_lock(chat_id: int, topic_id: int | None) -> asyncio.Lock:
    key = f"{chat_id}:{topic_id or 0}"
    if key not in source_locks:
        source_locks[key] = asyncio.Lock()
    return source_locks[key]

# Regex patterns for explicit episode number in caption ONLY (no filename matching)
CAPTION_EPISODE_PATTERNS = [
    # 1. '8-qism', '8 qism', '8_qism', '8-seriya', '8 seriya'
    r'(?:^|[^a-zA-Z0-9])(\d{1,3})[\s\-_]*(?:qism|qismi|seriya|seriyasi|chast)\b',
    # 2. 'qism 8', 'qismi 8', 'seriya 8', 'qism: 8', 'chast 8'
    r'\b(?:qism|qismi|seriya|seriyasi|chast)[\s\-_:]*(\d{1,3})\b',
    # 3. S01E08, s1e1, E08, Ep 8, Episode 8
    r'(?:^|[^a-zA-Z0-9])S\d+[\s\-_]*E(\d{1,3})(?:[^a-zA-Z0-9]|$)',
    r'(?:^|[^a-zA-Z0-9])E(?:p(?:isode)?)?\.?\s*(\d{1,3})(?:[^a-zA-Z0-9]|$)',
    # 4. Faqat bitta sondan iborat qisqa xabar: '8'
    r'^\s*(\d{1,3})\s*$',
]

CAPTION_SEASON_PATTERNS = [
    r'(?:^|[^a-zA-Z0-9])(\d{1,3})[\s\-_]*(?:mavsum|fasl|sezon|season)\b',
    r'\b(?:mavsum|fasl|sezon|season)[\s\-_:]*(\d{1,3})\b',
    r'(?:^|[^a-zA-Z0-9])S(\d{1,3})[\s\-_]*E\d+(?:[^a-zA-Z0-9]|$)',
]

def extract_episode_num_from_caption(caption: str | None) -> int | None:
    """Faqatgina caption'dan aniq qism raqamini oladi (file_name tekshirilmaydi)."""
    if not caption:
        return None
    for pat in CAPTION_EPISODE_PATTERNS:
        m = re.search(pat, caption, re.IGNORECASE)
        if m:
            return int(m.group(1))
    return None

def extract_season_num_from_caption(caption: str | None) -> int | None:
    """Caption'dan mavsum raqamini aniqlash."""
    if not caption:
        return None
    for pat in CAPTION_SEASON_PATTERNS:
        m = re.search(pat, caption, re.IGNORECASE)
        if m:
            return int(m.group(1))
    return None

_VIDEO_DOC_EXTENSIONS = (".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v")


def extract_media_info(message: Message) -> tuple[str | None, str | None]:
    """Videodan telegram_file_id va file_name oladi."""
    if message.video:
        return message.video.file_id, message.video.file_name
    elif message.document:
        mime_type = (message.document.mime_type or "").lower()
        file_name = message.document.file_name or ""
        ext_ok = file_name.lower().endswith(_VIDEO_DOC_EXTENSIONS)
        if mime_type.startswith("video/") or (ext_ok and mime_type in ("", "application/octet-stream", "application/x-matroska")):
            return message.document.file_id, message.document.file_name
    return None, None


_BOT_USERNAME_CACHE: dict[str, str] = {}


def _format_duration_uz(seconds: int | None) -> str:
    if not seconds or int(seconds) <= 0:
        return ""
    total_min = int(round(int(seconds) / 60))
    hours, mins = divmod(total_min, 60)
    return f"{hours}s {mins}d" if hours else f"{mins}d"


async def _resolve_bot_username(bot: Bot | None) -> str:
    tok = getattr(bot, "token", None)
    cache_key = str(tok) if isinstance(tok, str) and tok else ""
    if cache_key and cache_key in _BOT_USERNAME_CACHE:
        return _BOT_USERNAME_CACHE[cache_key]
    get_me = getattr(bot, "get_me", None)
    if callable(get_me):
        try:
            me = await get_me()
            uname = (getattr(me, "username", None) or "").strip().lstrip("@")
            if uname:
                if cache_key:
                    _BOT_USERNAME_CACHE[cache_key] = uname
                return uname
        except Exception:
            pass
    cfg_uname = (getattr(settings, "BOT_USERNAME", "") or "MediaPlusOfficialBot").strip().lstrip("@")
    if cfg_uname == "kinochi_mvp_bot":
        cfg_uname = "MediaPlusOfficialBot"
    return cfg_uname


async def _send_indexed_reply(message: Message, text: str) -> None:
    """Send confirmation reply after DB linking succeeded; never trigger false link-error alerts."""
    for attempt in range(2):
        try:
            await message.reply(text, parse_mode="HTML", disable_web_page_preview=True)
            return
        except Exception as err:
            if attempt == 0:
                logger.warning(f"Confirmation reply failed once, retrying: {err}")
                await asyncio.sleep(1.0)
            else:
                logger.warning(f"Confirmation reply failed after retry (item already linked): {err}")


_ROMAN_PART_MAP = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6}
_PART_PATTERNS = (
    re.compile(r"(?:^|[\s._\-\(\[])(\d{1,2})\s*[-_.]?\s*(?:qism|chast|часть)\b", re.IGNORECASE),
    re.compile(r"(?:^|[\s._\-\(\[])(?:part|pt|cd|disc|disk|qism|chast|часть|ч)\.?\s*[-_.]?\s*(\d{1,2})\b", re.IGNORECASE),
    re.compile(r"(?:^|[\s._\-\(\[])p[-_.]?([1-9]\d?)(?=$|[\s._\-\)\]])", re.IGNORECASE),
)
_ROMAN_PART_RE = re.compile(
    r"(?:^|[\s._\-\(\[])(?:part|pt|cd|disc|disk|chast|часть)\.?\s+(vi|iv|v|iii|ii|i)\b",
    re.IGNORECASE,
)


def _extract_media_filename(message: Message) -> str | None:
    vid = getattr(message, "video", None)
    doc = getattr(message, "document", None)
    fname = getattr(vid, "file_name", None) or getattr(doc, "file_name", None)
    return fname if isinstance(fname, str) else None


def extract_movie_part_number(caption: str | None, filename: str | None = None) -> int | None:
    """Extract explicit movie part number (1..20) from caption first, then filename."""
    for raw in (caption, filename):
        if not isinstance(raw, str):
            continue
        text = raw.strip()
        if not text:
            continue
        for pat in _PART_PATTERNS:
            m = pat.search(text)
            if m:
                val = int(m.group(1))
                if 1 <= val <= 20:
                    return val
        rm = _ROMAN_PART_RE.search(text)
        if rm:
            return _ROMAN_PART_MAP[rm.group(1).lower()]
    return None


def assign_movie_batch_parts(messages: list[Message], existing_translations: list[dict] | None) -> list[tuple[Message, int | None]]:
    """Assign part numbers to forwarded movie messages (with or without captions)."""
    trs = existing_translations or []
    existing_parts = {
        int(tr["part_number"])
        for tr in trs
        if tr.get("part_number") is not None and (tr.get("telegram_file_id") or tr.get("storage_channel_message_id"))
    }
    explicit = [
        extract_movie_part_number(getattr(m, "caption", None) or getattr(m, "text", None), _extract_media_filename(m))
        for m in messages
    ]
    if len(messages) == 1:
        if explicit[0] is not None:
            return [(messages[0], explicit[0])]
        if existing_parts:
            return [(messages[0], max(existing_parts) + 1)]
        return [(messages[0], None)]

    used = set(existing_parts) | {p for p in explicit if p is not None}
    next_num = 1
    out: list[tuple[Message, int | None]] = []
    for msg, exp_p in zip(messages, explicit):
        if exp_p is not None:
            out.append((msg, exp_p))
            continue
        while next_num in used:
            next_num += 1
        out.append((msg, next_num))
        used.add(next_num)
        next_num += 1
    return out


def build_movie_indexed_reply(
    movie: dict,
    storage_msg_id: int,
    duration_sec: int | None,
    bot_username: str,
    website_url: str,
    part_number: int | None = None,
) -> str:
    title = html.escape(str(movie.get("title") or "Noma'lum kino"))
    year = movie.get("release_year")
    year_part = f" ({int(year)})" if year else ""
    short_code = str(movie.get("short_code") or "").strip()
    code = str(movie.get("code") or "").strip()
    primary_code = short_code or code or str(movie.get("id") or "")
    code_display = (
        f"<code>{html.escape(short_code)}</code> (<code>{html.escape(code)}</code>)"
        if short_code and code and short_code != code
        else f"<code>{html.escape(primary_code)}</code>"
    )
    meta_parts = []
    dur_txt = _format_duration_uz(duration_sec)
    if dur_txt:
        meta_parts.append(f"⏱ <b>Davomiyligi:</b> {dur_txt}")
    meta_parts.append("💾 <b>Til:</b> O'zbekcha")
    storage_parts = [f"📦 <b>Storage:</b> #{storage_msg_id}"]
    if movie.get("id"):
        storage_parts.append(f"🆔 <b>ID:</b> #{movie['id']}")
    site_base = (website_url or "https://kinochi-project-alpha.vercel.app").rstrip("/")
    links = [f'<a href="https://t.me/{html.escape(bot_username)}?start={html.escape(primary_code)}">Botda ochish</a>']
    if primary_code:
        links.append(f'<a href="{html.escape(site_base)}/movie/{html.escape(primary_code)}">Saytda ko\'rish</a>')
    header = (
        f"✅ <b>Kino ({part_number}-qism) videosi saqlandi va indekslandi.</b>"
        if part_number is not None
        else "✅ <b>Kino videosi saqlandi va indekslandi.</b>"
    )
    return "\n".join([
        header,
        f"🎬 <b>{title}</b>{year_part}",
        f"🔑 <b>Kod:</b> {code_display}",
        "  •  ".join(meta_parts),
        "  •  ".join(storage_parts),
        "🔗 " + "  •  ".join(links),
    ])


def build_series_episode_indexed_reply(
    series: dict,
    season_num: int,
    ep_num: int,
    ep_code: str,
    storage_msg_id: int,
    duration_sec: int | None,
    is_update: bool,
    bot_username: str,
    website_url: str,
) -> str:
    header = (
        f"🔄 <b>{ep_num}-qism</b> videosi yangilandi."
        if is_update
        else f"✅ <b>{ep_num}-qism</b> saqlandi va indekslandi."
    )
    title = html.escape(str(series.get("title") or "Noma'lum serial"))
    sid = series.get("id")
    meta_parts = []
    dur_txt = _format_duration_uz(duration_sec)
    if dur_txt:
        meta_parts.append(f"⏱ <b>Davomiyligi:</b> {dur_txt}")
    meta_parts.append(f"📦 <b>Storage:</b> #{storage_msg_id}")
    site_base = (website_url or "https://kinochi-project-alpha.vercel.app").rstrip("/")
    links = [f'<a href="https://t.me/{html.escape(bot_username)}?start={html.escape(str(ep_code))}">Botda ochish</a>']
    if sid:
        links.append(f'<a href="{html.escape(site_base)}/series/{sid}">Saytda ko\'rish</a>')
    return "\n".join([
        header,
        f"📺 <b>{title}</b> ({season_num}-mavsum)",
        f"🔑 <b>Qism kodi:</b> <code>{html.escape(str(ep_code))}</code>  •  <b>Serial:</b> <code>s_{sid}</code>",
        "  •  ".join(meta_parts),
        "🔗 " + "  •  ".join(links),
    ])


def _format_gate_rejection_reason(resp) -> str:
    """Backend 400 Admission Gate javobidan qisqa sabab matnini ajratadi."""
    try:
        body = resp.json() if callable(getattr(resp, "json", None)) else {}
    except Exception:
        body = {}
    detail = body.get("detail") if isinstance(body, dict) else None
    if isinstance(detail, dict):
        defects = detail.get("defects") or []
        msgs = [str(d.get("message") or d.get("code") or "").strip() for d in defects if isinstance(d, dict)]
        msgs = [m for m in msgs if m]
        if msgs:
            return "; ".join(msgs[:2])
        if detail.get("message"):
            return str(detail["message"])
    elif isinstance(detail, str) and detail.strip():
        return detail.strip()
    return "Admission gate tekshiruvidan o'tmadi"


async def safe_copy_message_with_retry(
    bot: Bot,
    chat_id: int | str,
    from_chat_id: int | str,
    message_id: int,
    caption: str | None = None,
    parse_mode: str | None = "HTML",
    notify_msg: Message | None = None,
    item_label: str = "video",
    max_retries: int = 5
) -> Message:
    """
    Kanalga xabarni nusxalash (copy_message). Telegram Flood control (429 Too Many Requests)
    cheklovi yuz berganda avtomatik kutiladi va qayta uriniladi.
    """
    for attempt in range(max_retries):
        try:
            return await bot.copy_message(
                chat_id=chat_id,
                from_chat_id=from_chat_id,
                message_id=message_id,
                caption=caption,
                parse_mode=parse_mode
            )
        except TelegramRetryAfter as e:
            wait_seconds = max(1, int(e.retry_after)) + 1
            logger.warning(
                f"[FLOOD_CONTROL] Telegram Flood control hit: retry after {wait_seconds}s "
                f"(attempt {attempt + 1}/{max_retries}) for msg_id={message_id}"
            )
            wait_msg = None
            if notify_msg:
                try:
                    wait_msg = await notify_msg.reply(
                        f"⏳ <b>Telegram cheklovi (Flood control):</b> {item_label} Storage kanalga ko'chirilishi uchun "
                        f"Telegram {wait_seconds} soniya tanaffus talab qildi.\n"
                        f"Kutilmoqda, vaqt tugagach yuklash avtomatik davom etadi...",
                        parse_mode="HTML"
                    )
                except Exception as reply_err:
                    logger.debug(f"Flood control xabarini yuborishda xatolik: {reply_err}")

            await asyncio.sleep(wait_seconds)

            if wait_msg:
                try:
                    await wait_msg.delete()
                except Exception as del_err:
                    logger.debug(f"Flood control xabarini o'chirishda xatolik: {del_err}")
        except Exception:
            raise

    raise Exception(f"Telegram flood control cheklovi sababli {max_retries} marta urinishdan so'ng ham yuklab bo'lmadi.")


async def safe_send_message_with_retry(
    bot: Bot,
    chat_id: int | str,
    text: str,
    parse_mode: str | None = "Markdown",
    max_retries: int = 3
):
    for attempt in range(max_retries):
        try:
            return await bot.send_message(chat_id=chat_id, text=text, parse_mode=parse_mode)
        except TelegramRetryAfter as e:
            wait_seconds = max(1, int(e.retry_after)) + 1
            logger.warning(f"[FLOOD_CONTROL] send_message retry after {wait_seconds}s")
            await asyncio.sleep(wait_seconds)
        except Exception:
            raise


async def safe_send_photo_with_retry(
    bot: Bot,
    chat_id: int | str,
    photo: str,
    caption: str | None = None,
    parse_mode: str | None = "Markdown",
    max_retries: int = 3
):
    for attempt in range(max_retries):
        try:
            return await bot.send_photo(chat_id=chat_id, photo=photo, caption=caption, parse_mode=parse_mode)
        except TelegramRetryAfter as e:
            wait_seconds = max(1, int(e.retry_after)) + 1
            logger.warning(f"[FLOOD_CONTROL] send_photo retry after {wait_seconds}s")
            await asyncio.sleep(wait_seconds)
        except Exception:
            raise


async def process_movie_message(message: Message, bot: Bot, movie: dict, part_number: int | None = None):
    telegram_file_id, _ = extract_media_info(message)
    if not telegram_file_id:
        try:
            await message.reply("❌ Yuborilgan fayl video emas yoki video formati qo'llab-quvvatlanmaydi.")
        except Exception as reply_err:
            logger.debug(f"Foydalanuvchiga xato xabarini yuborishda muammo: {reply_err}")
        return

    movie_title = html.escape(movie.get("title") or "Noma'lum kino")
    movie_code = movie.get("code")
    release_year = movie.get("release_year")

    if part_number is None:
        part_number = extract_movie_part_number(
            getattr(message, "caption", None) or getattr(message, "text", None),
            _extract_media_filename(message),
        )

    caption_lines = [f"🍿 <b>{movie_title}</b>"]
    if part_number is not None:
        caption_lines.append(f"📌 <b>{part_number}-qism</b>")
    if movie_code:
        caption_lines.append(f"🔑 <b>Kodi:</b> <code>{movie_code}</code>")
    if release_year:
        caption_lines.append(f"📅 <b>Yili:</b> {release_year}")
    storage_caption = "\n".join(caption_lines)

    # NO OVERWRITES: Agar filmda ayni shu (til, part_number) video mavjud bo'lsa, tashlab yuboramiz
    existing_translations = movie.get("translations", []) or []
    has_video = any(
        tr.get("telegram_file_id") or tr.get("storage_channel_message_id")
        for tr in existing_translations
        if tr.get("language") == "O'zbekcha" and tr.get("part_number") == part_number
    )
    if has_video:
        logger.info(
            f"[AUTO_INDEX DECISION] chat={message.chat.id} topic={message.message_thread_id} msg_id={message.message_id} "
            f"decision=SKIPPED_ALREADY_ATTACHED reason=movie id={movie.get('id')} already has O'zbekcha video translation (part={part_number})"
        )
        return

    # DRY-RUN TEKSHIRUVI: Agar AUTO_INDEX_DRY_RUN True bo'lsa, videoni saqlash va link qilish bajarilmaydi
    if getattr(settings, "AUTO_INDEX_DRY_RUN", True):
        logger.info(
            f"[AUTO_INDEX][DRY_RUN] {message.chat.id} {message.message_thread_id} "
            f"WOULD_INDEX valid movie video for movie_id={movie.get('id')} title='{movie.get('title')}' code={movie_code}"
        )
        return

    # Storage nusxalashdan OLDIN Admission Gate pre-check (runtime_mismatch bo'lsa Storage'ga tashlamaymiz)
    video_duration = getattr(message.video, "duration", None) if message.video else None
    should_precheck = (
        isinstance(video_duration, (int, float))
        and video_duration > 0
        and part_number is None
        and bool(movie.get("tmdb_id"))
        and bool(movie.get("runtime"))
    )
    if should_precheck:
        try:
            pre_payload = {
                "message_id": message.message_id,
                "language": "O'zbekcha",
                "telegram_file_id": telegram_file_id,
                "duration": video_duration,
            }
            pre_resp = await _api_request_resilient(
                "POST",
                f"/movies/{movie['id']}/link-video",
                params={"check_only": "true"},
                json=pre_payload,
            )
            if pre_resp.status_code == 400:
                reason_txt = _format_gate_rejection_reason(pre_resp)
                _record_diag(message, "REJECTED_GATE", reason_txt)
                logger.warning(
                    f"[AUTO_INDEX DECISION] chat={message.chat.id} topic={message.message_thread_id} msg_id={message.message_id} "
                    f"decision=REJECTED_GATE reason={reason_txt}"
                )
                try:
                    await message.reply(f"⚠️ Video qabul qilinmadi: {reason_txt}")
                except Exception as reply_err:
                    logger.debug(f"400 rad etish xabarini yuborishda xatolik: {reply_err}")
                return
            if pre_resp.status_code == 409:
                logger.warning(
                    f"[AUTO_INDEX DECISION] chat={message.chat.id} topic={message.message_thread_id} msg_id={message.message_id} "
                    f"decision=REJECTED_OVERWRITE reason=movie {movie.get('id')} already has video or file attached to another title"
                )
                return
        except Exception as pre_err:
            logger.debug(f"Pre-storage gate check skipped for movie {movie.get('id')}: {pre_err}")

    # Copy video to storage channel with flood control retry
    try:
        storage_msg = await safe_copy_message_with_retry(
            bot=bot,
            chat_id=settings.STORAGE_CHANNEL_ID,
            from_chat_id=message.chat.id,
            message_id=message.message_id,
            caption=storage_caption,
            parse_mode="HTML",
            notify_msg=message,
            item_label="Kino",
            max_retries=5
        )
        storage_msg_id = storage_msg.message_id
    except Exception as e:
        _record_diag(message, "COPY_FAILED", str(e))
        logger.error(f"Cannot copy movie message to storage: {e}")
        try:
            await message.reply(f"❌ Videoni Storage kanalga ko'chirib bo'lmadi: {e}")
        except Exception as reply_err:
            logger.debug(f"Xabar yuborishda xatolik: {reply_err}")
        return

    # Link video to movie
    link_ok = False
    link_payload = {
        "message_id": storage_msg_id,
        "language": "O'zbekcha",
        "telegram_file_id": telegram_file_id,
        "duration": video_duration,
    }
    if part_number is not None:
        link_payload["part_number"] = part_number
    try:
        resp = await _api_request_resilient("POST", f"/movies/{movie['id']}/link-video", json=link_payload)
        if resp.status_code == 400:
            reason_txt = _format_gate_rejection_reason(resp)
            _record_diag(message, "REJECTED_GATE", reason_txt)
            logger.warning(
                f"[AUTO_INDEX DECISION] chat={message.chat.id} topic={message.message_thread_id} msg_id={message.message_id} "
                f"decision=REJECTED_GATE reason={reason_txt}"
            )
            try:
                await message.reply(f"⚠️ Video qabul qilinmadi: {reason_txt}")
            except Exception as reply_err:
                logger.debug(f"400 rad etish xabarini yuborishda xatolik: {reply_err}")
            return
        if resp.status_code == 409:
            logger.warning(
                f"[AUTO_INDEX DECISION] chat={message.chat.id} topic={message.message_thread_id} msg_id={message.message_id} "
                f"decision=REJECTED_OVERWRITE reason=movie {movie.get('id')} already has video or file attached to another title"
            )
            return
        resp.raise_for_status()
        try:
            linked = resp.json()
            if isinstance(linked, dict) and linked.get("id"):
                movie = {**movie, **linked}
        except Exception:
            pass
        link_ok = True
    except Exception as e:
        logger.error(f"Error linking video for movie {movie['id']}: {e}")
        try:
            await message.reply(f"❌ Kino bazaga qo'shildi, lekin videoni ulashda xatolik yuz berdi: {e}")
        except Exception as reply_err:
            logger.debug(f"Xabar yuborishda xatolik: {reply_err}")
        return

    if not link_ok:
        return

    _record_diag(message, "INDEXED_MOVIE", f"code={movie.get('short_code') or movie.get('code')}")
    bot_uname = await _resolve_bot_username(bot)
    reply_html = build_movie_indexed_reply(
        movie=movie,
        storage_msg_id=storage_msg_id,
        duration_sec=video_duration,
        bot_username=bot_uname,
        website_url=getattr(settings, "WEBSITE_URL", "https://kinochi-project-alpha.vercel.app"),
        part_number=part_number,
    )
    await _send_indexed_reply(message, reply_html)

    # Smart Notification for Collection/Franchise subscribers
    try:
        franchise = await api_client.get_movie_franchise_context(movie.get("code", ""))
        if franchise and franchise.get("collection_id"):
            await api_client.notify_collection_new_item(
                collection_id=franchise["collection_id"],
                movie_id=movie.get("id")
            )
    except Exception as col_notif_err:
        logger.debug(f"Collection subscriber notification skipped: {col_notif_err}")


async def process_series_batch(messages: list[Message], bot: Bot, series: dict):
    storage_channel_id = settings.STORAGE_CHANNEL_ID
    if not storage_channel_id:
        logger.warning("STORAGE_CHANNEL_ID is not set.")
        for msg in messages:
            try:
                await msg.reply("❌ STORAGE_CHANNEL_ID sozlanmagan! Videoni saqlab bo'lmaydi.")
            except Exception as reply_err:
                logger.debug(f"Xabar yuborishda xatolik: {reply_err}")
        return

    # DRY-RUN TEKSHIRUVI: Agar AUTO_INDEX_DRY_RUN True bo'lsa, hech qanday mavsum/qism yaratilmaydi
    if getattr(settings, "AUTO_INDEX_DRY_RUN", True):
        for msg in messages:
            explicit_ep = extract_episode_num_from_caption(msg.caption)
            logger.info(
                f"[AUTO_INDEX][DRY_RUN] {msg.chat.id} {msg.message_thread_id} "
                f"WOULD_INDEX valid series episode ep={explicit_ep} for series_id={series.get('id')} title='{series.get('title')}'"
            )
        return

    seasons = series.get("seasons", [])
    
    # Check if any message in batch specifies an explicit season in caption
    target_season_num = None
    for msg in messages:
        s_num = extract_season_num_from_caption(msg.caption)
        if s_num is not None:
            target_season_num = s_num
            break

    season = None
    if target_season_num is not None:
        season = next((s for s in seasons if s.get("season_number") == target_season_num), None)
        if not season:
            try:
                resp = await _api_request_resilient("POST", f"/series/{series['id']}/seasons", json={
                    "series_id": series['id'],
                    "season_number": target_season_num,
                    "title": f"Mavsum {target_season_num}",
                    "status": "ongoing"
                })
                resp.raise_for_status()
                season = resp.json()
                seasons.append(season)
            except Exception as e:
                logger.error(f"Error creating season {target_season_num}: {e}")
                for msg in messages:
                    try:
                        await msg.reply(f"❌ {target_season_num}-mavsumni yaratishda xato: {e}")
                    except Exception as reply_err:
                        logger.debug(f"Xabar yuborishda xatolik: {reply_err}")
                return
    else:
        ongoing_seasons = [s for s in seasons if s.get("status") == "ongoing"]
        if ongoing_seasons:
            season = ongoing_seasons[-1]
        elif seasons:
            season = seasons[-1]
        else:
            # First season creation
            try:
                resp = await _api_request_resilient("POST", f"/series/{series['id']}/seasons", json={
                    "series_id": series['id'],
                    "season_number": 1,
                    "title": "Mavsum 1",
                    "status": "ongoing"
                })
                resp.raise_for_status()
                season = resp.json()
                seasons.append(season)
            except Exception as e:
                logger.error(f"Error creating Season 1: {e}")
                for msg in messages:
                    try:
                        await msg.reply(f"❌ 1-mavsumni yaratishda xato: {e}")
                    except Exception as reply_err:
                        logger.debug(f"Xabar yuborishda xatolik: {reply_err}")
                return

    season_id = season['id']

    # ── BOSQICH A — RESERVE (copy_message'dan OLDIN, hech qanday Telegram network chaqiruvisiz) ──
    reservation_items = []
    for msg in messages:
        explicit_ep = extract_episode_num_from_caption(msg.caption)
        t_file_id, _ = extract_media_info(msg)
        reservation_items.append({
            "source_message_id": msg.message_id,
            "explicit_episode_number": explicit_ep,
            "telegram_file_id": t_file_id,
            "title": f"{explicit_ep}-qism" if explicit_ep else None
        })

    recv_ts = time.time()
    reserved_episodes = await api_client.reserve_episodes(season_id, reservation_items)
    if not reserved_episodes:
        logger.error(f"Failed to reserve episodes for season {season_id}")
        for msg in messages:
            try:
                await msg.reply("❌ Qismlarni DB'da band qilishda tizimli xato yuz berdi.")
            except Exception as reply_err:
                logger.debug(f"Xabar yuborishda xatolik: {reply_err}")
        return

    # Map reserved episodes by source_message_id
    reserved_map = {item["source_message_id"]: item for item in reserved_episodes}

    # Logging: [ORDER_AUDIT] status=RESERVED
    for item in reserved_episodes:
        logger.info(
            f"[ORDER_AUDIT] msg_id={item['source_message_id']} | "
            f"recv_ts={recv_ts:.3f} | "
            f"reserved_ep={item['episode_number']} | "
            f"code={item['display_code']} | "
            f"status=RESERVED"
        )

    # First series/season banner in storage channel
    is_first_series_ep = (len(seasons) == 1 and reserved_episodes and reserved_episodes[0]["episode_number"] == 1 and not reserved_episodes[0].get("is_update"))
    is_first_season_ep = (reserved_episodes and reserved_episodes[0]["episode_number"] == 1 and not reserved_episodes[0].get("is_update"))

    if is_first_series_ep:
        title_str = series.get('title') or "Noma'lum"
        post_caption = f"🎬 *{title_str}*\n\n"
        if series.get('description'):
            post_caption += f"{series.get('description')}\n"
        poster_url = series.get('poster_url')
        try:
            if poster_url:
                await safe_send_photo_with_retry(bot, storage_channel_id, photo=poster_url, caption=post_caption, parse_mode="Markdown")
            else:
                await safe_send_message_with_retry(bot, storage_channel_id, text=post_caption, parse_mode="Markdown")
            await asyncio.sleep(0.3)
        except Exception as e:
            logger.warning(f"Could not send series banner to storage: {e}")
    elif is_first_season_ep:
        season_title = season.get('title') or f"{season.get('season_number', 1)}-mavsum"
        try:
            await safe_send_message_with_retry(bot, storage_channel_id, text=f"📺 *{season_title}*", parse_mode="Markdown")
            await asyncio.sleep(0.3)
        except Exception as e:
            logger.warning(f"Could not send season banner to storage: {e}")

    # ── BOSQICH B — UPLOAD (endi xavfsiz parallel yoki ketma-ket, order bazada band) ──
    s_num = season.get('season_number', 1)
    series_title = html.escape(series.get('title') or '')

    for idx, msg in enumerate(messages):
        reserved_info = reserved_map.get(msg.message_id)
        if not reserved_info:
            continue

        # DUBLIKAT TEKSHIRUVI: Agar qayta forward qilingan xabar bo'lsa, yangi qism yaratmaymiz va qayta yuklamaymiz
        if reserved_info.get("is_duplicate"):
            logger.info(
                f"[AUTO_INDEX DECISION] chat={msg.chat.id} topic={msg.message_thread_id} msg_id={msg.message_id} "
                f"decision=SKIPPED_DUPLICATE reason=re-forwarded duplicate of episode {reserved_info.get('episode_number')} (code={reserved_info.get('display_code')})"
            )
            continue

        ep_num = reserved_info["episode_number"]
        ep_id = reserved_info["id"]
        ep_code = reserved_info.get("code") or reserved_info.get("display_code")
        is_update = reserved_info.get("is_update", False)

        telegram_file_id, _ = extract_media_info(msg)
        if not telegram_file_id:
            try:
                await msg.reply(f"❌ <b>{ep_num}-qism</b>: Yuborilgan fayl video emas.", parse_mode="HTML")
            except Exception as reply_err:
                logger.debug(f"Xabar yuborishda xatolik: {reply_err}")
            continue

        caption_lines = [
            f"🍿 <b>{series_title}</b>",
            f"📌 <b>{s_num}-mavsum, {ep_num}-qism</b>"
        ]
        if ep_code:
            caption_lines.append(f"🔑 <b>Qism kodi:</b> <code>{ep_code}</code>")
        if series.get("id"):
            caption_lines.append(f"📺 <b>Serial kodi:</b> <code>s_{series['id']}</code>")
        if series.get("release_year"):
            caption_lines.append(f"📅 <b>Yili:</b> {series['release_year']}")
        storage_caption = "\n".join(caption_lines)

        # Copy to storage channel with flood control retry
        try:
            copied = await safe_copy_message_with_retry(
                bot=bot,
                chat_id=storage_channel_id,
                from_chat_id=msg.chat.id,
                message_id=msg.message_id,
                caption=storage_caption,
                parse_mode="HTML",
                notify_msg=msg,
                item_label=f"{ep_num}-qism",
                max_retries=5
            )
            storage_msg_id = copied.message_id
        except Exception as e:
            logger.error(f"[ORDER_AUDIT] msg_id={msg.message_id} | status=FAILED | error={e}")
            try:
                await msg.reply(
                    f"⚠️ <b>{ep_num}-qism</b> bazada band qilindi ({ep_code}), lekin videoni Storage kanalga ko'chirishda xatolik: {e}",
                    parse_mode="HTML"
                )
            except Exception as reply_err:
                logger.debug(f"Xabar yuborishda xatolik: {reply_err}")
            continue

        # Link video to reserved episode
        video_duration = getattr(msg.video, "duration", None) if msg.video else None
        ep_link_ok = False
        try:
            resp = await _api_request_resilient("POST", f"/series/episodes/{ep_id}/link-video", json={
                "message_id": storage_msg_id,
                "language": "O'zbekcha",
                "telegram_file_id": telegram_file_id,
                "duration": video_duration
            })
            if resp.status_code == 400:
                reason_txt = _format_gate_rejection_reason(resp)
                logger.warning(
                    f"[AUTO_INDEX DECISION] chat={msg.chat.id} topic={msg.message_thread_id} msg_id={msg.message_id} "
                    f"decision=REJECTED_GATE reason={reason_txt}"
                )
                try:
                    await msg.reply(f"⚠️ <b>{ep_num}-qism</b> qabul qilinmadi: {html.escape(reason_txt)}", parse_mode="HTML")
                except Exception as reply_err:
                    logger.debug(f"400 rad etish xabarini yuborishda xatolik: {reply_err}")
                continue
            if resp.status_code == 409:
                logger.warning(
                    f"[AUTO_INDEX DECISION] chat={msg.chat.id} topic={msg.message_thread_id} msg_id={msg.message_id} "
                    f"decision=REJECTED_OVERWRITE reason=episode {ep_num} already has video or file attached to another title"
                )
                continue
            resp.raise_for_status()
            ep_link_ok = True
        except Exception as e:
            logger.error(f"Error linking video for episode {ep_id}: {e}")
            try:
                await msg.reply(f"❌ <b>{ep_num}-qism</b> videosini ulashda xatolik yuz berdi: {e}", parse_mode="HTML")
            except Exception as reply_err:
                logger.debug(f"Xabar yuborishda xatolik: {reply_err}")

        if ep_link_ok:
            logger.info(
                f"[ORDER_AUDIT] msg_id={msg.message_id} | "
                f"db_write_ts={time.time():.3f} | "
                f"final_ep={ep_num} | "
                f"code={ep_code} | "
                f"status=DB_COMMITTED"
            )
            bot_uname = await _resolve_bot_username(bot)
            ep_reply = build_series_episode_indexed_reply(
                series=series,
                season_num=s_num,
                ep_num=ep_num,
                ep_code=ep_code,
                storage_msg_id=storage_msg_id,
                duration_sec=video_duration,
                is_update=bool(is_update),
                bot_username=bot_uname,
                website_url=getattr(settings, "WEBSITE_URL", "https://kinochi-project-alpha.vercel.app"),
            )
            await _send_indexed_reply(msg, ep_reply)
            if not is_update:
                # Obunachilarga yangi qism chiqqani haqida bildirishnoma yuborish
                try:
                    await api_client.notify_new_episode(
                        series_id=series["id"],
                        season_number=s_num,
                        episode_number=ep_num,
                        display_code=ep_code
                    )
                except Exception as notify_err:
                    logger.warning(f"Failed to notify subscribers: {notify_err}")

        # Throttle between consecutive copies to stay within Telegram rate limits (~20 msgs/min)
        if idx < len(messages) - 1:
            copy_delay = getattr(settings, "AUTO_INDEX_COPY_DELAY_SECONDS", 1.0)
            if copy_delay > 0:
                await asyncio.sleep(copy_delay)

    # Check if season is complete (only if all expected episodes are present)
    expected_count = season.get("episode_count")
    if expected_count and len(reserved_episodes) >= expected_count and season.get("status") != "completed":
        try:
            await _api_request_resilient("PUT", f"/series/seasons/{season_id}", json={
                "season_number": season.get("season_number"),
                "title": season.get("title"),
                "description": season.get("description"),
                "poster_url": season.get("poster_url"),
                "episode_count": expected_count,
                "status": "completed"
            })
        except Exception as e:
            logger.warning(f"Error marking season {season_id} as completed: {e}")



# ── BATCH BUFFER AGGREGATOR & DEBOUNCE ───────────────────────────────────────
DEBOUNCE_IDLE_SECONDS = getattr(settings, "AUTO_INDEX_DEBOUNCE_SECONDS", 2.0)   # Configurable debounce idle timeout
MAX_BATCH_WAIT_SECONDS = 25.0 # Max batch collection window before forced processing

@dataclass
class SourceBatch:
    messages: list[Message] = field(default_factory=list)
    first_arrival: float = 0.0
    timer_task: asyncio.Task | None = None

source_batches: dict[str, SourceBatch] = {}


class _EntityResp:
    """Dry-run keyingi tekshiruvlari uchun .json() beruvchi yengil o'ram."""
    def __init__(self, data: dict):
        self._data = data

    def json(self) -> dict:
        return self._data


async def decide_topic(chat_id: int, topic_id: int) -> tuple[str, dict | None, str]:
    """Topic -> entity qarori (faqat o'qish, hech qachon yozmaydi).

    Qaytaradi: (decision, entity, reason)
    - serial yoki kinoda 409, yoki ikkalasida 200 -> REJECTED_AMBIGUOUS
    - aynan bittasida 200 -> INDEX_SERIES / INDEX_MOVIE
    - ikkalasida 404 -> SKIPPED_NOT_FOUND
    - boshqa status yoki xatolik -> SKIPPED_ERROR
    """
    async def _get(path: str):
        try:
            return await _api_request_resilient("GET", f"{path}?chat_id={chat_id}&topic_id={topic_id}")
        except Exception as e:
            logger.error(f"[AUTO_INDEX] by-source xatosi {path}: {e}")
            return None

    series_resp = await _get("/series/by-source")
    movie_resp = await _get("/movies/by-source")
    s = series_resp.status_code if series_resp is not None else 500
    m = movie_resp.status_code if movie_resp is not None else 500

    if s == 409 or m == 409:
        return "REJECTED_AMBIGUOUS", None, "topic maps to multiple entities in backend"
    if s == 200 and m == 200:
        return "REJECTED_AMBIGUOUS", None, "topic maps to both movie and series"
    if s == 404 and m == 404:
        return "SKIPPED_NOT_FOUND", None, "topic maps to zero entities in backend"
    if s == 200 and m == 404:
        try:
            return "INDEX_SERIES", series_resp.json(), "topic mapped to series"
        except Exception as e:
            return "SKIPPED_ERROR", None, f"series json error: {e}"
    if m == 200 and s == 404:
        try:
            return "INDEX_MOVIE", movie_resp.json(), "topic mapped to movie"
        except Exception as e:
            return "SKIPPED_ERROR", None, f"movie json error: {e}"
    return "SKIPPED_ERROR", None, f"unexpected by-source status series={s} movie={m}"

async def flush_source_batch(source_key: str, bot: Bot, delay: float):
    try:
        if delay > 0:
            await asyncio.sleep(delay)
    except asyncio.CancelledError:
        return

    parts = source_key.split(":")
    chat_id = int(parts[0])
    topic_id = int(parts[1]) if len(parts) > 1 and parts[1] != "0" else None

    # Topic ID majburiy
    if topic_id is None:
        logger.info(
            f"[AUTO_INDEX DECISION] chat={chat_id} topic=None msg_id=N/A "
            f"decision=IGNORED reason=topic_id is None in flush_source_batch"
        )
        source_batches.pop(source_key, None)
        return

    # Allowlist tekshiruvi
    allowed_chats = getattr(settings, "AUTO_INDEX_ALLOWED_CHAT_IDS", []) or []
    if isinstance(allowed_chats, str):
        allowed_chats = [int(x.strip()) for x in allowed_chats.split(",") if x.strip()]
    if chat_id not in allowed_chats:
        logger.info(
            f"[AUTO_INDEX DECISION] chat={chat_id} topic={topic_id} msg_id=N/A "
            f"decision=IGNORED reason=chat_id not in AUTO_INDEX_ALLOWED_CHAT_IDS allowlist"
        )
        source_batches.pop(source_key, None)
        return

    # Kill switch tekshiruvi: agar AUTO_CONTENT_ENABLED o'chirilgan bo'lsa, xabarlar tashlab yuboriladi
    if not getattr(settings, "AUTO_CONTENT_ENABLED", False):
        logger.info(
            f"[AUTO_INDEX DECISION] chat={chat_id} topic={topic_id} msg_id=N/A "
            f"decision=IGNORED reason=AUTO_CONTENT_ENABLED is False (kill switch active)"
        )
        source_batches.pop(source_key, None)
        return

    # Protect batch saving with source-level lock
    lock = get_source_lock(chat_id, topic_id)
    async with lock:
        batch = source_batches.pop(source_key, None)
        if not batch or not batch.messages:
            return

        # 1. Telegram xabarlarini message_id bo'yicha o'sish tartibida saralash (1-qismdan boshlab)
        messages = sorted(batch.messages, key=lambda m: m.message_id)

        # 2. Yagona qaror funksiyasi (dry-run bilan bir xil): serial va kino ikkalasi tekshiriladi
        decision, entity, reason = await decide_topic(chat_id, topic_id)

        if decision not in ("INDEX_SERIES", "INDEX_MOVIE"):
            log_fn = logger.warning if decision in ("REJECTED_AMBIGUOUS", "SKIPPED_ERROR") else logger.info
            for msg in messages:
                _record_diag(msg, decision, reason)
                log_fn(
                    f"[AUTO_INDEX DECISION] chat={chat_id} topic={topic_id} msg_id={msg.message_id} "
                    f"decision={decision} reason={reason}"
                )
            return

        if decision == "INDEX_MOVIE":
            movie = entity
            assigned_parts = assign_movie_batch_parts(messages, movie.get("translations") or [])
            for msg, part_num in assigned_parts:
                _record_diag(msg, "ROUTED_MOVIE", f"movie id={movie.get('id')} part={part_num}")
                logger.info(
                    f"[AUTO_INDEX DECISION] chat={chat_id} topic={topic_id} msg_id={msg.message_id} "
                    f"decision=ROUTED_MOVIE reason=topic mapped to movie id={movie.get('id')} part={part_num}"
                )
                if part_num is not None:
                    await process_movie_message(msg, bot, movie, part_number=part_num)
                else:
                    await process_movie_message(msg, bot, movie)
            return

        series = entity
        # 3. Series uchun qismlarni ketma-ket indekslash
        for msg in messages:
            logger.info(
                f"[AUTO_INDEX DECISION] chat={chat_id} topic={topic_id} msg_id={msg.message_id} "
                f"decision=ROUTED_SERIES reason=topic mapped to series id={series.get('id')}"
            )
        await process_series_batch(messages, bot, series)


async def evaluate_dry_run_decision(message: Message, bot: Bot | None = None) -> tuple[str, str]:
    """
    AUTO_INDEX_DRY_RUN=True bo'lganda to'liq qarorlar zanjirini (decision pipeline) ishga tushiradi:
    1. Allowlist tekshiruvi (AUTO_INDEX_ALLOWED_CHAT_IDS)
    2. Topic mavjudligi tekshiruvi (message_thread_id)
    3. Serial va Kino uchun bir vaqtning o'zida read-only by-source qidiruvi
    4. Admission gate pre-checks (video fayl, davomiylik/qism, overwrite tekshiruvi)
    
    Qaror va sabab log formatida yoziladi:
    [AUTO_INDEX][DRY_RUN] chat topic decision reason
    Hech qachon backendga yoki Telegram storage kanalga yozmaydi.
    """
    chat_id = message.chat.id
    topic_id = message.message_thread_id
    chat_str = str(chat_id)
    topic_str = str(topic_id) if topic_id is not None else "None"

    verify_auto_index_scraper_guard()

    # 0. M4 Guard: Ignore messages from scraper/userbot accounts or already-indexed donor posts
    if is_scraper_account_message(message):
        decision = "IGNORED"
        reason = "scraper_account"
        logger.info(f"[AUTO_INDEX][DRY_RUN] {chat_str} {topic_str} {decision} {reason}")
        return decision, reason
    if is_donor_indexed_topic_message(message):
        return "IGNORED", "donor_already_indexed"

    # 1. Allowlist check
    allowed_chats = getattr(settings, "AUTO_INDEX_ALLOWED_CHAT_IDS", []) or []
    if isinstance(allowed_chats, str):
        allowed_chats = [int(x.strip()) for x in allowed_chats.split(",") if x.strip()]
    if chat_id not in allowed_chats:
        decision = "REJECTED_ALLOWLIST"
        reason = f"chat_id {chat_id} not in AUTO_INDEX_ALLOWED_CHAT_IDS allowlist"
        logger.info(f"[AUTO_INDEX][DRY_RUN] {chat_str} {topic_str} {decision} {reason}")
        return decision, reason

    # 2. Topic check
    if topic_id is None:
        decision = "REJECTED_NO_TOPIC"
        reason = "message has no topic_id (message_thread_id is required)"
        logger.info(f"[AUTO_INDEX][DRY_RUN] {chat_str} {topic_str} {decision} {reason}")
        return decision, reason

    # 3. Yagona qaror funksiyasi (jonli yo'l bilan bir xil)
    topic_decision, entity, topic_reason = await decide_topic(chat_id, topic_id)
    if topic_decision not in ("INDEX_SERIES", "INDEX_MOVIE"):
        logger.info(f"[AUTO_INDEX][DRY_RUN] {chat_str} {topic_str} {topic_decision} {topic_reason}")
        return topic_decision, topic_reason
    series_status = 200 if topic_decision == "INDEX_SERIES" else 404
    movie_status = 200 if topic_decision == "INDEX_MOVIE" else 404
    series_resp = _EntityResp(entity) if topic_decision == "INDEX_SERIES" else None
    movie_resp = _EntityResp(entity) if topic_decision == "INDEX_MOVIE" else None

    # 4. Gate pre-checks
    telegram_file_id, file_name = extract_media_info(message)
    if not telegram_file_id:
        decision = "REJECTED_GATE"
        reason = "file is not a video or unsupported format"
        logger.info(f"[AUTO_INDEX][DRY_RUN] {chat_str} {topic_str} {decision} {reason}")
        return decision, reason

    # Case: Series
    if series_status == 200:
        series = series_resp.json()
        explicit_ep = extract_episode_num_from_caption(message.caption)
        if explicit_ep is None:
            decision = "REJECTED_GATE"
            reason = "cannot extract explicit episode number from caption"
            logger.info(f"[AUTO_INDEX][DRY_RUN] {chat_str} {topic_str} {decision} {reason}")
            return decision, reason

        has_ep_video = False
        for s in series.get("seasons", []) or []:
            for ep in s.get("episodes", []) or []:
                if ep.get("episode_number") == explicit_ep:
                    if ep.get("translations") or ep.get("storage_channel_message_id") or ep.get("telegram_file_id"):
                        has_ep_video = True
                        break
        if has_ep_video:
            decision = "SKIPPED_ALREADY_ATTACHED"
            reason = f"series id={series.get('id')} already has video for episode {explicit_ep} (no overwrite)"
            logger.info(f"[AUTO_INDEX][DRY_RUN] {chat_str} {topic_str} {decision} {reason}")
            return decision, reason

        decision = "WOULD_INDEX"
        reason = f"valid series episode ep={explicit_ep} for series_id={series.get('id')} title='{series.get('title')}'"
        logger.info(f"[AUTO_INDEX][DRY_RUN] {chat_str} {topic_str} {decision} {reason}")
        return decision, reason

    # Case: Movie
    if movie_status == 200:
        movie = movie_resp.json()
        video_duration = getattr(message.video, "duration", None) if message.video else None
        if not video_duration or video_duration <= 0:
            decision = "REJECTED_GATE"
            reason = "duration_unknown"
            logger.info(f"[AUTO_INDEX][DRY_RUN] {chat_str} {topic_str} {decision} {reason}")
            return decision, reason

        existing_translations = movie.get("translations", []) or []
        has_video = any(tr.get("telegram_file_id") or tr.get("storage_channel_message_id") for tr in existing_translations if tr.get("language") == "O'zbekcha")
        if has_video:
            decision = "SKIPPED_ALREADY_ATTACHED"
            reason = f"movie id={movie.get('id')} already has O'zbekcha video translation (no overwrite)"
            logger.info(f"[AUTO_INDEX][DRY_RUN] {chat_str} {topic_str} {decision} {reason}")
            return decision, reason

        expected_runtime = movie.get("duration") or movie.get("runtime")
        if expected_runtime:
            tol_pct = getattr(settings, "MOVIE_RUNTIME_TOLERANCE_PERCENT", 15)
            tol_min = max(expected_runtime * (tol_pct / 100.0), 5.0)
            video_min = video_duration / 60.0
            if abs(video_min - expected_runtime) > tol_min:
                decision = "REJECTED_GATE"
                reason = f"runtime_mismatch: video duration {video_min:.1f}m differs from expected {expected_runtime}m by more than {tol_min:.1f}m"
                logger.info(f"[AUTO_INDEX][DRY_RUN] {chat_str} {topic_str} {decision} {reason}")
                return decision, reason

        decision = "WOULD_INDEX"
        reason = f"valid movie video for movie_id={movie.get('id')} title='{movie.get('title')}' code={movie.get('code')}"
        logger.info(f"[AUTO_INDEX][DRY_RUN] {chat_str} {topic_str} {decision} {reason}")
        return decision, reason

    decision = "UNKNOWN"
    reason = "unhandled dry run state"
    logger.info(f"[AUTO_INDEX][DRY_RUN] {chat_str} {topic_str} {decision} {reason}")
    return decision, reason


async def enqueue_video_message(message: Message, bot: Bot):
    chat_id = message.chat.id
    topic_id = message.message_thread_id

    verify_auto_index_scraper_guard()
    _sync_diag_config()

    # 0. M4 GUARD: Scraper / userbot account va allaqachon indekslangan donor xabarlarini IGNORE qilish
    if is_scraper_account_message(message):
        _record_diag(message, "IGNORED", "scraper_account")
        logger.info(
            f"[AUTO_INDEX DECISION] chat={chat_id} topic={topic_id} msg_id={message.message_id} "
            f"decision=IGNORED reason=scraper_account"
        )
        return
    if is_donor_indexed_topic_message(message):
        _record_diag(message, "IGNORED", "donor_already_indexed")
        return

    # 1. DRY-RUN TEKSHIRUVI: Agar AUTO_INDEX_DRY_RUN True bo'lsa (default True):
    # To'liq qarorlar zanjirini (decision pipeline) bajaramiz, log qilamiz va hech narsa yozmaymiz!
    # Bu AUTO_CONTENT_ENABLED=False bo'lganda ham to'liq ishlaydi.
    if getattr(settings, "AUTO_INDEX_DRY_RUN", True):
        dry_dec, dry_rsn = await evaluate_dry_run_decision(message, bot)
        _record_diag(message, f"DRY_RUN:{dry_dec}", dry_rsn)
        return

    # 2. KILL SWITCH: AUTO_CONTENT_ENABLED tekshiruvi (default False: hech narsa qabul qilinmaydi)
    if not getattr(settings, "AUTO_CONTENT_ENABLED", False):
        _record_diag(message, "IGNORED", "AUTO_CONTENT_ENABLED is False")
        logger.info(
            f"[AUTO_INDEX DECISION] chat={chat_id} topic={topic_id} msg_id={message.message_id} "
            f"decision=IGNORED reason=AUTO_CONTENT_ENABLED is False (kill switch active)"
        )
        return

    # 3. ALLOWLIST: Faqat AUTO_INDEX_ALLOWED_CHAT_IDS ro'yxatidagi chat_id lar qabul qilinadi (default bo'sh = hech narsa olinmaydi)
    allowed_chats = getattr(settings, "AUTO_INDEX_ALLOWED_CHAT_IDS", []) or []
    if isinstance(allowed_chats, str):
        allowed_chats = [int(x.strip()) for x in allowed_chats.split(",") if x.strip()]
    if chat_id not in allowed_chats:
        _record_diag(message, "IGNORED", "chat_id not in AUTO_INDEX_ALLOWED_CHAT_IDS")
        logger.info(
            f"[AUTO_INDEX DECISION] chat={chat_id} topic={topic_id} msg_id={message.message_id} "
            f"decision=IGNORED reason=chat_id not in AUTO_INDEX_ALLOWED_CHAT_IDS allowlist"
        )
        return

    # 4. TOPIC_ID MAJBURIY: Faqat topic_id (message_thread_id) mavjud xabarlar qayta ishlanadi (mavzusiz = ignore)
    if topic_id is None:
        _record_diag(message, "IGNORED", "topic_id is None")
        logger.info(
            f"[AUTO_INDEX DECISION] chat={chat_id} topic=None msg_id={message.message_id} "
            f"decision=IGNORED reason=message has no topic_id (message_thread_id is required)"
        )
        return

    source_key = f"{chat_id}:{topic_id}"
    _record_diag(message, "BUFFERED", source_key)
    logger.info(
        f"[AUTO_INDEX DECISION] chat={chat_id} topic={topic_id} msg_id={message.message_id} "
        f"decision=BUFFERED reason=message enqueued into source buffer"
    )

    now = time.time()
    batch = source_batches.get(source_key)
    if not batch:
        batch = SourceBatch(first_arrival=now)
        source_batches[source_key] = batch

    batch.messages.append(message)

    elapsed = now - batch.first_arrival
    if elapsed >= MAX_BATCH_WAIT_SECONDS:
        # Max window reached: flush immediately
        if batch.timer_task and not batch.timer_task.done():
            batch.timer_task.cancel()
        batch.timer_task = asyncio.create_task(flush_source_batch(source_key, bot, delay=0.0))
        _register_flush_task(batch.timer_task)
    else:
        # Reset debounce timer
        if batch.timer_task and not batch.timer_task.done():
            batch.timer_task.cancel()
        remaining_max = MAX_BATCH_WAIT_SECONDS - elapsed
        debounce_idle = getattr(settings, "AUTO_INDEX_DEBOUNCE_SECONDS", DEBOUNCE_IDLE_SECONDS)
        delay = min(debounce_idle, remaining_max)
        batch.timer_task = asyncio.create_task(flush_source_batch(source_key, bot, delay=delay))
        _register_flush_task(batch.timer_task)


@router.message(F.video | F.document)
async def auto_index_message(message: Message, bot: Bot):
    await enqueue_video_message(message, bot)

@router.channel_post(F.video | F.document)
async def auto_index_channel(message: Message, bot: Bot):
    await enqueue_video_message(message, bot)
