import asyncio
import logging
from app.domain.broadcasts.entities import BroadcastStatus
from app.infrastructure.telegram.telegram_client import telegram_client

logger = logging.getLogger(__name__)
_SAFE_SCHEMES = ("https://", "http://", "tg://")


def _is_safe_url(url: str | None) -> bool:
    return bool(url and url.strip().lower().startswith(_SAFE_SCHEMES))


def build_reply_markup(
    buttons: list[dict] | None = None,
    button_text: str | None = None,
    button_url: str | None = None,
) -> dict | None:
    """Build Telegram inline_keyboard from multi-row buttons with legacy single-button fallback."""
    rows: dict[int, list[dict]] = {}
    if buttons:
        for idx, btn in enumerate(buttons):
            text = str((btn or {}).get("text") or "").strip()
            url = str((btn or {}).get("url") or "").strip()
            if not text or not _is_safe_url(url):
                continue
            raw_row = (btn or {}).get("row")
            row_idx = int(raw_row) if isinstance(raw_row, int) and raw_row >= 0 else idx
            rows.setdefault(row_idx, []).append({"text": text, "url": url})
        if rows:
            return {"inline_keyboard": [rows[k] for k in sorted(rows)]}

    if button_text and button_url and _is_safe_url(button_url):
        return {"inline_keyboard": [[{"text": button_text.strip(), "url": button_url.strip()}]]}
    return None


async def send_broadcast_to_chat(
    chat_id: int | str,
    message_text: str,
    media_type: str = "text",
    media_url: str | None = None,
    reply_markup: dict | None = None,
):
    """Send a broadcast payload (text/photo/video) to a single user or channel chat."""
    if media_type == "photo" and media_url:
        return await telegram_client.send_photo_url_or_file(
            chat_id=chat_id,
            photo=media_url,
            caption=message_text,
            reply_markup=reply_markup,
        )
    if media_type == "video" and media_url:
        return await telegram_client.send_video_url_or_file(
            chat_id=chat_id,
            video=media_url,
            caption=message_text,
            reply_markup=reply_markup,
        )
    return await telegram_client.send_message(
        chat_id=chat_id,
        text=message_text,
        reply_markup=reply_markup,
    )


async def process_broadcast(
    broadcast_id: int,
    message_text: str,
    media_type: str = "text",
    media_url: str | None = None,
    button_text: str | None = None,
    button_url: str | None = None,
    buttons: list[dict] | None = None,
    target_channel_id: str | None = None,
    send_to_users: bool = True,
):
    """
    Background task to post to an optional channel and/or broadcast to all active bot users.
    Creates its own DB session — independent of the HTTP request lifecycle.
    """
    from app.infrastructure.db.session import async_session_factory
    from app.infrastructure.db.repositories.broadcast_repo import BroadcastRepositoryImpl
    from app.infrastructure.db.repositories.user_repo import UserRepositoryImpl

    logger.info(
        "Starting broadcast %s (type=%s, channel=%s, users=%s)",
        broadcast_id,
        media_type,
        target_channel_id,
        send_to_users,
    )
    reply_markup = build_reply_markup(buttons=buttons, button_text=button_text, button_url=button_url)

    async with async_session_factory() as session:
        broadcast_repo = BroadcastRepositoryImpl(session)
        user_repo = UserRepositoryImpl(session)

        await broadcast_repo.update_status(broadcast_id, BroadcastStatus.SENDING)
        current_media_ref = media_url

        try:
            channel_ok = False
            if target_channel_id and target_channel_id.strip():
                ch_id = target_channel_id.strip()
                ch_res = await send_broadcast_to_chat(
                    chat_id=ch_id,
                    message_text=message_text,
                    media_type=media_type,
                    media_url=current_media_ref,
                    reply_markup=reply_markup,
                )
                if ch_res.success:
                    channel_ok = True
                    if getattr(ch_res, "file_id", None):
                        current_media_ref = ch_res.file_id
                    await broadcast_repo.update_channel_result(
                        broadcast_id,
                        status="sent",
                        message_id=getattr(ch_res, "message_id", None),
                        error=None,
                    )
                else:
                    await broadcast_repo.update_channel_result(
                        broadcast_id,
                        status="failed",
                        message_id=None,
                        error=ch_res.error,
                    )
                    logger.warning("Broadcast %s channel post failed: %s", broadcast_id, ch_res.error)

            if not send_to_users:
                final_status = (
                    BroadcastStatus.COMPLETED
                    if (not target_channel_id or channel_ok)
                    else BroadcastStatus.FAILED
                )
                await broadcast_repo.update_status(broadcast_id, final_status)
                return

            skip = 0
            limit = 100
            sent_count = 0
            failed_count = 0
            total_processed = 0

            while True:
                users, _ = await user_repo.list_users(skip=skip, limit=limit, is_banned=False)
                if not users:
                    break

                for user in users:
                    res = await send_broadcast_to_chat(
                        chat_id=user.telegram_id,
                        message_text=message_text,
                        media_type=media_type,
                        media_url=current_media_ref,
                        reply_markup=reply_markup,
                    )
                    if res.success:
                        sent_count += 1
                        if getattr(res, "file_id", None) and media_type in ("photo", "video"):
                            current_media_ref = res.file_id
                    else:
                        failed_count += 1
                        if res.is_unreachable:
                            logger.info(
                                "User %s unreachable (%s), auto-banning from future broadcasts.",
                                user.telegram_id,
                                res.error,
                            )
                            try:
                                await user_repo.set_ban_status(user.telegram_id, is_banned=True)
                            except Exception as ban_err:
                                logger.warning("Could not auto-ban unreachable user %s: %s", user.telegram_id, ban_err)

                    total_processed += 1
                    if total_processed % 20 == 0:
                        await broadcast_repo.increment_counts(broadcast_id, sent=sent_count, failed=failed_count)
                        sent_count = 0
                        failed_count = 0

                    await asyncio.sleep(0.05)
                    if total_processed % 500 == 0:
                        logger.info("Broadcast %s: Sent %s messages, pausing 1s.", broadcast_id, total_processed)
                        await asyncio.sleep(1.0)

                skip += limit

            if sent_count > 0 or failed_count > 0:
                await broadcast_repo.increment_counts(broadcast_id, sent=sent_count, failed=failed_count)

            await broadcast_repo.update_status(broadcast_id, BroadcastStatus.COMPLETED)
            logger.info("Broadcast %s completed successfully.", broadcast_id)

        except Exception as e:
            logger.error("Error during broadcast %s: %s", broadcast_id, e, exc_info=True)
            await broadcast_repo.update_status(broadcast_id, BroadcastStatus.FAILED)
