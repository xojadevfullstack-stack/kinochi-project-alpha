"""Telegram public channel publisher with deep-link CTA button."""
from __future__ import annotations

import html
import json
import os
import re
from typing import Any, List, Optional, Tuple

import httpx

from scraper.smm_publishers.base import BaseSocialPublisher, PublishResult


_MOVIE_COMMENT_PROMPTS = (
    "🤔 Siz bu vaziyatda nima qilgan bo'lardingiz? Izohga yozing 👇",
    "🎯 Kinoni ko'rganlar bormi? Nomini aytmay 1 so'z bilan baholang!",
    "👀 Oxiridagi burilishni kim sezdi? Fikringizni yozing 👇",
    "🔥 Bu sahna sizga ham yoqdimi? '+' qoldiring, davomini chiqaramiz!",
)

_SERIES_COMMENT_PROMPTS = (
    "🔥 2-qismi chiqsinmi? Izohga '+' qoldiring!",
    "📺 Serialning davomi qiziqmi? Nomini bilganlar izohga yozsin 👇",
)


def build_movie_caption(
    movie_code: str,
    imdb_rating: Optional[float] = None,
    genres: Optional[str] = None,
    bot_username: str = "@MediaPlusOfficialBot",
    hook_text: Optional[str] = None,
    media_type: str = "movie",
    clip_mode: str = "scene",
) -> str:
    """Build mystery Uzbek SMM caption with curiosity-gap CTA without revealing the movie title."""
    raw_bot = (bot_username or "@MediaPlusOfficialBot").strip()
    clean_bot = raw_bot if raw_bot.startswith("@") else f"@{raw_bot}"
    lead = f"🎬 <b>{html.escape(hook_text.strip(), quote=False)}</b>" if (hook_text or "").strip() else "🎬 Bu qaysi kino ekanini topdingizmi?"
    lines = [lead]
    if imdb_rating:
        lines.append(f"⭐ IMDb: {imdb_rating:.1f} / 10")
    if genres:
        clean_genres = re.sub(r"\s*,\s*|\s{2,}", " • ", genres.strip()).strip(" •")
        lines.append(f"🎭 Janr: {clean_genres}")
    lines.append(f"🔑 Kino kodi: <b>#{movie_code}</b>")
    if media_type == "episode":
        lines.append(f"📺 Barcha qismlar o'zbek tilida: {clean_bot}")
    else:
        lines.append(f"🤖 To'liq o'zbek tilida: {clean_bot}")

    seed = sum(ord(c) for c in str(movie_code or "0"))
    if (clip_mode or "").lower() in {"tavsiya", "bilasizmi", "yangiliklar", "kadr_ortida"}:
        prompt = "💬 Bu filmga 10 dan necha ball berasiz? Fikringizni izohga yozing 👇"
    elif media_type == "episode":
        prompt = _SERIES_COMMENT_PROMPTS[seed % len(_SERIES_COMMENT_PROMPTS)]
    else:
        prompt = _MOVIE_COMMENT_PROMPTS[seed % len(_MOVIE_COMMENT_PROMPTS)]
    lines.append(prompt)

    tags = ["#kino", "#uzbekkino", "#tarjimakinolar", "#kinokod", "#mediaplus"]
    if media_type == "episode":
        tags.append("#serial")
    if (clip_mode or "").lower() == "bilasizmi":
        tags.append("#kinofakt")
    elif (clip_mode or "").lower() == "yangiliklar":
        tags.append("#premyera")
    lines.append("\n" + " ".join(tags))
    return "\n".join(lines)


async def _post_telegram_video(
    bot_token: str,
    chat_id: str,
    video_path: str,
    caption: str,
    reply_markup: Optional[dict[str, Any]] = None,
    message_thread_id: Optional[int] = None,
) -> Tuple[bool, Optional[str], Optional[str]]:
    """Upload MP4 clip via Telegram Bot API sendVideo using multipart form."""
    if not bot_token or not chat_id:
        return False, None, "BOT_TOKEN yoki chat_id sozlanmagan"
    if not os.path.exists(video_path):
        return False, None, f"Video topilmadi: {video_path}"

    url = f"https://api.telegram.org/bot{bot_token}/sendVideo"
    data: dict[str, Any] = {
        "chat_id": str(chat_id),
        "caption": caption[:1024],
        "parse_mode": "HTML",
    }
    if message_thread_id is not None and int(message_thread_id) > 0:
        data["message_thread_id"] = str(int(message_thread_id))
    if reply_markup is not None:
        data["reply_markup"] = json.dumps(reply_markup)

    try:
        with open(video_path, "rb") as vf:
            video_bytes = vf.read()
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(url, data=data, files={"video": ("clip.mp4", video_bytes, "video/mp4")})
        if resp.status_code != 200:
            return False, None, f"Telegram HTTP {resp.status_code}: {resp.text[:200]}"
        msg_id = str(resp.json().get("result", {}).get("message_id", ""))
        return True, (msg_id or None), None
    except Exception as exc:
        return False, None, str(exc)


