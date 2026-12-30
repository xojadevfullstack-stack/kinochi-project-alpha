"""Batched Telegram channel digest for newly published movies & series."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import html
import json
import logging
import os
import re
from typing import Any, Optional

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.channel_announcer import _as_utc, detect_content_kind, format_episode_ranges
from app.core.bot_failover import build_bot_redirect_url, get_backup_bot_token, should_retry_with_backup
from app.core.config import settings
from app.infrastructure.db.models.channel_digest import ChannelDigestEntryModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import EpisodeModel, SeasonModel, SeriesModel
from app.infrastructure.db.models.smm import SmmSettingsModel
from app.infrastructure.db.models.translation import EpisodeTranslationModel, MovieTranslationModel

logger = logging.getLogger(__name__)
TASHKENT_TZ = timezone(timedelta(hours=5))
_KIND_META = (
    ("movie", "🎬", "Kino"),
    ("series", "📺", "Serial"),
    ("anime", "⛩", "Anime"),
    ("cartoon", "🧸", "Multfilm"),
    ("dorama", "🇰🇷", "Dorama"),
)
_KIND_ICON = {k: icon for k, icon, _ in _KIND_META}
_QUALITY_RE = re.compile(r"\b(2160p|4k|1080p|720p|480p|360p|240p)\b", re.IGNORECASE)


@dataclass
class DigestItemView:
    media_type: str
    media_id: int
    title: str
    release_year: Optional[int]
    code: str
    start_payload: str
    content_kind: str
    source_type: Optional[str] = None
    quality: Optional[str] = None
    duration_min: Optional[int] = None
    file_size_bytes: Optional[int] = None
    season_number: Optional[int] = None
    episode_numbers: list[int] = field(default_factory=list)
    poster_url: Optional[str] = None


def extract_quality_label(quality: Optional[str], language: Optional[str]) -> Optional[str]:
    q = (quality or "").strip()
    if q:
        return q
    m = _QUALITY_RE.search(language or "")
    return m.group(1).lower() if m else None


def height_to_quality(height: Optional[int]) -> Optional[str]:
    if not height or int(height) <= 0:
        return None
    h = int(height)
    for threshold, label in ((2160, "4k"), (1080, "1080p"), (720, "720p"), (480, "480p"), (360, "360p"), (240, "240p")):
        if h >= threshold:
            return label
    return None


def format_bytes_uz(size_bytes: Optional[int]) -> Optional[str]:
    if not size_bytes or size_bytes <= 0:
        return None
    if size_bytes >= 1024 ** 3:
        return f"{size_bytes / (1024 ** 3):.2f} GB"
    return f"{max(1, round(size_bytes / (1024 ** 2)))} MB"


def resolve_digest_button_columns(count: int) -> int:
    return 1 if count <= 1 else 2


def should_flush_digest(
    *,
    pending_count: int,
    oldest_created_at: Optional[datetime],
    now_utc: Optional[datetime] = None,
    batch_size: int = 6,
    interval_hours: int = 4,
    eod_hour: int = 22,
    force: bool = False,
    strict_batch: bool | None = None,
) -> bool:
    if pending_count <= 0:
        return False
    if force or pending_count >= max(1, int(batch_size)):
        return True
    if strict_batch is None:
        strict_batch = os.getenv("CHANNEL_DIGEST_STRICT_BATCH", "1").strip().lower() in {"1", "true", "yes", "on"}
    if strict_batch:
        return False
    if oldest_created_at is None:
        return False
    now = _as_utc(now_utc or datetime.now(timezone.utc))
    oldest = _as_utc(oldest_created_at)
    if (now - oldest) >= timedelta(hours=max(1, int(interval_hours))):
        return True
    now_loc, old_loc = now.astimezone(TASHKENT_TZ), oldest.astimezone(TASHKENT_TZ)
    return old_loc.date() < now_loc.date() or now_loc.hour >= eod_hour


def _tashkent_day_start_utc(now_utc: datetime) -> datetime:
    return _as_utc(now_utc).astimezone(TASHKENT_TZ).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)


async def enqueue_channel_digest(
    db: AsyncSession,
    *,
    media_type: str,
    media_id: int,
    season_number: Optional[int] = None,
    episode_number: Optional[int] = None,
    now_utc: Optional[datetime] = None,
) -> Optional[ChannelDigestEntryModel]:
    now = _as_utc(now_utc or datetime.now(timezone.utc))
    day_start = _tashkent_day_start_utc(now)

    if media_type == "movie":
        m = (await db.execute(select(MovieModel).options(selectinload(MovieModel.pages), selectinload(MovieModel.categories)).where(MovieModel.id == media_id))).scalar_one_or_none()
        if not m or m.publish_status != "published" or m.is_18_plus:
            return None
        recent_cutoff = now - timedelta(hours=18)
        existing = (
            await db.execute(
                select(ChannelDigestEntryModel).where(
                    ChannelDigestEntryModel.media_type == "movie",
                    ChannelDigestEntryModel.media_id == media_id,
                    (ChannelDigestEntryModel.status == "pending")
                    | (
                        (ChannelDigestEntryModel.status == "sent")
                        & (
                            (ChannelDigestEntryModel.sent_at >= day_start)
                            | (ChannelDigestEntryModel.sent_at >= recent_cutoff)
                            | (ChannelDigestEntryModel.created_at >= day_start)
                        )
                    ),
                )
            )
        ).scalars().first()
        if existing:
            return existing
        kind = detect_content_kind(page_ids=[p.id for p in m.pages], category_ids=[c.id for c in m.categories], genres_str=m.genres or "", is_series=False)
        entry = ChannelDigestEntryModel(
            media_type="movie", media_id=media_id, episode_numbers=[],
            source_type=m.source_type, content_kind=kind, status="pending", created_at=now, updated_at=now,
        )
        db.add(entry)
        await db.flush()
        return entry

    if media_type == "series":
        s = (await db.execute(select(SeriesModel).options(selectinload(SeriesModel.pages), selectinload(SeriesModel.categories)).where(SeriesModel.id == media_id))).scalar_one_or_none()
        if not s or s.publish_status != "published" or s.is_18_plus:
            return None
        s_num = int(season_number) if season_number is not None else None
        ep_num = int(episode_number) if episode_number is not None else None
        pending = (
            await db.execute(
                select(ChannelDigestEntryModel).where(
                    ChannelDigestEntryModel.media_type == "series",
                    ChannelDigestEntryModel.media_id == media_id,
                    ChannelDigestEntryModel.status == "pending",
                )
            )
        ).scalars().first()
        if pending:
            eps = {int(e) for e in (pending.episode_numbers or [])}
            if ep_num is not None:
                eps.add(ep_num)
            pending.episode_numbers = sorted(eps)
            if s_num is not None:
                pending.season_number = s_num
            pending.updated_at = now
            await db.flush()
            return pending
        cats = ", ".join(c.name for c in s.categories if c.name)
        kind = detect_content_kind(page_ids=[p.id for p in s.pages], category_ids=[c.id for c in s.categories], genres_str=cats, is_series=True)
        entry = ChannelDigestEntryModel(
            media_type="series", media_id=media_id, season_number=s_num,
            episode_numbers=[ep_num] if ep_num is not None else [],
            source_type=s.source_type, content_kind=kind, status="pending", created_at=now, updated_at=now,
        )
        db.add(entry)
        await db.flush()
        return entry
    return None


async def maybe_enqueue_channel_digest(
    db: AsyncSession, *, media_type: str, media_id: int, season_number: Optional[int] = None, episode_number: Optional[int] = None,
) -> Optional[ChannelDigestEntryModel]:
    if os.getenv("CHANNEL_DIGEST_ENABLED", "1").strip().lower() not in {"1", "true", "yes", "on"}:
        return None
    try:
        nested = db.begin_nested()
        if not hasattr(nested, "__aenter__"):
            if hasattr(nested, "close"):
                nested.close()
            return None
        async with nested:
            return await enqueue_channel_digest(db, media_type=media_type, media_id=media_id, season_number=season_number, episode_number=episode_number)
    except Exception as exc:
        logger.warning("Channel digest enqueue skipped (%s#%s): %s", media_type, media_id, exc)
        return None


async def _sync_today_published_for_digest(db: AsyncSession, now_utc: datetime) -> None:
    day_start = _tashkent_day_start_utc(now_utc)
    # movies.created_at / series.created_at are TIMESTAMP WITHOUT TIME ZONE (ignore updated_at from poster backfill).
    day_start_naive = day_start.replace(tzinfo=None)
    day_movies = (
        await db.execute(select(MovieModel.id).where(MovieModel.publish_status == "published", MovieModel.is_18_plus.is_(False), MovieModel.created_at >= day_start_naive))
    ).scalars().all()
    for mid in day_movies:
        await enqueue_channel_digest(db, media_type="movie", media_id=mid, now_utc=now_utc)
    day_series = (
        await db.execute(select(SeriesModel.id).where(SeriesModel.publish_status == "published", SeriesModel.is_18_plus.is_(False), SeriesModel.created_at >= day_start_naive))
    ).scalars().all()
    recent_cutoff = _as_utc(now_utc) - timedelta(hours=18)
    for sid in day_series:
        already_today = (
            await db.execute(
                select(ChannelDigestEntryModel.id).where(
                    ChannelDigestEntryModel.media_type == "series",
                    ChannelDigestEntryModel.media_id == sid,
                    (ChannelDigestEntryModel.status == "pending")
                    | (
                        (ChannelDigestEntryModel.status == "sent")
                        & (
                            (ChannelDigestEntryModel.sent_at >= day_start)
                            | (ChannelDigestEntryModel.sent_at >= recent_cutoff)
                            | (ChannelDigestEntryModel.created_at >= day_start)
                        )
                    ),
                )
                .limit(1)
            )
        ).scalars().first()
        if already_today is None:
            await enqueue_channel_digest(db, media_type="series", media_id=sid, now_utc=now_utc)


def _format_item_line(idx: int, item: DigestItemView) -> str:
    icon = _KIND_ICON.get(item.content_kind, "🎬")
    yr = f" ({item.release_year})" if item.release_year else ""
    ep_txt = ""
    if item.media_type == "series" and item.episode_numbers:
        s_pref = f"S{item.season_number}:" if item.season_number else ""
        ep_txt = f" [{s_pref}{format_episode_ranges(item.episode_numbers)}]"
    meta = [f"<code>{html.escape(item.code)}</code>"]
    if item.quality:
        meta.append(html.escape(item.quality))
    if item.duration_min and item.duration_min > 0:
        meta.append(f"{item.duration_min} daq")
    sz = format_bytes_uz(item.file_size_bytes)
    if sz:
        meta.append(sz)
    return f"<b>{idx}.</b> {icon} <b>{html.escape(item.title)}</b>{yr}{ep_txt}\n   └ {' · '.join(meta)}"


def _build_button_text(idx: int, item: DigestItemView) -> str:
    icon = _KIND_ICON.get(item.content_kind, "🎬")
    raw = f"{icon} {idx}. {item.title.strip()}"
    return raw if len(raw) <= 34 else raw[:31].rstrip() + "…"


def build_digest_batches(
    items: list[DigestItemView],
    *,
    bot_username: str,
    max_items_per_msg: int = 6,
    max_chars: int = 960,
) -> list[tuple[str, dict[str, Any], list[DigestItemView]]]:
    if not items:
        return []
    clean_bot = (bot_username or settings.BOT_USERNAME or "MediaPlusOfficialBot").strip().lstrip("@")
    counts = {k: sum(1 for it in items if it.content_kind == k) for k, _, _ in _KIND_META}
    kind_parts = [f"{icon} {lbl}: {counts[k]}" for k, icon, lbl in _KIND_META if counts[k] > 0]
    summary_hdr = f"🎬 <b>Yangi premyeralar</b>  ·  <i>{len(items)} ta media</i>"
    if len(kind_parts) > 1:
        summary_hdr += f"\n{' • '.join(kind_parts)}"
    footer = "\n\n👇 <i>Tomosha qilish uchun pastdan nomini tanlang</i>"

    chunks: list[list[tuple[int, DigestItemView]]] = []
    cur: list[tuple[int, DigestItemView]] = []
    cur_len = len(summary_hdr) + len(footer) + 24
    for idx, it in enumerate(items, start=1):
        line_len = len(_format_item_line(idx, it)) + 2
        if cur and (len(cur) >= max_items_per_msg or cur_len + line_len > max_chars):
            chunks.append(cur)
            cur = []
            cur_len = 80 + len(footer)
        cur.append((idx, it))
        cur_len += line_len
    if cur:
        chunks.append(cur)

    total_parts = len(chunks)
    out: list[tuple[str, dict[str, Any], list[DigestItemView]]] = []
    for p_idx, group in enumerate(chunks, start=1):
        part_tag = f" ({p_idx}/{total_parts})" if total_parts > 1 else ""
        head = f"{summary_hdr}{part_tag}" if p_idx == 1 else f"🎬 <b>Yangi premyeralar davomi{part_tag}</b>"
        body = "\n\n".join(_format_item_line(i, it) for i, it in group)
        text = f"{head}\n\n{body}{footer}"
        cols = resolve_digest_button_columns(len(group))
        btns = [{"text": _build_button_text(i, it), "url": build_bot_redirect_url(it.start_payload, bot_username=clean_bot)} for i, it in group]
        keyboard = [btns[i : i + cols] for i in range(0, len(btns), cols)]
        out.append((text, {"inline_keyboard": keyboard}, [it for _, it in group]))
    return out


def build_digest_messages(items: list[DigestItemView], *, bot_username: str, max_items_per_msg: int = 6, max_chars: int = 960) -> list[tuple[str, dict[str, Any]]]:
    return [(txt, mk) for txt, mk, _ in build_digest_batches(items, bot_username=bot_username, max_items_per_msg=max_items_per_msg, max_chars=max_chars)]


async def _send_digest_telegram_message(
    *,
    bot_token: str,
    chat_id: str,
    text: str,
    reply_markup: dict[str, Any],
    photo_bytes: Optional[bytes] = None,
    poster_url: Optional[str] = None,
) -> tuple[bool, Optional[int], Optional[str]]:
    markup_json = json.dumps(reply_markup)
    async with httpx.AsyncClient(timeout=25.0) as client:
        if photo_bytes:
            resp = await client.post(
                f"https://api.telegram.org/bot{bot_token}/sendPhoto",
                data={"chat_id": chat_id, "caption": text[:1024], "parse_mode": "HTML", "reply_markup": markup_json},
                files={"photo": ("digest.jpg", photo_bytes, "image/jpeg")},
            )
            if resp.status_code == 200 and resp.json().get("ok"):
                return True, resp.json()["result"]["message_id"], None
            if resp.status_code == 429:
                return False, None, f"429:{int(resp.json().get('parameters', {}).get('retry_after', 30))}"
        elif poster_url and poster_url.strip().startswith(("http://", "https://")):
            resp = await client.post(
                f"https://api.telegram.org/bot{bot_token}/sendPhoto",
                json={"chat_id": chat_id, "photo": poster_url.strip(), "caption": text[:1024], "parse_mode": "HTML", "reply_markup": markup_json},
            )
            if resp.status_code == 200 and resp.json().get("ok"):
                return True, resp.json()["result"]["message_id"], None
            if resp.status_code == 429:
                return False, None, f"429:{int(resp.json().get('parameters', {}).get('retry_after', 30))}"

        resp = await client.post(
            f"https://api.telegram.org/bot{bot_token}/sendMessage",
            json={"chat_id": chat_id, "text": text[:4096], "parse_mode": "HTML", "disable_web_page_preview": True, "reply_markup": markup_json},
        )
        if resp.status_code == 200 and resp.json().get("ok"):
            return True, resp.json()["result"]["message_id"], None
        if resp.status_code == 429:
            return False, None, f"429:{int(resp.json().get('parameters', {}).get('retry_after', 30))}"
        return False, None, f"HTTP {resp.status_code}: {resp.text[:180]}"


async def _inspect_storage_video_meta(*, bot_token: str, storage_chat_id: str, message_id: int) -> tuple[Optional[int], Optional[str]]:
    if not bot_token or not storage_chat_id or not message_id:
        return None, None
    async with httpx.AsyncClient(timeout=20.0) as client:
        fwd = await client.post(
            f"https://api.telegram.org/bot{bot_token}/forwardMessage",
            json={"chat_id": storage_chat_id, "from_chat_id": storage_chat_id, "message_id": int(message_id), "disable_notification": True},
        )
        js = fwd.json() if fwd.status_code == 200 else {}
        if not js.get("ok"):
            return None, None
        res = js["result"]
        try:
            media = res.get("video") or res.get("document") or {}
            sz = media.get("file_size")
            dims = [int(d) for d in (media.get("width"), media.get("height")) if d and int(d) > 0]
            q = height_to_quality(min(dims) if dims else None)
            return (int(sz) if sz and int(sz) > 0 else None), q
        finally:
            try:
                await client.post(
                    f"https://api.telegram.org/bot{bot_token}/deleteMessage",
                    json={"chat_id": storage_chat_id, "message_id": res["message_id"]},
                )
            except Exception:
                pass


async def _hydrate_translation_meta(
    tr: Any,
    *,
    bot_token: str,
    storage_chat_id: str,
    hydrate_budget: Optional[list[int]] = None,
) -> bool:
    changed = False
    if not getattr(tr, "quality", None):
        parsed = extract_quality_label(None, getattr(tr, "language", None))
        if parsed:
            tr.quality = parsed
            changed = True
    can_probe = hydrate_budget is None or hydrate_budget[0] > 0
    if (
        can_probe
        and getattr(tr, "storage_channel_message_id", None)
        and (not getattr(tr, "file_size_bytes", None) or not getattr(tr, "quality", None))
    ):
        if hydrate_budget is not None:
            hydrate_budget[0] -= 1
        sz, q = await _inspect_storage_video_meta(
            bot_token=bot_token,
            storage_chat_id=storage_chat_id,
            message_id=int(tr.storage_channel_message_id),
        )
        if sz and not getattr(tr, "file_size_bytes", None):
            tr.file_size_bytes = sz
            changed = True
        if q and not getattr(tr, "quality", None):
            tr.quality = q
            changed = True
    return changed


async def backfill_translation_media_meta(
    db: AsyncSession,
    *,
    bot_token: Optional[str] = None,
    storage_chat_id: Optional[str] = None,
    limit: int = 50,
) -> dict[str, int]:
    tok = (bot_token or os.getenv("BOT_TOKEN", "") or getattr(settings, "BOT_TOKEN", "")).strip()
    s_cid = str(storage_chat_id or os.getenv("STORAGE_CHANNEL_ID", "") or getattr(settings, "STORAGE_CHANNEL_ID", "")).strip()
    stats = {"movies_updated": 0, "episodes_updated": 0}
    if not tok or not s_cid:
        return stats
    m_rows = (
        await db.execute(
            select(MovieTranslationModel)
            .where(MovieTranslationModel.storage_channel_message_id.isnot(None))
            .where(MovieTranslationModel.file_size_bytes.is_(None) | MovieTranslationModel.quality.is_(None))
            .order_by(MovieTranslationModel.id.desc())
            .limit(max(1, limit))
        )
    ).scalars().all()
    for tr in m_rows:
        if await _hydrate_translation_meta(tr, bot_token=tok, storage_chat_id=s_cid):
            stats["movies_updated"] += 1
    rem = max(0, limit - len(m_rows))
    if rem > 0:
        e_rows = (
            await db.execute(
                select(EpisodeTranslationModel)
                .where(EpisodeTranslationModel.storage_channel_message_id.isnot(None))
                .where(EpisodeTranslationModel.file_size_bytes.is_(None) | EpisodeTranslationModel.quality.is_(None))
                .order_by(EpisodeTranslationModel.id.desc())
                .limit(rem)
            )
        ).scalars().all()
        for tr in e_rows:
            if await _hydrate_translation_meta(tr, bot_token=tok, storage_chat_id=s_cid):
                stats["episodes_updated"] += 1
    await db.flush()
    return stats


async def _load_digest_view(
    db: AsyncSession,
    entry: ChannelDigestEntryModel,
    *,
    bot_token: str = "",
    storage_chat_id: str = "",
    hydrate_budget: Optional[list[int]] = None,
) -> Optional[DigestItemView]:
    if entry.media_type == "movie":
        m = (await db.execute(select(MovieModel).options(selectinload(MovieModel.pages), selectinload(MovieModel.categories), selectinload(MovieModel.translations)).where(MovieModel.id == entry.media_id))).scalar_one_or_none()
        if not m or m.publish_status != "published" or m.is_18_plus:
            return None
        code = (m.short_code or m.code or "").strip()
        if not code:
            return None
        trs = [t for t in (m.translations or []) if t.telegram_file_id or t.storage_channel_message_id]
        if bot_token and storage_chat_id:
            for t in trs:
                if not getattr(t, "file_size_bytes", None) or not getattr(t, "quality", None):
                    await _hydrate_translation_meta(t, bot_token=bot_token, storage_chat_id=storage_chat_id, hydrate_budget=hydrate_budget)
        quals = sorted({q for t in trs if (q := extract_quality_label(getattr(t, "quality", None), t.language))})
        sz = sum(int(t.file_size_bytes) for t in trs if getattr(t, "file_size_bytes", None))
        return DigestItemView(
            media_type="movie", media_id=m.id, title=m.title, release_year=m.release_year, code=code,
            start_payload=f"m_{code}", content_kind=detect_content_kind(page_ids=[p.id for p in m.pages], category_ids=[c.id for c in m.categories], genres_str=m.genres or "", is_series=False),
            source_type=m.source_type, quality=", ".join(quals) if quals else None,
            duration_min=m.runtime, file_size_bytes=sz or None, poster_url=m.poster_url,
        )
    if entry.media_type == "series":
        s = (await db.execute(select(SeriesModel).options(selectinload(SeriesModel.pages), selectinload(SeriesModel.categories), selectinload(SeriesModel.seasons).selectinload(SeasonModel.episodes).selectinload(EpisodeModel.translations)).where(SeriesModel.id == entry.media_id))).scalar_one_or_none()
        if not s or s.publish_status != "published" or s.is_18_plus:
            return None
        eps = [ep for sn in (s.seasons or []) for ep in (sn.episodes or [])]
        ep_filter = set(int(x) for x in (entry.episode_numbers or []))
        target_eps = [ep for ep in eps if (not ep_filter or ep.episode_number in ep_filter)] or eps
        if bot_token and storage_chat_id:
            for ep in target_eps:
                for t in (ep.translations or []):
                    if not getattr(t, "file_size_bytes", None) or not getattr(t, "quality", None):
                        await _hydrate_translation_meta(t, bot_token=bot_token, storage_chat_id=storage_chat_id, hydrate_budget=hydrate_budget)
        quals = sorted({q for ep in target_eps for t in (ep.translations or []) if (q := extract_quality_label(getattr(t, "quality", None), t.language))})
        sizes = [int(t.file_size_bytes) for ep in target_eps for t in (ep.translations or []) if getattr(t, "file_size_bytes", None)]
        durs = [int(ep.duration) for ep in target_eps if getattr(ep, "duration", None)]
        cats = ", ".join(c.name for c in s.categories if c.name)
        return DigestItemView(
            media_type="series", media_id=s.id, title=s.title, release_year=s.release_year, code=f"s_{s.id}",
            start_payload=f"s_{s.id}", content_kind=detect_content_kind(page_ids=[p.id for p in s.pages], category_ids=[c.id for c in s.categories], genres_str=cats, is_series=True),
            source_type=s.source_type, quality=", ".join(quals) if quals else None,
            duration_min=round(sum(durs) / len(durs)) if durs else None, file_size_bytes=sum(sizes) if sizes else None,
            season_number=entry.season_number, episode_numbers=sorted(ep_filter), poster_url=s.poster_url,
        )
    return None


async def _acquire_digest_advisory_lock(db: AsyncSession) -> bool:
    """Prevent concurrent Render workers from flushing the same digest batch simultaneously."""
    try:
        from sqlalchemy import text

        bind = getattr(db, "bind", None)
        dialect_name = getattr(getattr(bind, "dialect", None), "name", "")
        if dialect_name != "postgresql":
            return True
        locked = (await db.execute(text("SELECT pg_try_advisory_xact_lock(74291001)"))).scalar()
        return bool(locked)
    except Exception:
        return True


async def send_digest_with_failover(
    *,
    primary_token: str,
    chat_id: str,
    text: str,
    reply_markup: dict[str, Any],
    photo_bytes: Optional[bytes] = None,
    poster_url: Optional[str] = None,
) -> tuple[bool, Optional[int], Optional[str]]:
    """Send channel digest with primary token, retrying with BACKUP_BOT_TOKEN on auth/ban errors."""
    ok, msg_id, send_err = await _send_digest_telegram_message(
        bot_token=primary_token, chat_id=chat_id, text=text, reply_markup=reply_markup, photo_bytes=photo_bytes, poster_url=poster_url,
    )
    if ok or not should_retry_with_backup(send_err):
        return ok, msg_id, send_err
    backup_tok = get_backup_bot_token()
    if not backup_tok or backup_tok == primary_token:
        return ok, msg_id, send_err
    logger.warning("Channel digest primary bot failed (%s); retrying with BACKUP_BOT_TOKEN", send_err)
    return await _send_digest_telegram_message(
        bot_token=backup_tok, chat_id=chat_id, text=text, reply_markup=reply_markup, photo_bytes=photo_bytes, poster_url=poster_url,
    )


async def flush_due_channel_digest(
    db: AsyncSession, *, bot_token: Optional[str] = None, channel_id: Optional[str] = None, bot_username: Optional[str] = None,
    force: bool = False, now_utc: Optional[datetime] = None,
) -> int:
    if os.getenv("CHANNEL_DIGEST_ENABLED", "1").strip().lower() not in {"1", "true", "yes", "on"}:
        return 0
    if not await _acquire_digest_advisory_lock(db):
        return 0
    now = _as_utc(now_utc or datetime.now(timezone.utc))
    cfg = (await db.execute(select(SmmSettingsModel).where(SmmSettingsModel.id == 1))).scalar_one_or_none()
    tok = (bot_token or os.getenv("BOT_TOKEN", "") or getattr(settings, "BOT_TOKEN", "")).strip()
    cid = str(channel_id or (cfg.telegram_channel_id if cfg else None) or os.getenv("SMM_TELEGRAM_CHANNEL_ID", "")).strip()
    b_user = (bot_username or (cfg.bot_username if cfg else None) or settings.BOT_USERNAME).strip()
    if not tok or not cid:
        logger.warning("Channel digest skipped: missing credentials (has_tok=%s, cid=%s)", bool(tok), bool(cid))
        return 0

    await _sync_today_published_for_digest(db, now)
    pending = list((await db.execute(select(ChannelDigestEntryModel).where(ChannelDigestEntryModel.status == "pending").order_by(ChannelDigestEntryModel.created_at.asc(), ChannelDigestEntryModel.id.asc()))).scalars().all())
    if not pending:
        return 0
    batch_sz = int(os.getenv("CHANNEL_DIGEST_BATCH_SIZE", "6") or 6)
    interval_h = int(os.getenv("CHANNEL_DIGEST_INTERVAL_HOURS", "4") or 4)
    if not should_flush_digest(pending_count=len(pending), oldest_created_at=pending[0].created_at, now_utc=now, batch_size=batch_sz, interval_hours=interval_h, force=force):
        return 0

    s_cid = str(os.getenv("STORAGE_CHANNEL_ID", "") or getattr(settings, "STORAGE_CHANNEL_ID", "")).strip()
    raw_h_lim = os.getenv("CHANNEL_DIGEST_HYDRATE_LIMIT", "").strip()
    hydrate_budget = [max(0, int(raw_h_lim)) if raw_h_lim.isdigit() else 10]
    views: list[DigestItemView] = []
    valid_entries: list[ChannelDigestEntryModel] = []
    for ent in pending:
        v = await _load_digest_view(db, ent, bot_token=tok, storage_chat_id=s_cid, hydrate_budget=hydrate_budget)
        if v is None:
            ent.status = "skipped"
            continue
        views.append(v)
        valid_entries.append(ent)
    if not views:
        await db.flush()
        return 0
    if not force and len(valid_entries) > batch_sz:
        views = views[:batch_sz]
        valid_entries = valid_entries[:batch_sz]

    from app.core.channel_digest_visuals import build_digest_banner_bytes, fetch_digest_poster_entries

    sent_msg_ids: list[int] = []
    sent_entries: list[ChannelDigestEntryModel] = []
    offset = 0
    b_key = now.astimezone(TASHKENT_TZ).strftime("%Y%m%d_%H%M")
    batches = build_digest_batches(views, bot_username=b_user)
    for b_idx, (text, markup, chunk_views) in enumerate(batches, start=1):
        chunk_count = len(chunk_views)
        poster_entries = await fetch_digest_poster_entries(
            [(offset + j + 1, v.title, v.poster_url) for j, v in enumerate(chunk_views)],
            max_count=6,
        )
        part_tag = f" • {b_idx}/{len(batches)}" if len(batches) > 1 else ""
        banner_bytes = build_digest_banner_bytes(
            poster_bytes_list=[raw for _, _, raw in poster_entries],
            titles=[t for _, t, _ in poster_entries],
            numbers=[n for n, _, _ in poster_entries],
            total_count=chunk_count,
            headline=f"Yangi premyeralar{part_tag}",
            subtitle=b_user,
        )
        first_url = next((v.poster_url for v in chunk_views if v.poster_url), None)
        ok, msg_id, send_err = await send_digest_with_failover(
            primary_token=tok,
            chat_id=cid,
            text=text,
            reply_markup=markup,
            photo_bytes=banner_bytes,
            poster_url=first_url,
        )
        if not ok:
            logger.warning("Channel digest send failed (chat_id=%s): %s", cid, send_err)
            break
        if msg_id:
            sent_msg_ids.append(msg_id)
        for ent in valid_entries[offset : offset + chunk_count]:
            ent.status = "sent"
            ent.sent_at = now
            ent.batch_key = b_key
            ent.telegram_message_ids = [msg_id] if msg_id else []
            sent_entries.append(ent)
        offset += chunk_count
    if not sent_entries:
        return 0
    await db.flush()
    return 1
