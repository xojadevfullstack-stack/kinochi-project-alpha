"""Universal Cross-Source Isolation, Topic Duplicate Guard & Ordered Topic Rebuilder."""
from __future__ import annotations

import asyncio
import html
import logging
import re
from typing import Any, Optional, Tuple

import httpx
from sqlalchemy import select
from telethon.errors import FloodWaitError

from app.infrastructure.db.models.series import EpisodeModel, SeasonModel, SeriesModel
from app.infrastructure.db.models.source import SourceModel
from app.infrastructure.db.models.translation import EpisodeTranslationModel
from app.infrastructure.db.session import async_session_factory

logger = logging.getLogger(__name__)

KNOWN_SCRAPER_SOURCES = frozenset({"uzmovi", "asilmedia", "kinochilar", "anitoob", "animeelar"})


def normalize_source_name(source: Optional[str]) -> str:
    """Normalize scraper/series source_type to canonical lowercase key."""
    raw = str(source or "").strip().lower()
    for suffix in (".net", ".com", ".uz", ".tv"):
        if raw.endswith(suffix):
            raw = raw[: -len(suffix)]
    return raw


def sources_conflict(existing_source_type: Optional[str], incoming_source: Optional[str]) -> bool:
    """Return True when two distinct known scraper sources would share a series/topic."""
    cur = normalize_source_name(existing_source_type)
    inc = normalize_source_name(incoming_source)
    return bool(cur in KNOWN_SCRAPER_SOURCES and inc in KNOWN_SCRAPER_SOURCES and cur != inc)


async def check_series_source_conflict(
    session: Any,
    series_id: Optional[int],
    incoming_source: Optional[str],
    allow_cross_source: bool = False,
    series_obj: Any = None,
) -> Tuple[bool, Optional[str]]:
    """Verify whether attaching incoming_source to existing series_id mixes incompatible sources."""
    if not series_id or allow_cross_source:
        return False, None
    if series_obj is not None:
        db_src = getattr(series_obj, "source_type", None)
    else:
        res = await session.execute(select(SeriesModel.source_type).where(SeriesModel.id == int(series_id)))
        db_src = None
        if hasattr(res, "scalar_one_or_none"):
            val = res.scalar_one_or_none()
            if isinstance(val, str):
                db_src = val
        elif hasattr(res, "first"):
            row = res.first()
            if row and isinstance(row[0], str):
                db_src = row[0]
    if sources_conflict(db_src, incoming_source):
        return True, normalize_source_name(db_src)
    return False, db_src


def parse_topic_episode_caption(text: Optional[str]) -> Optional[Tuple[int, int]]:
    """Extract (season_number, episode_number) from a Telegram topic video caption."""
    s = str(text or "")
    if not s:
        return None
    m_se = re.search(r"(\d+)\s*[-_]?\s*(?:mavsum|fasl)\s*,?\s*(\d+)\s*[-_]?\s*qism", s, re.IGNORECASE)
    if m_se:
        return int(m_se.group(1)), int(m_se.group(2))
    m_tag = re.search(r"\bS(\d{1,2})\s*E(\d{1,4})\b", s, re.IGNORECASE)
    if m_tag:
        return int(m_tag.group(1)), int(m_tag.group(2))
    m_ep = re.search(r"\b(\d+)\s*[-_]?\s*qism\b", s, re.IGNORECASE)
    if m_ep:
        return 1, int(m_ep.group(1))
    return None


def would_break_topic_order(
    existing_topic_eps: set[Tuple[int, int]],
    target_season: int,
    target_ep: int,
) -> bool:
    """Return True if appending (target_season, target_ep) places an earlier episode after a later one."""
    target_key = (int(target_season or 1), int(target_ep))
    return any((int(s), int(e)) > target_key for s, e in existing_topic_eps)