def resolve_admin_telegram_ids(admin_telegram_id: Optional[str] = None) -> List[str]:
    """Resolve one or more numeric/handle Telegram admin targets from DB setting or env."""
    raw = (
        (admin_telegram_id or "").strip()
        or os.getenv("SMM_ADMIN_TELEGRAM_ID", "").strip()
        or os.getenv("ADMIN_IDS", "").strip()
    )
    if not raw:
        return []
    return [part.strip() for part in raw.split(",") if part.strip()]


def _build_smm_preview_markup(
    job_id: int,
    mode: Optional[str],
    admin_panel_url: str = "https://kinochi-project-alpha-qoqf.vercel.app/smm",
) -> Optional[dict[str, Any]]:
    """Build inline control keyboard for SEMI_AUTO SMM clips; returns None for FULL_AUTO/unspecified."""
    if not mode or str(mode).upper() == "FULL_AUTO":
        return None
    return {
        "inline_keyboard": [
            [
                {"text": "✅ Navbatga qo'shish", "callback_data": f"smm_approve:{job_id}"},
                {"text": "🚀 Hozir chiqarish", "callback_data": f"smm_publish:{job_id}"},
            ],
            [
                {"text": "❌ Rad etish", "callback_data": f"smm_reject:{job_id}"},
                {"text": "🔄 Qayta kesish", "callback_data": f"smm_recut:{job_id}"},
                {"text": "🎛 Admin Panel (/smm)", "url": admin_panel_url},
            ],
        ]
    }


def _resolve_smm_clips_topic() -> Optional[Tuple[str, int]]:
    """Return (chat_id, topic_id) for 'smm cliplar' when AUTO_TOPIC_CHAT_ID is active."""
    if os.getenv("SMM_ADMIN_DM_PREVIEWS", "").strip() == "1":
        return None
    chat_raw = os.getenv("AUTO_TOPIC_CHAT_ID", "").strip()
    if not chat_raw:
        return None
    raw_tid = os.getenv("SMM_CLIPS_TOPIC_ID", "10000").strip() or "10000"
    tid = int(raw_tid) if raw_tid.lstrip("-").isdigit() else 10000
    return (chat_raw, tid) if tid > 0 else None


def _resolve_bot_errors_topic() -> Optional[Tuple[int | str, int]]:
    """Return (chat_id, topic_id) for Botdagi Hatolar when AUTO_TOPIC_CHAT_ID is active."""
    if os.getenv("ALLOW_ADMIN_DM_ALERTS", "").strip() == "1":
        return None
    chat_raw = os.getenv("AUTO_TOPIC_CHAT_ID", "").strip()
    if not chat_raw:
        return None
    raw_tid = os.getenv("BOT_ERRORS_TOPIC_ID", "13514").strip() or "13514"
    tid = int(raw_tid) if raw_tid.lstrip("-").isdigit() else 13514
    if tid <= 0:
        return None
    chat_val: int | str = int(chat_raw) if chat_raw.lstrip("-").isdigit() else chat_raw
    return chat_val, tid


async def send_admin_smm_preview(
    job_id: int,
    title: str,
    movie_code: str,
    mode: str,
    video_path: str,
    caption: str,
    admin_telegram_id: Optional[str] = None,
    start_sec: float = 0.0,
    bot_token: Optional[str] = None,
    admin_panel_url: str = "https://kinochi-project-alpha-qoqf.vercel.app/smm",
    clip_number: Optional[int] = None,
) -> bool:
    """Suppress admin DM previews when 'smm cliplar' topic routing is active; fallback to DM otherwise."""
    if _resolve_smm_clips_topic():
        return True
    token = (bot_token if bot_token is not None else os.getenv("BOT_TOKEN", "")).strip()
    targets = resolve_admin_telegram_ids(admin_telegram_id)
    if not token or not targets or not os.path.exists(video_path):
        return False

    is_semi = (mode or "SEMI_AUTO").upper() != "FULL_AUTO"
    badge = "🎬 <b>Yarim-Avtomat SMM Klipp</b>" if is_semi else "🤖 <b>100% Avtomat SMM Klipp</b>"
    safe_title = html.escape(title or "Kino")
    display_num = clip_number if clip_number and int(clip_number) > 0 else job_id
    header = f"{badge} (#{display_num})\n📌 <b>{safe_title}</b> | Kod: <b>#{movie_code}</b> | ⏱ {int(start_sec)}s\n\n"
    full_caption = f"{header}{caption or ''}".strip()
    markup = _build_smm_preview_markup(job_id, mode=mode, admin_panel_url=admin_panel_url)

    any_sent = False
    for chat_id in targets:
        ok, _, _ = await _post_telegram_video(
            bot_token=token,
            chat_id=chat_id,
            video_path=video_path,
            caption=full_caption,
            reply_markup=markup,
        )
        any_sent = any_sent or ok
    return any_sent


