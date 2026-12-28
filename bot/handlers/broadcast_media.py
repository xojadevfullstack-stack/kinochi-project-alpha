"""Watch broadcasts archive forum topic (10002) and register posted photo file_ids."""
import html
import logging

from aiogram import F, Router
from aiogram.types import Message

from config import settings
from services.api_client import api_client

logger = logging.getLogger(__name__)
router = Router(name="broadcast_media")


def _matches_broadcasts_topic(message: Message) -> bool:
    raw_chat = getattr(settings, "AUTO_TOPIC_CHAT_ID", None)
    raw_topic = getattr(settings, "BROADCASTS_TOPIC_ID", None)
    if raw_chat in (None, "") or raw_topic in (None, ""):
        return False
    try:
        target_chat = int(raw_chat)
        target_topic = int(raw_topic)
    except (TypeError, ValueError):
        return False
    chat_id = getattr(getattr(message, "chat", None), "id", None)
    topic_id = getattr(message, "message_thread_id", None)
    return chat_id == target_chat and topic_id == target_topic


@router.message(F.photo | F.document, _matches_broadcasts_topic)
async def handle_broadcast_topic_photo(message: Message) -> None:
    """Capture photo file_id from topic 10002, save to backend media library, and reply with file_id."""
    if not _matches_broadcasts_topic(message):
        return
    if getattr(getattr(message, "from_user", None), "is_bot", False):
        return

    file_id: str | None = None
    if message.photo:
        file_id = message.photo[-1].file_id
    elif message.document:
        mime = (getattr(message.document, "mime_type", None) or "").lower()
        if not mime.startswith("image/"):
            return
        file_id = message.document.file_id

    if not file_id:
        return

    topic_id = int(getattr(settings, "BROADCASTS_TOPIC_ID", 10002))
    label = (message.caption or "Topic rasm").strip()[:120]
    saved = await api_client.register_broadcast_topic_media(
        file_id=file_id,
        label=label,
        message_id=getattr(message, "message_id", None),
        topic_id=topic_id,
    )
    safe_fid = html.escape(file_id)
    if saved:
        await message.reply(
            f"✅ <b>Admin Panel Xabarnomalar ro'yxatiga qo'shildi!</b>\n"
            f"📎 <code>{safe_fid}</code>",
            parse_mode="HTML",
        )
    else:
        logger.warning("Broadcast topic photo captured (%s) but backend save failed", file_id)
        await message.reply(
            f"⚠️ Backendga saqlanmadi, lekin <code>file_id</code> tayyor:\n<code>{safe_fid}</code>",
            parse_mode="HTML",
        )