async def scan_topic_existing_episodes(
    client: Any,
    chat_id: Any,
    thread_id: Optional[int],
    limit: int = 300,
) -> set[Tuple[int, int]]:
    """Scan existing video messages inside a forum topic so duplicates are never re-sent."""
    found: set[Tuple[int, int]] = set()
    if not client or not chat_id or not thread_id:
        return found
    try:
        msgs = await client.get_messages(chat_id, reply_to=int(thread_id), limit=limit)
    except TypeError:
        msgs = await client.get_messages(chat_id, limit=limit)
    except Exception as exc:
        logger.warning("Topic scan xatoligi (%s/%s): %s", chat_id, thread_id, exc)
        return found
    if not isinstance(msgs, (list, tuple)):
        msgs = [msgs] if msgs is not None else []
    for msg in msgs:
        if not msg:
            continue
        if not (getattr(msg, "video", None) or getattr(msg, "document", None)):
            continue
        parsed = parse_topic_episode_caption(getattr(msg, "text", None) or getattr(msg, "message", None))
        if parsed:
            found.add(parsed)
    return found


async def _load_series_rebuild_plan(
    series_id: int,
    target_chat: Any,
) -> Optional[dict[str, Any]]:
    """Load series metadata, existing source thread, and strictly ordered storage episodes."""
    async with async_session_factory() as session:
        ser = await session.get(SeriesModel, int(series_id))
        if not ser:
            return None
        old_src = await session.get(SourceModel, ser.source_id) if ser.source_id else None
        old_thread_id = int(old_src.topic_id) if old_src and old_src.topic_id else None
        old_chat_id = old_src.chat_id if old_src and old_src.chat_id else target_chat
        rows = (
            await session.execute(
                select(
                    SeasonModel.season_number,
                    EpisodeModel.episode_number,
                    EpisodeModel.code,
                    EpisodeModel.display_code,
                    EpisodeModel.short_code,
                    EpisodeTranslationModel.storage_channel_message_id,
                )
                .join(EpisodeModel, EpisodeModel.season_id == SeasonModel.id)
                .join(EpisodeTranslationModel, EpisodeTranslationModel.episode_id == EpisodeModel.id)
                .where(SeasonModel.series_id == int(series_id))
                .order_by(SeasonModel.season_number.asc(), EpisodeModel.episode_number.asc(), EpisodeTranslationModel.id.asc())
            )
        ).all()
        ordered_eps: list[tuple[int, int, str, int]] = []
        seen_se: set[tuple[int, int]] = set()
        for s_num, ep_num, code, d_code, s_code, msg_id in rows:
            se = (int(s_num), int(ep_num))
            if msg_id and se not in seen_se:
                seen_se.add(se)
                ordered_eps.append((se[0], se[1], str(s_code or code or d_code or ""), int(msg_id)))
        if not ordered_eps:
            return None
        return {
            "title": ser.title,
            "year": ser.release_year,
            "desc": ser.description or "",
            "poster": ser.poster_url,
            "old_thread_id": old_thread_id,
            "old_chat_id": old_chat_id,
            "ordered_eps": ordered_eps,
        }


async def _commit_rebuilt_topic_source(
    series_id: int,
    series_title: str,
    target_chat: Any,
    new_thread_id: int,
    override_source_type: Optional[str] = None,
) -> None:
    """Point SeriesModel.source_id -> SourceModel(target_chat, new_thread_id) atomically."""
    async with async_session_factory() as session:
        ser = await session.get(SeriesModel, int(series_id))
        if not ser:
            return
        if override_source_type:
            ser.source_type = normalize_source_name(override_source_type)
        src = await session.get(SourceModel, ser.source_id) if ser.source_id else None
        if src:
            src.chat_id = int(target_chat)
            src.topic_id = int(new_thread_id)
        else:
            new_src = SourceModel(name=series_title, type="superguruh", chat_id=int(target_chat), topic_id=int(new_thread_id))
            session.add(new_src)
            await session.flush()
            ser.source_id = new_src.id
        await session.commit()


