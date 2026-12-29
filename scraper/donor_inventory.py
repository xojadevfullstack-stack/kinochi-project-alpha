"""Read-only 2026 inventory builder for Telegram donor channels (forum topics + non-forum)."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from typing import Any

from scraper.telegram_channel_parser import parse_channel_video_post

logger = logging.getLogger(__name__)

TARGET_YEAR = 2026
YEAR_START_UTC = datetime(TARGET_YEAR, 1, 1, tzinfo=timezone.utc)
OVER_2GB_BYTES = 2 * 1024 * 1024 * 1024


def _norm_key(text: str | None) -> str:
    if not text:
        return ""
    cleaned = re.sub(r"[`'ʻʼ’]", "", text.lower())
    return re.sub(r"[^a-z0-9а-яё]+", "", cleaned)


def _normalize_chat_id(entity: Any) -> int:
    raw_id = int(getattr(entity, "id", 0) or 0)
    if raw_id <= 0:
        return raw_id
    return raw_id if str(raw_id).startswith("-100") else int(f"-100{raw_id}")


def _extract_topic_id(msg: Any) -> int | None:
    rt = getattr(msg, "reply_to", None)
    if not rt:
        return None
    tid = getattr(rt, "reply_to_top_id", None) or getattr(rt, "reply_to_msg_id", None)
    return int(tid) if tid else None


def _extract_video_meta(msg: Any) -> dict[str, Any]:
    doc = getattr(msg, "video", None) or getattr(msg, "document", None)
    if not doc:
        return {"is_video": False, "size_bytes": 0, "duration_sec": 0, "filename": "", "res_quality": None}
    mime = str(getattr(doc, "mime_type", "") or "").lower()
    is_video = getattr(msg, "video", None) is not None or mime.startswith("video/")
    size_bytes = int(getattr(doc, "size", 0) or 0)
    duration_sec = 0
    filename = ""
    res_quality: str | None = None
    for attr in getattr(doc, "attributes", None) or []:
        if hasattr(attr, "file_name") and getattr(attr, "file_name", None):
            filename = str(attr.file_name)
        if hasattr(attr, "duration") and getattr(attr, "duration", None):
            duration_sec = int(float(attr.duration or 0))
        w = int(getattr(attr, "w", 0) or 0)
        h = int(getattr(attr, "h", 0) or 0)
        if w or h:
            side = max(w, h)
            if side >= 3000:
                res_quality = "4K"
            elif side >= 1600:
                res_quality = "1080p"
            elif side >= 1100:
                res_quality = "720p"
            elif side >= 700:
                res_quality = "480p"
    return {
        "is_video": is_video,
        "size_bytes": size_bytes,
        "duration_sec": duration_sec,
        "filename": filename,
        "res_quality": res_quality,
    }


def _match_db_item(title: str, year: int | None, db_index: list[dict[str, Any]]) -> str | None:
    nt = _norm_key(title)
    if not nt or len(nt) < 3:
        return None
    for row in db_index:
        ry = row.get("year")
        if year and ry and abs(int(ry) - int(year)) > 1:
            continue
        for cand in (row.get("title"), row.get("title_en"), row.get("title_ru")):
            nk = _norm_key(cand)
            if not nk or len(nk) < 3:
                continue
            if nt == nk or (len(nt) >= 5 and len(nk) >= 5 and (nt in nk or nk in nt)):
                prefix = "S" if row.get("kind") == "series" else "M"
                return f"{prefix}#{row.get('id')} {row.get('title')} ({ry}, {row.get('status')})"
    return None


def _new_bucket(chat_id: int, channel_ref: str, *, topic_id: int | None = None, topic_title: str | None = None) -> dict[str, Any]:
    return {
        "title": topic_title or "",
        "year": None,
        "kind": "movie",
        "telegram_chat_id": chat_id,
        "channel_ref": channel_ref,
        "topic_id": topic_id,
        "topic_title": topic_title,
        "msg_ids": [],
        "video_msg_ids": set(),
        "episodes_count": 0,
        "season_hint": None,
        "qualities": set(),
        "languages": set(),
        "max_size_mb": 0.0,
        "total_size_mb": 0.0,
        "over_2gb_count": 0,
        "first_date": None,
        "last_date": None,
        "sample_caption": "",
        "is_2026_hit": False,
    }


def _ingest_msg_into_bucket(bucket: dict[str, Any], msg: Any, media_type_hint: str) -> None:
    mid = int(getattr(msg, "id", 0) or 0)
    if mid and mid not in bucket["msg_ids"]:
        bucket["msg_ids"].append(mid)
    dt = getattr(msg, "date", None)
    if dt is not None:
        dt_utc = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        ds = dt_utc.date().isoformat()
        if not bucket["first_date"] or ds < bucket["first_date"]:
            bucket["first_date"] = ds
        if not bucket["last_date"] or ds > bucket["last_date"]:
            bucket["last_date"] = ds
        if dt_utc >= YEAR_START_UTC:
            bucket["is_2026_hit"] = True

    text = str(getattr(msg, "message", "") or getattr(msg, "text", "") or "").strip()
    if text and not bucket["sample_caption"]:
        bucket["sample_caption"] = re.sub(r"\s+", " ", text)[:180]
    if str(TARGET_YEAR) in text:
        bucket["is_2026_hit"] = True

    vmeta = _extract_video_meta(msg)
    parsed = parse_channel_video_post(
        text=text,
        filename=vmeta["filename"],
        duration_sec=vmeta["duration_sec"],
        media_type_hint=media_type_hint,
        file_size_bytes=vmeta["size_bytes"],
    )
    if not parsed.get("skip_reason"):
        if parsed.get("title") and (not bucket["title"] or bucket["title"] == bucket["topic_title"]):
            bucket["title"] = parsed["title"]
        if parsed.get("year") == TARGET_YEAR:
            bucket["year"] = TARGET_YEAR
            bucket["is_2026_hit"] = True
        elif parsed.get("year") and bucket["year"] is None:
            bucket["year"] = parsed["year"]
        if parsed.get("media_type") == "series" or parsed.get("episode_number") is not None:
            bucket["kind"] = "series"
        if parsed.get("season_number") and bucket["season_hint"] is None:
            bucket["season_hint"] = int(parsed["season_number"])
        if parsed.get("quality"):
            bucket["qualities"].add(str(parsed["quality"]))
        if parsed.get("language"):
            bucket["languages"].add(str(parsed["language"]))

    if vmeta["is_video"]:
        is_new_video = (not mid) or (mid not in bucket["video_msg_ids"])
        if mid:
            bucket["video_msg_ids"].add(mid)
        if vmeta["res_quality"]:
            bucket["qualities"].add(vmeta["res_quality"])
        sz_mb = round(vmeta["size_bytes"] / (1024 * 1024), 1)
        if sz_mb > bucket["max_size_mb"]:
            bucket["max_size_mb"] = sz_mb
        if is_new_video:
            bucket["total_size_mb"] = round(bucket["total_size_mb"] + sz_mb, 1)
            if vmeta["size_bytes"] > OVER_2GB_BYTES:
                bucket["over_2gb_count"] += 1


def _finalize_bucket(bucket: dict[str, Any], db_index: list[dict[str, Any]]) -> dict[str, Any]:
    mids = sorted(bucket["msg_ids"])
    ep_count = int(bucket["episodes_count"] or len(bucket["video_msg_ids"]))
    title = (bucket["title"] or bucket["topic_title"] or "").strip()
    db_match = _match_db_item(title, bucket["year"], db_index)
    return {
        "title": title,
        "year": bucket["year"],
        "kind": "series" if (bucket["kind"] == "series" or ep_count > 1) else "movie",
        "in_db": db_match is not None,
        "db_match": db_match,
        "telegram_chat_id": bucket["telegram_chat_id"],
        "channel_ref": bucket["channel_ref"],
        "topic_id": bucket["topic_id"],
        "topic_title": bucket["topic_title"],
        "first_msg_id": mids[0] if mids else None,
        "last_msg_id": mids[-1] if mids else None,
        "msg_ids_sample": mids[:5],
        "episodes_count": ep_count,
        "season_hint": bucket["season_hint"],
        "qualities": sorted(bucket["qualities"]),
        "languages": sorted(bucket["languages"]),
        "max_size_mb": bucket["max_size_mb"],
        "total_size_mb": bucket["total_size_mb"],
        "over_2gb_count": bucket["over_2gb_count"],
        "first_date": bucket["first_date"],
        "last_date": bucket["last_date"],
        "sample_caption": bucket["sample_caption"],
    }


async def fetch_all_forum_topics(client: Any, entity: Any, *, max_topics: int = 300, pacing_sec: float = 0.25) -> list[dict[str, Any]]:
    """Paginate GetForumTopicsRequest (messages or legacy channels namespace) beyond the first 100 topics."""
    try:
        from telethon.tl.functions.messages import GetForumTopicsRequest as _MessagesTopicsReq
        use_peer = True
    except ImportError:
        from telethon.tl.functions.channels import GetForumTopicsRequest as _MessagesTopicsReq  # type: ignore[no-redef]
        use_peer = False

    topics: list[dict[str, Any]] = []
    seen: set[int] = set()
    offset_date: Any = None if use_peer else 0
    offset_id, offset_topic = 0, 0
    while len(topics) < max_topics:
        batch_limit = min(100, max_topics - len(topics))
        kwargs: dict[str, Any] = {
            "offset_date": offset_date,
            "offset_id": offset_id,
            "offset_topic": offset_topic,
            "limit": batch_limit,
        }
        kwargs["peer" if use_peer else "channel"] = entity
        res = await client(_MessagesTopicsReq(**kwargs))
        raw_topics = list(getattr(res, "topics", None) or [])
        if not raw_topics:
            break
        for t in raw_topics:
            tid = int(getattr(t, "id", 0) or 0)
            if tid and tid not in seen:
                seen.add(tid)
                topics.append({"id": tid, "title": str(getattr(t, "title", "") or f"Topic #{tid}")})
        if len(raw_topics) < batch_limit:
            break
        last = raw_topics[-1]
        offset_id = int(getattr(last, "top_message", 0) or 0)
        offset_topic = int(getattr(last, "id", 0) or 0)
        offset_date = getattr(last, "date", None) if use_peer else (getattr(last, "date", 0) or 0)
        if pacing_sec > 0:
            await asyncio.sleep(pacing_sec)
    return topics


async def collect_donor_2026_inventory(
    client: Any,
    donor: Any,
    *,
    entity: Any,
    db_index: list[dict[str, Any]],
    max_topics: int = 300,
    max_search: int = 1000,
    max_video_scan: int = 2000,
    pacing_sec: float = 0.15,
    time_budget_sec: float = 120.0,
) -> dict[str, Any]:
    """Collect a structured, read-only 2026 inventory for one donor channel (forum or non-forum)."""
    from telethon.errors import FloodWaitError
    from telethon.tl.types import InputMessagesFilterVideo

    started = time.monotonic()
    chat_id = _normalize_chat_id(entity)
    is_forum = bool(getattr(entity, "forum", False))
    forwards_allowed = not bool(getattr(entity, "noforwards", False))
    hint = str(getattr(donor, "media_type_hint", "auto") or "auto")
    ch_ref = str(getattr(donor, "channel_ref", "") or "")
    ch_title = str(getattr(entity, "title", None) or getattr(donor, "title", None) or ch_ref)

    buckets: dict[Any, dict[str, Any]] = {}
    stats = {
        "topics_total": 0,
        "topics_checked": 0,
        "search_2026_hits": 0,
        "video_msgs_checked": 0,
        "items_found": 0,
        "missing_in_db": 0,
        "flood_wait": False,
        "partial_timeout": False,
    }

    try:
        if is_forum:
            # 1) Fast server-side search across ALL topics first (1-5 RPCs)
            async for m in client.iter_messages(entity, search=str(TARGET_YEAR), limit=max_search):
                stats["search_2026_hits"] += 1
                tid = _extract_topic_id(m) or 0
                b = buckets.setdefault(tid, _new_bucket(chat_id, ch_ref, topic_id=tid or None))
                _ingest_msg_into_bucket(b, m, hint)

            # 2) Paginate topic titles and inspect inside each topic (latest first; skip pre-2026 dead topics)
            topics = await fetch_all_forum_topics(client, entity, max_topics=max_topics, pacing_sec=pacing_sec)
            stats["topics_total"] = len(topics)
            for t in topics:
                if time_budget_sec > 0 and (time.monotonic() - started) >= time_budget_sec:
                    stats["partial_timeout"] = True
                    break
                tid, ttitle = t["id"], t["title"]
                b = buckets.setdefault(tid, _new_bucket(chat_id, ch_ref, topic_id=tid, topic_title=ttitle))
                b["topic_title"] = ttitle
                if not b["title"]:
                    b["title"] = ttitle
                if str(TARGET_YEAR) in ttitle:
                    b["is_2026_hit"] = True
                    b["year"] = TARGET_YEAR
                async for m in client.iter_messages(entity, reply_to=tid, limit=3):
                    _ingest_msg_into_bucket(b, m, hint)
                if b["is_2026_hit"]:
                    async for m in client.iter_messages(entity, reply_to=tid, reverse=True, limit=2):
                        _ingest_msg_into_bucket(b, m, hint)
                    tot_res = await client.get_messages(entity, limit=0, reply_to=tid, filter=InputMessagesFilterVideo())
                    b["episodes_count"] = int(getattr(tot_res, "total", 0) or 0)
                stats["topics_checked"] += 1
                if pacing_sec > 0:
                    await asyncio.sleep(pacing_sec)
        else:
            def _non_forum_bucket(msg: Any) -> dict[str, Any]:
                text = str(getattr(msg, "message", "") or "")
                vmeta = _extract_video_meta(msg)
                p = parse_channel_video_post(text=text, filename=vmeta["filename"], duration_sec=vmeta["duration_sec"], media_type_hint=hint)
                t_key = _norm_key(p.get("title") or text[:60]) or f"msg{getattr(msg, 'id', 0)}"
                key = (t_key, p.get("year") or TARGET_YEAR)
                return buckets.setdefault(key, _new_bucket(chat_id, ch_ref))

            async for m in client.iter_messages(entity, search=str(TARGET_YEAR), limit=max_search):
                stats["search_2026_hits"] += 1
                _ingest_msg_into_bucket(_non_forum_bucket(m), m, hint)

            async for m in client.iter_messages(entity, limit=max_video_scan, filter=InputMessagesFilterVideo()):
                if time_budget_sec > 0 and (time.monotonic() - started) >= time_budget_sec:
                    stats["partial_timeout"] = True
                    break
                stats["video_msgs_checked"] += 1
                dt = getattr(m, "date", None)
                if dt is not None:
                    dt_utc = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
                    if dt_utc < YEAR_START_UTC:
                        break
                _ingest_msg_into_bucket(_non_forum_bucket(m), m, hint)
                if pacing_sec > 0 and stats["video_msgs_checked"] % 100 == 0:
                    await asyncio.sleep(pacing_sec)
    except FloodWaitError as fw:
        stats["flood_wait"] = True
        logger.warning("Donor inventory FloodWait (%ss) on %s", getattr(fw, "seconds", "?"), ch_ref)

    items = [_finalize_bucket(b, db_index) for b in buckets.values() if b["is_2026_hit"] and (b["title"] or b["topic_title"])]
    items.sort(key=lambda x: (x["in_db"], -(x["episodes_count"] or 0), x["title"]))
    stats["items_found"] = len(items)
    stats["missing_in_db"] = sum(1 for it in items if not it["in_db"])

    return {
        "donor_id": int(getattr(donor, "id", 0) or 0),
        "channel_title": ch_title,
        "channel_ref": ch_ref,
        "telegram_chat_id": chat_id,
        "is_forum": is_forum,
        "forwards_allowed": forwards_allowed,
        "scanned_at": datetime.now(timezone.utc).isoformat(),
        "stats": stats,
        "items": items,
    }


def format_inventory_summary(report: dict[str, Any]) -> str:
    st = report.get("stats") or {}
    fw = " (FloodWait!)" if st.get("flood_wait") else (" (qisman/vaqt chegarasi)" if st.get("partial_timeout") else "")
    mode = f"Forum ({st.get('topics_checked', 0)}/{st.get('topics_total', 0)} topic)" if report.get("is_forum") else "Oddiy kanal"
    fwd = "Ha" if report.get("forwards_allowed") else "YO'Q"
    return (
        f"📋 2026 Donor Inventar: {report.get('channel_title')}\n"
        f"🆔 Chat ID: {report.get('telegram_chat_id')} | {mode} | Forward: {fwd}\n"
        f"🔎 2026 qidiruv: {st.get('search_2026_hits', 0)} | Topildi: {st.get('items_found', 0)} | Bazada yo'q: {st.get('missing_in_db', 0)}{fw}"
    )


async def load_db_match_index(db: Any) -> list[dict[str, Any]]:
    from sqlalchemy import select
    from app.infrastructure.db.models.movie import MovieModel
    from app.infrastructure.db.models.series import SeriesModel

    rows: list[dict[str, Any]] = []
    for kind, model in (("movie", MovieModel), ("series", SeriesModel)):
        res = await db.execute(select(model.id, model.title, model.title_en, model.title_ru, model.release_year, model.publish_status))
        for r in res.all():
            rows.append({"kind": kind, "id": r[0], "title": r[1], "title_en": r[2], "title_ru": r[3], "year": r[4], "status": r[5]})
    return rows


async def send_inventory_report_to_admin(report: dict[str, Any], db: Any) -> bool:
    import httpx
    from sqlalchemy import select
    from app.core.config import settings as _cfg
    from app.infrastructure.db.models.smm import SmmSettingsModel

    token = (getattr(_cfg, "BOT_TOKEN", "") or os.getenv("BOT_TOKEN", "") or "").strip()
    admin_id = (await db.execute(select(SmmSettingsModel.admin_telegram_id).limit(1))).scalar_one_or_none()
    if not token or not admin_id:
        logger.warning("Donor inventory Telegram delivery skipped (token/admin_id missing)")
        return False
    fname = f"donor_{report.get('donor_id')}_2026_inventory.json"
    payload = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8")
    url = f"https://api.telegram.org/bot{token}/sendDocument"
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            url,
            data={"chat_id": str(admin_id), "caption": format_inventory_summary(report)[:1024]},
            files={"document": (fname, payload, "application/json")},
        )
        return resp.status_code == 200