async def send_smm_topic_clip(
    job_id: int,
    title: str,
    movie_code: str,
    video_path: str,
    caption: str,
    start_sec: float = 0.0,
    clip_mode: str = "scene",
    topic_chat_id: Optional[str | int] = None,
    topic_id: Optional[int] = None,
    bot_token: Optional[str] = None,
    clip_number: Optional[int] = None,
    mode: Optional[str] = None,
    admin_panel_url: str = "https://kinochi-project-alpha-qoqf.vercel.app/smm",
) -> bool:
    """Deliver generated clip to the 'smm cliplar' forum topic (with approval buttons when SEMI_AUTO)."""
    token = (bot_token if bot_token is not None else os.getenv("BOT_TOKEN", "")).strip()
    chat = str(topic_chat_id if topic_chat_id is not None else os.getenv("AUTO_TOPIC_CHAT_ID", "")).strip()
    if topic_id is not None:
        tid = int(topic_id)
    else:
        raw_tid = os.getenv("SMM_CLIPS_TOPIC_ID", "10000").strip() or "10000"
        tid = int(raw_tid) if raw_tid.lstrip("-").isdigit() else 10000
    if not token or not chat or tid <= 0 or not os.path.exists(video_path):
        return False

    safe_title = html.escape(title or "Kino")
    safe_mode = html.escape((clip_mode or "scene").strip())
    display_num = clip_number if clip_number and int(clip_number) > 0 else job_id
    header = f"🎬 <b>Yangi SMM Klipp (#{display_num})</b> | <code>{safe_mode}</code>\n📌 <b>{safe_title}</b> | Kod: <b>#{movie_code}</b> | ⏱ {int(start_sec)}s\n\n"
    full_caption = f"{header}{caption or ''}".strip()
    markup = _build_smm_preview_markup(job_id, mode=mode, admin_panel_url=admin_panel_url)
    ok, _, _ = await _post_telegram_video(
        bot_token=token,
        chat_id=chat,
        video_path=video_path,
        caption=full_caption,
        reply_markup=markup,
        message_thread_id=tid,
    )
    return ok


logger_tg = None
_ALERT_COOLDOWN: dict[str, float] = {}


async def send_admin_alert(
    alert_key: str,
    text: str,
    admin_telegram_id: Optional[str] = None,
    cooldown_sec: int = 3600,
) -> bool:
    """Send rate-limited Telegram alert to 'Botdagi Hatolar' topic (fallback DM only if supergroup unset)."""
    import time

    now = time.monotonic()
    if _ALERT_COOLDOWN.get(alert_key, 0.0) > now:
        return False
    bot_token = os.getenv("BOT_TOKEN", "").strip()
    topic_target = _resolve_bot_errors_topic()
    target_chat: int | str = topic_target[0] if topic_target else (admin_telegram_id or os.getenv("ADMIN_TELEGRAM_ID") or "").strip()
    if not bot_token or not target_chat:
        return False
    payload: dict[str, Any] = {"chat_id": target_chat, "text": text[:3800], "parse_mode": "HTML"}
    if topic_target:
        payload["message_thread_id"] = topic_target[1]
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                f"https://api.telegram.org/bot{bot_token}/sendMessage",
                json=payload,
            )
        if resp.status_code == 200 and resp.json().get("ok"):
            _ALERT_COOLDOWN[alert_key] = now + max(60, int(cooldown_sec))
            return True
    except Exception:
        pass
    return False


class TelegramChannelPublisher(BaseSocialPublisher):
    """Publishes 9:16 clips to a Telegram channel via Bot API sendVideo."""

    platform = "telegram"

    def __init__(
        self,
        bot_token: Optional[str] = None,
        channel_id: Optional[str | int] = None,
        bot_username: str = "@MediaPlusOfficialBot",
    ):
        self.bot_token = (bot_token if bot_token is not None else os.getenv("BOT_TOKEN", "")).strip()
        raw_cid = channel_id if channel_id is not None else os.getenv("SMM_TELEGRAM_CHANNEL_ID", "")
        self.channel_id = str(raw_cid).strip()
        self.bot_username = bot_username.lstrip("@")

    async def publish(
        self,
        video_path: str,
        caption: str,
        movie_code: str,
        **kwargs,
    ) -> PublishResult:
        if not self.bot_token or not self.channel_id:
            return PublishResult(self.platform, False, error="BOT_TOKEN yoki SMM_TELEGRAM_CHANNEL_ID sozlanmagan")
        deep_link = f"https://t.me/{self.bot_username}?start={movie_code}"
        markup = {"inline_keyboard": [[{"text": "🎬 Kinoni tomosha qilish", "url": deep_link}]]}
        ok, msg_id, err = await _post_telegram_video(
            bot_token=self.bot_token,
            chat_id=self.channel_id,
            video_path=video_path,
            caption=caption,
            reply_markup=markup,
        )
        if not ok:
            return PublishResult(self.platform, False, error=err)
        return PublishResult(self.platform, True, post_id=msg_id)