async def rebuild_series_topic_in_order(
    pipeline: Any,
    series_id: int,
    storage_chat: Any,
    target_chat: Any,
    override_source_type: Optional[str] = None,
) -> Optional[int]:
    """Rebuild a series Telegram forum topic strictly ordered by (season_number, episode_number)."""
    if not pipeline or not getattr(pipeline, "client", None) or not storage_chat or not target_chat:
        return None
    plan = await _load_series_rebuild_plan(series_id, target_chat)
    if not plan:
        return None
    series_title, series_year, series_desc, series_poster = plan["title"], plan["year"], plan["desc"], plan["poster"]
    old_thread_id, old_chat_id, ordered_eps = plan["old_thread_id"], plan["old_chat_id"], plan["ordered_eps"]

    # Verify every storage message exists BEFORE touching the live topic
    storage_msgs_by_id: dict[int, Any] = {}
    msg_ids = [item[3] for item in ordered_eps]
    for i in range(0, len(msg_ids), 50):
        chunk = msg_ids[i : i + 50]
        fetched = await pipeline.client.get_messages(storage_chat, ids=chunk)
        if not isinstance(fetched, list):
            fetched = [fetched]
        for msg in fetched:
            if msg and getattr(msg, "id", None) and (getattr(msg, "media", None) or getattr(msg, "video", None) or getattr(msg, "document", None)):
                storage_msgs_by_id[int(msg.id)] = msg
    if any(mid not in storage_msgs_by_id for mid in msg_ids):
        logger.warning("Rebuild aborted for series_id=%s: missing storage messages", series_id)
        return None

    year_str = f" ({series_year})" if series_year else ""
    new_thread_id = await pipeline._create_topic(chat_id=target_chat, title=f"📺 {series_title[:95]}{year_str}")
    if not new_thread_id:
        return None

    welcome_text = (
        f"📺 <b>{html.escape(series_title)}</b> (Serial){year_str}\n"
        f"🔢 <b>Jami qismlar:</b> {len(ordered_eps)} ta\n"
    )
    if series_desc:
        welcome_text += f"\n📝 <i>{html.escape(series_desc[:500])}</i>"
    try:
        if series_poster:
            await pipeline.client.send_file(target_chat, file=series_poster, caption=welcome_text, reply_to=new_thread_id, parse_mode="html")
        else:
            await pipeline.client.send_message(target_chat, message=welcome_text, reply_to=new_thread_id, parse_mode="html")
    except Exception:
        pass

    for s_num, ep_num, ep_code, mid in ordered_eps:
        ep_caption = f"🎬 <b>{html.escape(series_title)}</b>\n🔢 <b>{s_num}-Mavsum, {ep_num}-Qism</b>"
        try:
            sent_msg = await pipeline._upload_video_to_chat(
                video_msg=storage_msgs_by_id[mid],
                target_chat=target_chat,
                reply_to=new_thread_id,
                caption=ep_caption,
            )
        except FloodWaitError as fw:
            await asyncio.sleep(int(getattr(fw, "seconds", 5)) + 2)
            sent_msg = await pipeline._upload_video_to_chat(
                video_msg=storage_msgs_by_id[mid],
                target_chat=target_chat,
                reply_to=new_thread_id,
                caption=ep_caption,
            )
        if not sent_msg:
            await pipeline._delete_topic_safe(target_chat, new_thread_id)
            return None
        try:
            confirm_text = (
                f"🎬 <b>{html.escape(series_title)}</b> 🔢 <b>{s_num}-Mavsum, {ep_num}-Qism</b>\n"
                f"✅ <b>{s_num}-mavsum {ep_num}-qism</b> saqlandi va indekslandi.\n"
                f"🔑 Qism kodi: <code>{ep_code}</code>\n📺 Serial kodi: <code>s_{series_id}</code>"
            )
            await pipeline.client.send_message(target_chat, message=confirm_text, reply_to=sent_msg.id, parse_mode="html")
        except Exception:
            pass
        await asyncio.sleep(1.5)

    await _commit_rebuilt_topic_source(series_id, series_title, target_chat, int(new_thread_id), override_source_type)

    if old_thread_id and int(old_thread_id) != int(new_thread_id):
        await pipeline._delete_topic_safe(old_chat_id, old_thread_id)
    return int(new_thread_id)


