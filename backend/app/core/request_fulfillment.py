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


async def reconcile_pending_requests_tick(session_factory) -> int:
    """Reconcile pending/in_review ContentRequests against already-published movies/series."""
    from app.infrastructure.db.models.movie import MovieModel
    from app.infrastructure.db.models.series import SeriesModel

    async with session_factory() as session:
        pending_res = await session.execute(
            select(ContentRequestModel).where(
                ContentRequestModel.status.in_(("pending", "in_review"))
            )
        )
        pending_rows = list(pending_res.scalars().all())
        if not pending_rows:
            return 0

        movie_reqs = [r for r in pending_rows if r.media_type != "series"]
        series_reqs = [r for r in pending_rows if r.media_type == "series"]

        updated = 0

        async def _match_and_close(reqs: list, model, norm_type: str) -> None:
            nonlocal updated
            if not reqs:
                return
            tids = [int(r.tmdb_id) for r in reqs if getattr(r, "tmdb_id", None)]
            titles = {
                t.strip().lower()
                for r in reqs
                for t in (r.title, r.original_title)
                if t and t.strip()
            }
            conds = []
            if tids:
                conds.append(model.tmdb_id.in_(tids))
            if titles:
                conds.append(func.lower(model.title).in_(list(titles)))
                if hasattr(model, "original_title"):
                    conds.append(func.lower(model.original_title).in_(list(titles)))
            if not conds:
                return

            pub_res = await session.execute(
                select(model).where(
                    model.publish_status == "published",
                    or_(*conds),
                )
            )
            pub_items = list(pub_res.scalars().all())
            by_tid = {int(m.tmdb_id): m for m in pub_items if getattr(m, "tmdb_id", None)}
            by_title: dict[str, object] = {}
            for m in pub_items:
                for t in (getattr(m, "title", None), getattr(m, "original_title", None)):
                    if t and t.strip():
                        by_title[t.strip().lower()] = m

            for req in reqs:
                match = None
                if getattr(req, "tmdb_id", None):
                    match = by_tid.get(int(req.tmdb_id))
                if not match:
                    for t in (req.title, req.original_title):
                        if t and t.strip():
                            match = by_title.get(t.strip().lower())
                            if match:
                                break
                if not match:
                    continue

                ref_code = (
                    getattr(match, "code", None)
                    or (f"s_{match.id}" if norm_type == "series" else str(match.id))
                )
                bridge_note = f"Avto-bajarildi: {ref_code}"
                req.status = "completed"
                if not req.admin_notes:
                    req.admin_notes = bridge_note
                elif bridge_note not in req.admin_notes:
                    req.admin_notes = f"{req.admin_notes} | {bridge_note}"
                updated += 1
                await notify_request_completed(
                    telegram_user_id=req.telegram_user_id,
                    title=getattr(match, "title", None) or req.title,
                    media_type=norm_type,
                    code=ref_code,
                    media_id=match.id,
                )

        await _match_and_close(movie_reqs, MovieModel, "movie")
        await _match_and_close(series_reqs, SeriesModel, "series")

        if updated > 0:
            await session.commit()
            logger.info("Reconciled %d pending content requests against published catalog", updated)
        return updated
