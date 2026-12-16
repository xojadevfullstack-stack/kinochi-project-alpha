"""Helpers for handling movies split into multiple parts (1-qism, 2-qism, ...) in donor bots."""
from __future__ import annotations

import asyncio
import html
import inspect
import logging
import re
from typing import Any, Callable, Optional

from scraper.queue_manager import QueueManager

logger = logging.getLogger(__name__)


def extract_movie_part_buttons(card_msg: Any) -> dict[int, tuple[int, int, str]]:
    """Return {part_num: (row, col, label)} for non-seasonal 2..6 part movie cards, else {}."""
    btns = getattr(card_msg, "buttons", None)
    if not isinstance(btns, (list, tuple)):
        return {}
    parts: dict[int, tuple[int, int, str]] = {}
    for r_i, row in enumerate(btns):
        if not isinstance(row, (list, tuple)):
            continue
        for c_i, b in enumerate(row):
            txt = (getattr(b, "text", None) or "").strip()
            low = txt.lower()
            if any(w in low for w in ("fasl", "mavsum", "keyingi", "oldingi")) or txt in ("▶️", "➡️", "»", "◀️", "⬅️", "«"):
                return {}
            if txt.isdigit():
                parts[int(txt)] = (r_i, c_i, txt)
            else:
                m = re.search(r"^\s*(\d+)\s*[-_]?\s*qism\b", low)
                if m:
                    parts[int(m.group(1))] = (r_i, c_i, txt)
    if not (2 <= len(parts) <= 6) or 1 not in parts:
        return {}
    return {k: parts[k] for k in sorted(parts)}


def _extract_quality_label(msg: Any) -> str | None:
    txt = f"{getattr(getattr(msg, 'file', None), 'name', '') or ''} {getattr(msg, 'text', '') or ''}".lower()
    for q in ("2160p", "1080p", "720p", "480p", "360p"):
        if q in txt or q[:-1] in txt:
            return q
    return None


def _is_within_limit(msg: Any, max_mb: float) -> bool:
    f_obj = getattr(msg, "file", None) or getattr(msg, "video", None)
    sz = getattr(f_obj, "size", 0) or 0
    return sz <= 0 or (sz / (1024 * 1024)) <= max_mb


async def _get_top_msg_id(client: Any, target_bot: str, fallback_id: int) -> int:
    top_id = fallback_id
    if hasattr(client, "iter_messages"):
        try:
            it = client.iter_messages(target_bot, limit=1)
            if hasattr(it, "__aiter__"):
                async for m in it:
                    if isinstance(getattr(m, "id", None), int) and m.id > top_id:
                        top_id = m.id
            elif asyncio.iscoroutine(it):
                it.close()
        except Exception:
            pass
    return top_id


def _summarize_msgs(msgs: list[Any]) -> str:
    parts = []
    for m in msgs[:3]:
        f = getattr(m, "file", None) or getattr(m, "video", None)
        sz = round((getattr(f, "size", 0) or 0) / 1048576, 1) if f else 0
        btns = [getattr(b, "text", "") for r in (getattr(m, "buttons", None) or []) for b in r][:4]
        txt = (getattr(m, "text", None) or "")[:30].replace("\n", " ")
        parts.append(f"id={getattr(m, 'id', None)},sz={sz}MB,btns={btns},t={txt!r}")
    return "; ".join(parts) or "empty"