async def _bot_api_post(client: httpx.AsyncClient, bot_token: str, method: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Call Telegram Bot API with 429 Retry-After backoff."""
    url = f"https://api.telegram.org/bot{bot_token}/{method}"
    for attempt in range(3):
        resp = await client.post(url, json=payload)
        data = resp.json() if resp.content else {}
        if resp.status_code == 429 or data.get("error_code") == 429:
            retry_after = int((data.get("parameters") or {}).get("retry_after") or 3) + 1
            if attempt < 2:
                await asyncio.sleep(min(retry_after, 30))
                continue
        return data
    return {}


async def rebuild_series_topic_via_bot_api(
    series_id: int,
    bot_token: str,
    storage_chat: Any,
    target_chat: Any,
    override_source_type: Optional[str] = None,
) -> Optional[int]:
    """Rebuild a series Telegram forum topic via Bot API copyMessage without touching Telethon sessions."""
    if not bot_token or not storage_chat or not target_chat:
        return None
    plan = await _load_series_rebuild_plan(series_id, target_chat)
    if not plan:
        return None
    series_title, series_year, series_desc, series_poster = plan["title"], plan["year"], plan["desc"], plan["poster"]
    old_thread_id, old_chat_id, ordered_eps = plan["old_thread_id"], plan["old_chat_id"], plan["ordered_eps"]
    year_str = f" ({series_year})" if series_year else ""

    async with httpx.AsyncClient(timeout=30.0) as client:
        created = await _bot_api_post(
            client, bot_token, "createForumTopic", {"chat_id": int(target_chat), "name": f"📺 {series_title[:95]}{year_str}"}
        )
        new_thread_id = (created.get("result") or {}).get("message_thread_id") if created.get("ok") else None
        if not new_thread_id:
            logger.warning("Bot API topic create failed for series_id=%s: %s", series_id, created)
            return None

        welcome_text = (
            f"📺 <b>{html.escape(series_title)}</b> (Serial){year_str}\n"
            f"🔢 <b>Jami qismlar:</b> {len(ordered_eps)} ta\n"
        )
        if series_desc:
            welcome_text += f"\n📝 <i>{html.escape(series_desc[:500])}</i>"
        photo_ref = ""
        if series_poster:
            m_tg = re.search(r"/api/v1/posters/tg/([A-Za-z0-9_-]{20,160})", series_poster)
            photo_ref = m_tg.group(1) if m_tg else series_poster
        sent_welcome = False
        if photo_ref:
            w_res = await _bot_api_post(
                client,
                bot_token,
                "sendPhoto",
                {"chat_id": int(target_chat), "message_thread_id": int(new_thread_id), "photo": photo_ref, "caption": welcome_text[:1024], "parse_mode": "HTML"},
            )
            sent_welcome = bool(w_res.get("ok"))
        if not sent_welcome:
            await _bot_api_post(
                client,
                bot_token,
                "sendMessage",
                {"chat_id": int(target_chat), "message_thread_id": int(new_thread_id), "text": welcome_text, "parse_mode": "HTML"},
            )

        for s_num, ep_num, ep_code, mid in ordered_eps:
            ep_caption = f"🎬 <b>{html.escape(series_title)}</b>\n🔢 <b>{s_num}-Mavsum, {ep_num}-Qism</b>"
            cp = await _bot_api_post(
                client,
                bot_token,
                "copyMessage",
                {
                    "chat_id": int(target_chat),
                    "message_thread_id": int(new_thread_id),
                    "from_chat_id": int(storage_chat),
                    "message_id": int(mid),
                    "caption": ep_caption,
                    "parse_mode": "HTML",
                },
            )
            copied_id = (cp.get("result") or {}).get("message_id") if cp.get("ok") else None
            if not copied_id:
                logger.warning("Bot API copyMessage failed for series_id=%s ep=%s:%s (%s); rolling back topic %s", series_id, s_num, ep_num, cp, new_thread_id)
                await _bot_api_post(client, bot_token, "deleteForumTopic", {"chat_id": int(target_chat), "message_thread_id": int(new_thread_id)})
                return None
            confirm_text = (
                f"🎬 <b>{html.escape(series_title)}</b> 🔢 <b>{s_num}-Mavsum, {ep_num}-Qism</b>\n"
                f"✅ <b>{s_num}-mavsum {ep_num}-qism</b> saqlandi va indekslandi.\n"
                f"🔑 Qism kodi: <code>{ep_code}</code>\n📺 Serial kodi: <code>s_{series_id}</code>"
            )
            await _bot_api_post(
                client,
                bot_token,
                "sendMessage",
                {"chat_id": int(target_chat), "message_thread_id": int(new_thread_id), "text": confirm_text, "reply_to_message_id": int(copied_id), "parse_mode": "HTML"},
            )
            await asyncio.sleep(0.6)

        await _commit_rebuilt_topic_source(series_id, series_title, target_chat, int(new_thread_id), override_source_type)

        if old_thread_id and int(old_thread_id) != int(new_thread_id):
            await _bot_api_post(client, bot_token, "deleteForumTopic", {"chat_id": int(old_chat_id), "message_thread_id": int(old_thread_id)})
        return int(new_thread_id)
