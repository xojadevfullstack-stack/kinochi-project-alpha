import os
import logging
import httpx
from typing import Optional

logger = logging.getLogger(__name__)

def _resolve_error_topic_target() -> Optional[tuple[int, int]]:
    """Route pipeline/worker alerts to 'Botdagi Hatolar' topic when AUTO_TOPIC_CHAT_ID is configured."""
    if os.getenv("ALLOW_ADMIN_DM_ALERTS", "").strip() == "1":
        return None
    chat_raw = os.getenv("AUTO_TOPIC_CHAT_ID", "").strip()
    if not chat_raw or not chat_raw.lstrip("-").isdigit():
        return None
    tid_raw = os.getenv("BOT_ERRORS_TOPIC_ID", "13514").strip() or "13514"
    tid = int(tid_raw) if tid_raw.lstrip("-").isdigit() else 13514
    return (int(chat_raw), tid) if tid > 0 else None


async def notify_admin_user(user_id: int | str, message: str) -> bool:
    """Xatolik/holat bildirishnomasini topicga (yoki zaxira DMga) yuboradi."""
    topic_target = _resolve_error_topic_target()
    if not user_id and not topic_target:
        return False
    try:
        from app.core.config import settings
        token = settings.BOT_TOKEN
    except Exception:
        token = os.getenv("BOT_TOKEN")

    if not token:
        logger.warning("BOT_TOKEN topilmadi, bildirishnoma yuborilmadi.")
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload: dict = {
        "chat_id": topic_target[0] if topic_target else int(user_id),
        "text": message,
        "parse_mode": "HTML",
    }
    if topic_target:
        payload["message_thread_id"] = topic_target[1]
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, json=payload)
            return resp.status_code == 200
    except Exception as e:
        logger.warning(f"Telegram bildirishnoma yuborishda xatolik: {e}")
        return False


async def send_photo_to_user(user_id: int | str, photo_path: str, caption: Optional[str] = None) -> bool:
    """Rasmni topicga (yoki zaxira DMga) yuboradi."""
    topic_target = _resolve_error_topic_target()
    if (not user_id and not topic_target) or not photo_path:
        return False
    try:
        from app.core.config import settings
        token = settings.BOT_TOKEN
    except Exception:
        token = os.getenv("BOT_TOKEN")

    if not token or not os.path.exists(photo_path):
        return False

    url = f"https://api.telegram.org/bot{token}/sendPhoto"
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            with open(photo_path, "rb") as f:
                files = {"photo": f}
                data: dict = {
                    "chat_id": topic_target[0] if topic_target else int(user_id),
                    "parse_mode": "HTML",
                }
                if topic_target:
                    data["message_thread_id"] = topic_target[1]
                if caption:
                    data["caption"] = caption
                resp = await client.post(url, data=data, files=files)
                return resp.status_code == 200
    except Exception as e:
        logger.warning(f"Telegram rasm yuborishda xatolik: {e}")
        return False