async def _fetch_single_part(
    pipeline: Any,
    target_bot: str,
    card_msg: Any,
    part_num: int,
    fallback_pos: tuple[int, int, str],
    poll_fn: Callable[..., Any],
    is_video_fn: Callable[[Any], bool],
    max_file_size_mb: float = 1980.0,
    prev_part_msg: Any = None,
) -> tuple[Any | None, str | None]:
    click_target = None
    pos = None
    if prev_part_msg is not None and getattr(prev_part_msg, "buttons", None):
        pos = next(
            (
                (r_i, c_i, getattr(b, "text", "Keyingi") or "Keyingi")
                for r_i, row in enumerate(prev_part_msg.buttons or [])
                for c_i, b in enumerate(row)
                if "keyingi" in (getattr(b, "text", "") or "").lower()
            ),
            None,
        )
        if pos is not None:
            click_target = prev_part_msg
    if click_target is None:
        refreshed = await pipeline.client.get_messages(target_bot, ids=card_msg.id) if getattr(card_msg, "id", None) else card_msg
        cur_card = refreshed if (refreshed and getattr(refreshed, "buttons", None)) else card_msg
        pos = extract_movie_part_buttons(cur_card).get(part_num) or fallback_pos
        click_target = cur_card
    after_id = await _get_top_msg_id(pipeline.client, target_bot, getattr(click_target, "id", 0) or 0)
    _, flood = await pipeline.safe_click(click_target, pos[0], pos[1])
    if flood > 0:
        pipeline._last_multipart_diag = f"flood={flood}"
        return None, None
    await asyncio.sleep(2.0)

    def _is_actionable_btn_msg(m: Any) -> bool:
        if not getattr(m, "buttons", None):
            return False
        txt = (getattr(m, "raw_text", None) or getattr(m, "text", "") or "").lower()
        return "quyidagilardan birini tanlang" not in txt

    def _ready(msgs: list[Any]) -> bool:
        return any(is_video_fn(m) or _is_actionable_btn_msg(m) for m in msgs)

    replies = await poll_fn(pipeline.client, target_bot, after_id, timeout=16.0, condition=_ready)
    for m in replies:
        if is_video_fn(m) and _is_within_limit(m, 3980.0):
            return m, _extract_quality_label(m)

    # Check quality selection buttons either on new message or in-place edited card
    cand_q = next((m for m in replies if _is_actionable_btn_msg(m)), None)
    edited = None
    if cand_q is None and getattr(click_target, "id", None):
        edited = await pipeline.client.get_messages(target_bot, ids=click_target.id)
        if edited and is_video_fn(edited) and _is_within_limit(edited, 3980.0):
            return edited, _extract_quality_label(edited)
        if edited and getattr(edited, "buttons", None) and any(q in (getattr(b, "text", "") or "").lower() for r in edited.buttons for b in r for q in ("720", "1080", "480", "360")):
            cand_q = edited
    if cand_q and inspect.iscoroutinefunction(getattr(pipeline, "handle_sponsor_lock", None)):
        unlocked_q = await pipeline.handle_sponsor_lock(target_bot, cand_q)
        if is_video_fn(unlocked_q) and _is_within_limit(unlocked_q, max_file_size_mb):
            return unlocked_q, _extract_quality_label(unlocked_q)
        if unlocked_q is not None:
            cand_q = unlocked_q
    if cand_q:
        for q in ("720", "1080", "480", "360"):
            btn_rc = next(
                ((r_i, c_i, b.text) for r_i, row in enumerate(cand_q.buttons or []) for c_i, b in enumerate(row) if q in (getattr(b, "text", "") or "").lower()),
                None,
            )
            if not btn_rc:
                continue
            after_q_id = await _get_top_msg_id(pipeline.client, target_bot, getattr(cand_q, "id", 0) or 0)
            await cand_q.click(btn_rc[0], btn_rc[1])
            await asyncio.sleep(2.0)
            q_replies = await poll_fn(pipeline.client, target_bot, after_q_id, timeout=16.0, condition=lambda ms: any(is_video_fn(x) for x in ms))
            for qm in q_replies:
                if is_video_fn(qm) and _is_within_limit(qm, max_file_size_mb):
                    return qm, f"{q}p"
            if getattr(cand_q, "id", None):
                q_upd = await pipeline.client.get_messages(target_bot, ids=cand_q.id)
                if is_video_fn(q_upd) and _is_within_limit(q_upd, max_file_size_mb):
                    return q_upd, f"{q}p"
    pipeline._last_multipart_diag = f"card={getattr(click_target,'id',None)},after={after_id},pos={pos},replies=[{_summarize_msgs(replies)}],ed={_summarize_msgs([edited] if edited else [])}"[:180]
    return None, None


async def run_multipart_movie_if_applicable(
    pipeline: Any,
    *,
    item: Any,
    target_bot: str,
    card_msg: Any,
    part_btns: dict[int, tuple[int, int, str]],
    poll_fn: Callable[..., Any],
    is_video_fn: Callable[[Any], bool],
    enrich_fn: Callable[..., Any],
) -> Optional[bool]:
    """Fetch 2..6 movie parts unless TMDb classifies content as TV; return None to fall back to series."""
    meta = await enrich_fn(
        raw_title=item.title,
        year=getattr(item, "year", None),
        original_title=getattr(item, "original_title", None),
        media_type=getattr(item, "media_type", "movie"),
        tmdb_id=getattr(item, "tmdb_id", None),
    )
    if meta.get("tmdb_content_type") == "tv":
        logger.info(f"🔄 '{item.title}' TMDb bo'yicha TV serial ekan -> run_single_series ga qaytarildi.")
        return None

    ordered = sorted(part_btns.items())
    first_num, first_pos = ordered[0]
    first_msg, first_q = await _fetch_single_part(pipeline, target_bot, card_msg, first_num, first_pos, poll_fn, is_video_fn)
    if not first_msg:
        diag = getattr(pipeline, "_last_multipart_diag", "")
        err = f"multipart_part_fetch_failed:part={first_num}" + (f":{diag}" if diag else "")
        item.status = "needs_review"
        item.error_message = err
        QueueManager().update_status(item.id, "needs_review", error_message=err)
        return False

    collected: list[tuple[int, Any, str | None]] = [(first_num, first_msg, first_q)]
    for p_num, p_pos in ordered[1:]:
        await asyncio.sleep(2.5)
        p_msg, p_q = await _fetch_single_part(
            pipeline,
            target_bot,
            card_msg,
            p_num,
            p_pos,
            poll_fn,
            is_video_fn,
            prev_part_msg=collected[-1][1],
        )
        if not p_msg:
            logger.warning(f"⚠️ '{item.title}' {p_num}-qism olinmadi, multipart to'xtatildi.")
            diag = getattr(pipeline, "_last_multipart_diag", "")
            err = f"multipart_part_fetch_failed:part={p_num}" + (f":{diag}" if diag else "")
            item.status = "needs_review"
            item.error_message = err
            QueueManager().update_status(item.id, "needs_review", error_message=err)
            return False
        collected.append((p_num, p_msg, p_q))

    return await pipeline._process_pipeline(
        item=item,
        video_msg=first_msg,
        target_bot=target_bot,
        card_msg=card_msg,
        extra_parts=collected[1:],
        primary_part_number=first_num,
        primary_quality=first_q,
    )


def format_part_language(part_number: int | None, base_lang: str, quality_tag: str | None) -> str:
    """Format clear part label such as '1-qism (720p)' for multi-part movie translations."""
    if part_number is None:
        if quality_tag and quality_tag.lower() not in base_lang.lower():
            return f"{base_lang} ({quality_tag})"
        return base_lang
    prefix = f"{part_number}-qism"
    if quality_tag and quality_tag.lower() not in prefix.lower():
        return f"{prefix} ({quality_tag})"
    return f"{prefix} · {html.unescape(base_lang)}" if base_lang and base_lang != "O'zbekcha" else prefix
