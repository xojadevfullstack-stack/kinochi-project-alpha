"""Automatic Telegram channel premiere & ongoing announcement batcher and sender."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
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

from app.core.bot_failover import build_bot_redirect_url, get_backup_bot_token, should_retry_with_backup
from app.core.config import settings
from app.infrastructure.db.models.channel_announcement import ChannelAnnouncementModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import SeasonModel, SeriesModel
from app.infrastructure.db.models.smm import SmmSettingsModel

logger = logging.getLogger(__name__)

_KIND_BADGES = {
    ("anime", False): "⛩ <b>Yangi Anime Premyerasi</b>",
    ("anime", True): "⛩ <b>Anime: Yangi qism</b>",
    ("dorama", False): "🇰🇷 <b>Yangi Dorama Premyerasi</b>",
    ("dorama", True): "🇰🇷 <b>Dorama: Yangi qism</b>",
    ("cartoon", False): "🧸 <b>Yangi Multfilm Premyerasi</b>",
    ("cartoon", True): "🧸 <b>Multfilm: Yangi qism</b>",
    ("series", False): "📺 <b>Yangi Serial Premyerasi</b>",
    ("series", True): "📺 <b>Serial: Yangi qism</b>",
    ("movie", False): "🎬 <b>Yangi Kino Premyerasi</b>",
}


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _parse_air_date(raw: Optional[str]) -> Optional[date]:
    s = (raw or "").strip()
    if len(s) >= 10:
        try:
            return date.fromisoformat(s[:10])
        except ValueError:
            return None
    if len(s) == 7 and s[:4].isdigit() and s[5:7].isdigit():
        try:
            return date(int(s[:4]), int(s[5:7]), 1)
        except ValueError:
            return None
    return None


def is_premiere_or_ongoing(
    release_year: Optional[int],
    *,
    is_18_plus: bool = False,
    publish_status: str = "published",
    is_series: bool = False,
    series_status: Optional[str] = None,
    tmdb_status: Optional[str] = None,
    in_production: bool = False,
    last_air_date: Optional[str] = None,
    now_utc: Optional[datetime] = None,
) -> tuple[bool, str]:
    """Allow only recent premieres (year >= current - 1) or genuinely airing ongoing series."""
    if str(publish_status or "").lower() != "published":
        return False, "not_published"
    if is_18_plus:
        return False, "adult_content"

    now = _as_utc(now_utc or datetime.now(timezone.utc))
    if release_year is not None and int(release_year) >= now.year - 1:
        return True, "recent_premiere"

    if is_series:
        t_stat = str(tmdb_status or "").strip().lower()
        s_stat = str(series_status or "").strip().lower()
        if t_stat in {"ended", "canceled"} and not in_production:
            return False, "series_ended_old"
        if s_stat == "completed" and not in_production:
            return False, "series_completed_old"
        air_d = _parse_air_date(last_air_date)
        if air_d is not None and (now.date() - air_d).days <= 365:
            return True, "ongoing_recent_air"
        if in_production and s_stat != "completed":
            return True, "ongoing_in_production"

    return False, "not_premiere"


def detect_content_kind(
    *,
    page_ids: list[int] | None = None,
    category_ids: list[int] | None = None,
    genres_str: str = "",
    is_series: bool = False,
) -> str:
    """Classify media into anime / dorama / cartoon / series / movie using existing DB relations."""
    pids = set(page_ids or [])
    cids = set(category_ids or [])
    g_low = (genres_str or "").lower()
    if 1 in pids or 2 in cids or "anime" in g_low:
        return "anime"
    if 5 in pids or 40 in cids or "dorama" in g_low:
        return "dorama"
    if 8 in pids or 22 in cids or "multfilm" in g_low or "animatsiya" in g_low:
        return "cartoon"
    return "series" if is_series else "movie"


def format_episode_ranges(ep_nums: list[int]) -> str:
    """Compress sorted unique episode numbers into compact Uzbek ranges (e.g. '1–4-qismlar')."""
    nums = sorted({int(e) for e in (ep_nums or []) if int(e) > 0})
    if not nums:
        return ""
    if len(nums) == 1:
        return f"{nums[0]}-qism"
    ranges: list[str] = []
    start = prev = nums[0]
    for n in nums[1:]:
        if n == prev + 1:
            prev = n
        else:
            ranges.append(f"{start}–{prev}" if start != prev else str(start))
            start = prev = n
    ranges.append(f"{start}–{prev}" if start != prev else str(start))
    return f"{', '.join(ranges)}-qismlar"


def _trim_description(raw: Optional[str], max_chars: int = 220) -> str:
    clean = re.sub(r"\s+", " ", (raw or "").strip())
    if not clean or max_chars <= 20:
        return ""
    if len(clean) <= max_chars:
        return clean
    cut = clean[: max_chars - 1].rsplit(" ", 1)[0].rstrip(" ,.;:-")
    return f"{cut}…" if cut else clean[: max_chars - 1] + "…"


def build_channel_announcement_post(
    *,
    kind: str,
    title: str,
    release_year: Optional[int],
    rating: Optional[float],
    genres: str,
    code: str,
    bot_username: str,
    start_payload: str,
    season_number: Optional[int] = None,
    episode_numbers: Optional[list[int]] = None,
    runtime: Optional[int] = None,
    description: Optional[str] = None,
    total_seasons: Optional[int] = None,
    total_episodes: Optional[int] = None,
) -> tuple[str, dict[str, Any]]:
    """Build HTML caption and single Watch inline URL button for the public Telegram channel."""
    ep_list = sorted({int(e) for e in (episode_numbers or []) if int(e) > 0})
    is_ep_update = bool(ep_list)
    badge = _KIND_BADGES.get((kind, is_ep_update), _KIND_BADGES[("movie", False)])
    lines = [badge, f"📌 <b>{html.escape(title)}</b>"]
    if is_ep_update and season_number:
        lines.append(f"🎞 <b>{int(season_number)}-mavsum • {format_episode_ranges(ep_list)}</b>")
    elif (total_seasons and int(total_seasons) > 0) or (total_episodes and int(total_episodes) > 0):
        parts = []
        if total_seasons and int(total_seasons) > 0:
            parts.append(f"{int(total_seasons)}-mavsum")
        if total_episodes and int(total_episodes) > 0:
            parts.append(f"{int(total_episodes)} ta qism")
        lines.append(f"📺 Mavjud: {' • '.join(parts)}")
    if release_year:
        lines.append(f"📅 Yil: {int(release_year)}")
    if rating:
        lines.append(f"⭐ Reyting: {float(rating):.1f} / 10")
    if runtime and int(runtime) > 0:
        lines.append(f"⏱ Davomiyligi: {int(runtime)} daqiqa")
    if genres:
        clean_g = re.sub(r"\s*,\s*|\s{2,}", " • ", genres.strip()).strip(" •")
        if clean_g:
            lines.append(f"🎭 Janr: {html.escape(clean_g)}")
    lines.append(f"🔑 Kod: <code>{html.escape(code)}</code>")

    footer = "\n👇 <i>Tomosha qilish uchun tugmani bosing</i>"
    desc_budget = min(220, max(0, 960 - len("\n".join(lines)) - len(footer)))
    short_desc = _trim_description(description, max_chars=desc_budget)
    if short_desc:
        lines.append(f"\n📝 <i>{html.escape(short_desc)}</i>")
    lines.append(footer)

    clean_bot = (bot_username or settings.BOT_USERNAME or "MediaPlusOfficialBot").strip().lstrip("@")
    watch_url = build_bot_redirect_url(start_payload, bot_username=clean_bot)
    markup = {"inline_keyboard": [[{"text": "▶️ Tomosha qilish", "url": watch_url}]]}
    return "\n".join(lines), markup


async def enqueue_channel_announcement(
    db: AsyncSession,
    *,
    media_type: str,
    media_id: int,
    season_number: Optional[int] = None,
    episode_number: Optional[int] = None,
    episode_code: Optional[str] = None,
    max_existing_episode: Optional[int] = None,
    tmdb_meta: Optional[dict[str, Any]] = None,
    batch_window_minutes: int = 15,
    now_utc: Optional[datetime] = None,
) -> Optional[ChannelAnnouncementModel]:
    """Validate premiere/ongoing rules, deduplicate, batch series episodes, and enqueue."""
    now = _as_utc(now_utc or datetime.now(timezone.utc))
    meta = tmdb_meta or {}

    if media_type == "movie":
        movie = await db.get(MovieModel, media_id)
        if not movie:
            return None
        ok, _ = is_premiere_or_ongoing(
            movie.release_year,
            is_18_plus=bool(movie.is_18_plus),
            publish_status=movie.publish_status,
            is_series=False,
            now_utc=now,
        )
        if not ok:
            return None
        existing = (
            await db.execute(
                select(ChannelAnnouncementModel).where(
                    ChannelAnnouncementModel.media_type == "movie",
                    ChannelAnnouncementModel.media_id == media_id,
                    ChannelAnnouncementModel.status.in_(("pending", "sent")),
                )
            )
        ).scalars().first()
        if existing:
            return existing
        ann = ChannelAnnouncementModel(
            media_type="movie",
            media_id=media_id,
            episode_numbers=[],
            status="pending",
            scheduled_at=now + timedelta(minutes=2),
        )
        db.add(ann)
        await db.flush()
        return ann

    if media_type == "series":
        series = await db.get(SeriesModel, media_id)
        if not series:
            return None
        ok, _ = is_premiere_or_ongoing(
            series.release_year,
            is_18_plus=bool(series.is_18_plus),
            publish_status=series.publish_status,
            is_series=True,
            series_status=series.status,
            tmdb_status=meta.get("tmdb_status"),
            in_production=bool(meta.get("in_production", False)),
            last_air_date=meta.get("last_air_date"),
            now_utc=now,
        )
        if not ok:
            return None
        if episode_number is not None and max_existing_episode is not None and int(episode_number) < int(max_existing_episode):
            return None

        s_num = int(season_number or 1)
        ep_num = int(episode_number) if episode_number is not None else None
        pending = (
            await db.execute(
                select(ChannelAnnouncementModel).where(
                    ChannelAnnouncementModel.media_type == "series",
                    ChannelAnnouncementModel.media_id == media_id,
                    ChannelAnnouncementModel.season_number == s_num,
                    ChannelAnnouncementModel.status == "pending",
                )
            )
        ).scalars().first()
        sched_target = now + timedelta(minutes=max(1, int(batch_window_minutes)))
        if pending:
            eps = set(int(e) for e in (pending.episode_numbers or []))
            if ep_num is not None:
                eps.add(ep_num)
            pending.episode_numbers = sorted(eps)
            if episode_code:
                pending.last_episode_code = episode_code
            if _as_utc(pending.scheduled_at) < sched_target:
                pending.scheduled_at = sched_target
            await db.flush()
            return pending

        if ep_num is not None:
            sent_rows = (
                await db.execute(
                    select(ChannelAnnouncementModel.episode_numbers).where(
                        ChannelAnnouncementModel.media_type == "series",
                        ChannelAnnouncementModel.media_id == media_id,
                        ChannelAnnouncementModel.season_number == s_num,
                        ChannelAnnouncementModel.status == "sent",
                    )
                )
            ).scalars().all()
            if any(ep_num in (row or []) for row in sent_rows):
                return None

        ann = ChannelAnnouncementModel(
            media_type="series",
            media_id=media_id,
            season_number=s_num,
            episode_numbers=[ep_num] if ep_num is not None else [],
            last_episode_code=episode_code,
            status="pending",
            scheduled_at=sched_target,
        )
        db.add(ann)
        await db.flush()
        return ann

    return None


async def maybe_enqueue_channel_announcement(
    db: AsyncSession,
    *,
    media_type: str,
    media_id: int,
    season_number: Optional[int] = None,
    episode_number: Optional[int] = None,
    episode_code: Optional[str] = None,
    max_existing_episode: Optional[int] = None,
    tmdb_meta: Optional[dict[str, Any]] = None,
    batch_window_minutes: int = 15,
) -> Optional[ChannelAnnouncementModel]:
    """Fail-open savepoint wrapper around enqueue_channel_announcement behind CHANNEL_ANNOUNCE_ENABLED."""
    flag = os.getenv("CHANNEL_ANNOUNCE_ENABLED", "1").strip().lower()
    if flag not in {"1", "true", "yes", "on"}:
        return None
    try:
        nested = db.begin_nested()
        if not hasattr(nested, "__aenter__"):
            if hasattr(nested, "close"):
                nested.close()
            return None
        async with nested:
            return await enqueue_channel_announcement(
                db,
                media_type=media_type,
                media_id=media_id,
                season_number=season_number,
                episode_number=episode_number,
                episode_code=episode_code,
                max_existing_episode=max_existing_episode,
                tmdb_meta=tmdb_meta,
                batch_window_minutes=batch_window_minutes,
            )
    except Exception as exc:
        logger.warning("Channel announcement enqueue skipped (%s#%s): %s", media_type, media_id, exc)
        return None


def _resolve_photo_ref(poster_url: Optional[str]) -> Optional[str]:
    url = (poster_url or "").strip()
    if not url:
        return None
    m = re.search(r"/api/v1/posters/tg/([A-Za-z0-9_\-]+)", url)
    if m:
        return m.group(1)
    return url if url.startswith(("http://", "https://")) else None


async def _send_telegram_announcement(
    *,
    bot_token: str,
    chat_id: str,
    caption: str,
    reply_markup: dict[str, Any],
    poster_url: Optional[str] = None,
) -> tuple[bool, Optional[int], Optional[str]]:
    photo_ref = _resolve_photo_ref(poster_url)
    markup_json = json.dumps(reply_markup)
    async with httpx.AsyncClient(timeout=20.0) as client:
        if photo_ref:
            resp = await client.post(
                f"https://api.telegram.org/bot{bot_token}/sendPhoto",
                json={"chat_id": chat_id, "photo": photo_ref, "caption": caption[:1024], "parse_mode": "HTML", "reply_markup": markup_json},
            )
            if resp.status_code == 200 and resp.json().get("ok"):
                return True, resp.json()["result"]["message_id"], None
            if resp.status_code == 429:
                ra = float(resp.json().get("parameters", {}).get("retry_after", 30))
                return False, None, f"429:{int(ra)}"

        raw_url = (poster_url or "").strip()
        if raw_url.startswith(("http://", "https://")):
            try:
                img_resp = await client.get(raw_url, follow_redirects=True)
                ctype = (img_resp.headers.get("content-type") or "image/jpeg").split(";")[0].strip()
                if img_resp.status_code == 200 and img_resp.content and ctype.startswith("image/"):
                    mp_resp = await client.post(
                        f"https://api.telegram.org/bot{bot_token}/sendPhoto",
                        data={"chat_id": chat_id, "caption": caption[:1024], "parse_mode": "HTML", "reply_markup": markup_json},
                        files={"photo": ("poster.jpg", img_resp.content, ctype)},
                    )
                    if mp_resp.status_code == 200 and mp_resp.json().get("ok"):
                        return True, mp_resp.json()["result"]["message_id"], None
                    if mp_resp.status_code == 429:
                        ra = float(mp_resp.json().get("parameters", {}).get("retry_after", 30))
                        return False, None, f"429:{int(ra)}"
            except Exception as img_exc:
                logger.debug("Poster multipart upload fallback skipped: %s", img_exc)

        msg_resp = await client.post(
            f"https://api.telegram.org/bot{bot_token}/sendMessage",
            json={"chat_id": chat_id, "text": caption[:4096], "parse_mode": "HTML", "reply_markup": markup_json},
        )
        if msg_resp.status_code == 200 and msg_resp.json().get("ok"):
            return True, msg_resp.json()["result"]["message_id"], None
        if msg_resp.status_code == 429:
            ra = float(msg_resp.json().get("parameters", {}).get("retry_after", 30))
            return False, None, f"429:{int(ra)}"
        return False, None, f"HTTP {msg_resp.status_code}: {msg_resp.text[:180]}"


async def send_announcement_with_failover(
    *,
    primary_token: str,
    chat_id: str,
    caption: str,
    reply_markup: dict[str, Any],
    poster_url: Optional[str] = None,
) -> tuple[bool, Optional[int], Optional[str]]:
    """Send channel announcement with primary token, retrying with BACKUP_BOT_TOKEN on auth/ban errors."""
    ok, msg_id, err = await _send_telegram_announcement(
        bot_token=primary_token, chat_id=chat_id, caption=caption, reply_markup=reply_markup, poster_url=poster_url,
    )
    if ok or not should_retry_with_backup(err):
        return ok, msg_id, err
    backup_tok = get_backup_bot_token()
    if not backup_tok or backup_tok == primary_token:
        return ok, msg_id, err
    logger.warning("Channel announcement primary bot failed (%s); retrying with BACKUP_BOT_TOKEN", err)
    return await _send_telegram_announcement(
        bot_token=backup_tok, chat_id=chat_id, caption=caption, reply_markup=reply_markup, poster_url=poster_url,
    )


async def flush_due_channel_announcements(
    db: AsyncSession,
    *,
    bot_token: Optional[str] = None,
    channel_id: Optional[str] = None,
    bot_username: Optional[str] = None,
    limit: int = 3,
    now_utc: Optional[datetime] = None,
) -> int:
    """Send due pending announcements to the configured Telegram channel."""
    now = _as_utc(now_utc or datetime.now(timezone.utc))
    cfg = (await db.execute(select(SmmSettingsModel).where(SmmSettingsModel.id == 1))).scalar_one_or_none()
    tok = (bot_token or os.getenv("BOT_TOKEN", "") or getattr(settings, "BOT_TOKEN", "")).strip()
    cid = str(channel_id or (cfg.telegram_channel_id if cfg else None) or os.getenv("SMM_TELEGRAM_CHANNEL_ID", "")).strip()
    b_user = (bot_username or (cfg.bot_username if cfg else None) or settings.BOT_USERNAME).strip()
    if not tok or not cid:
        return 0

    due_rows = (
        await db.execute(
            select(ChannelAnnouncementModel)
            .where(ChannelAnnouncementModel.status == "pending", ChannelAnnouncementModel.scheduled_at <= now)
            .order_by(ChannelAnnouncementModel.scheduled_at.asc(), ChannelAnnouncementModel.id.asc())
            .limit(limit)
        )
    ).scalars().all()
    sent_count = 0
    for ann in due_rows:
        caption = markup = poster_url = None
        if ann.media_type == "movie":
            m = (await db.execute(select(MovieModel).options(selectinload(MovieModel.pages), selectinload(MovieModel.categories)).where(MovieModel.id == ann.media_id))).scalar_one_or_none()
            if not m or m.publish_status != "published" or m.is_18_plus:
                ann.status = "skipped"
                continue
            kind = detect_content_kind(page_ids=[p.id for p in m.pages], category_ids=[c.id for c in m.categories], genres_str=m.genres or "", is_series=False)
            code = (m.short_code or m.code or "").strip()
            poster_url = m.poster_url
            caption, markup = build_channel_announcement_post(
                kind=kind, title=m.title, release_year=m.release_year, rating=m.imdb_rating or m.tmdb_rating,
                genres=m.genres or "", code=code, bot_username=b_user, start_payload=code,
                runtime=getattr(m, "runtime", None), description=getattr(m, "description", None),
            )
        elif ann.media_type == "series":
            s = (
                await db.execute(
                    select(SeriesModel)
                    .options(
                        selectinload(SeriesModel.pages),
                        selectinload(SeriesModel.categories),
                        selectinload(SeriesModel.seasons).selectinload(SeasonModel.episodes),
                    )
                    .where(SeriesModel.id == ann.media_id)
                )
            ).scalar_one_or_none()
            if not s or s.publish_status != "published" or s.is_18_plus:
                ann.status = "skipped"
                continue
            cat_names = ", ".join(c.name for c in s.categories if c.name)
            kind = detect_content_kind(page_ids=[p.id for p in s.pages], category_ids=[c.id for c in s.categories], genres_str=cat_names, is_series=True)
            ep_nums = ann.episode_numbers or []
            start_payload = ann.last_episode_code if len(ep_nums) == 1 and ann.last_episode_code else f"s_{s.id}"
            display_code = ann.last_episode_code if len(ep_nums) == 1 and ann.last_episode_code else f"s_{s.id}"
            poster_url = s.poster_url
            total_seasons = len(s.seasons or [])
            total_episodes = sum(len(getattr(sn, "episodes", []) or []) for sn in (s.seasons or []))
            caption, markup = build_channel_announcement_post(
                kind=kind, title=s.title, release_year=s.release_year, rating=s.imdb_rating or s.tmdb_rating,
                genres=cat_names, code=display_code, bot_username=b_user, start_payload=start_payload,
                season_number=ann.season_number, episode_numbers=ep_nums,
                description=getattr(s, "description", None),
                total_seasons=total_seasons, total_episodes=total_episodes,
            )
        if not caption or not markup:
            ann.status = "skipped"
            continue

        ok, msg_id, err = await send_announcement_with_failover(
            primary_token=tok, chat_id=cid, caption=caption, reply_markup=markup, poster_url=poster_url,
        )
        if ok:
            ann.status = "sent"
            ann.sent_at = now
            ann.telegram_message_id = msg_id
            ann.error_message = None
            sent_count += 1
        elif err and err.startswith("429:"):
            wait_s = int(err.split(":", 1)[1] or "30")
            ann.scheduled_at = now + timedelta(seconds=max(10, wait_s))
            ann.error_message = err
        else:
            ann.status = "failed"
            ann.error_message = err
    await db.flush()
    return sent_count
