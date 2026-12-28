"""Auto-complete matching user ContentRequests and notify requesters via Telegram."""

from __future__ import annotations

import html
import logging

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.infrastructure.db.models.content_request import ContentRequestModel
from app.infrastructure.telegram.telegram_client import telegram_client

logger = logging.getLogger(__name__)


async def notify_request_completed(
    *,
    telegram_user_id: int | None,
    title: str,
    media_type: str = "movie",
    code: str | None = None,
    media_id: int | None = None,
) -> bool:
    """Send a clean Telegram alert to the user who requested the media (fail-open)."""
    if not telegram_user_id:
        return False

    safe_title = html.escape(str(title or "Media").strip())
    code_label = f"<code>{html.escape(code)}</code>" if code else ""
    type_label = "serial" if media_type == "series" else "kino"
    text = f"🎉 <b>Siz so'ragan {type_label} qo'shildi!</b>\n\n🎬 <b>{safe_title}</b>"
    if code_label:
        text += f"\n🔑 Kod: {code_label}"
    text += "\n\nBot yoki sayt orqali darhol tomosha qilishingiz mumkin."

    reply_markup = None
    bot_user = (getattr(settings, "BOT_USERNAME", "") or "").lstrip("@").strip()
    if bot_user and (code or media_id):
        payload = f"s_{media_id}" if media_type == "series" and media_id else (code or str(media_id))
        reply_markup = {
            "inline_keyboard": [
                [{"text": "▶️ Tomosha qilish", "url": f"https://t.me/{bot_user}?start={payload}"}]
            ]
        }

    try:
        await telegram_client.send_message(
            chat_id=int(telegram_user_id),
            text=text,
            reply_markup=reply_markup,
        )
        return True
    except Exception as exc:
        logger.warning("Request completion notification failed for user %s: %s", telegram_user_id, exc)
        return False


async def fulfill_matching_requests(
    session: AsyncSession,
    *,
    media_type: str,
    title: str,
    original_title: str | None = None,
    tmdb_id: int | None = None,
    media_id: int | None = None,
    code: str | None = None,
) -> int:
    """Mark matching pending/in_review ContentRequests completed and notify users."""
    norm_type = "series" if media_type in ("series", "tv") else "movie"
    match_conds = []
    if tmdb_id:
        match_conds.append(ContentRequestModel.tmdb_id == int(tmdb_id))
    clean_title = (title or "").strip().lower()
    if clean_title:
        match_conds.append(func.lower(ContentRequestModel.title) == clean_title)
        match_conds.append(func.lower(ContentRequestModel.original_title) == clean_title)
    clean_orig = (original_title or "").strip().lower()
    if clean_orig:
        match_conds.append(func.lower(ContentRequestModel.title) == clean_orig)
        match_conds.append(func.lower(ContentRequestModel.original_title) == clean_orig)

    if not match_conds:
        return 0

    stmt = select(ContentRequestModel).where(
        ContentRequestModel.media_type == norm_type,
        ContentRequestModel.status.in_(("pending", "in_review")),
        or_(*match_conds),
    )
    rows = list((await session.execute(stmt)).scalars().all())
    if not rows:
        return 0

    ref_code = code or (f"s_{media_id}" if norm_type == "series" and media_id else str(media_id or ""))
    bridge_note = f"Avto-bajarildi: {ref_code}" if ref_code else "Avto-bajarildi"

    for req in rows:
        req.status = "completed"
        if not req.admin_notes:
            req.admin_notes = bridge_note
        elif bridge_note not in req.admin_notes:
            req.admin_notes = f"{req.admin_notes} | {bridge_note}"
        await notify_request_completed(
            telegram_user_id=req.telegram_user_id,
            title=title or req.title,
            media_type=norm_type,
            code=ref_code or None,
            media_id=media_id,
        )

    return len(rows)
