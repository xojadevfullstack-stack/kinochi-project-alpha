"""On-demand SMM social metrics aggregator (Zernio TikTok + Telegram + optional YouTube)."""

import asyncio
from datetime import datetime, timedelta, timezone
import json
import logging
import os
import re
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.core.cache import get_cache, set_cache
from app.core.config import settings
from app.infrastructure.db.models.smm import SmmClipJobModel, SmmSettingsModel

logger = logging.getLogger(__name__)

_STATS_CACHE_KEY = "cache:smm:stats_summary"
_STATS_CACHE_TTL_SEC = 300
_TG_USERNAME_CACHE: dict[str, str] = {}


def _parse_compact_count(raw: str | int | float | None) -> int:
    """Convert Telegram/social view strings like '1.2K', '3M', '1 250' into integers."""
    if raw is None:
        return 0
    if isinstance(raw, (int, float)):
        return max(0, int(raw))
    text = str(raw).strip().replace("\xa0", "").replace(" ", "").replace(",", "")
    if not text:
        return 0
    mult = 1
    upper = text.upper()
    if upper.endswith("K"):
        mult, text = 1_000, text[:-1]
    elif upper.endswith("M"):
        mult, text = 1_000_000, text[:-1]
    try:
        return max(0, int(round(float(text) * mult)))
    except ValueError:
        return 0


async def fetch_zernio_tiktok_stats(zernio_api_key: str) -> dict[str, dict[str, Any]]:
    """Fetch per-post TikTok metrics from Zernio /api/v1/analytics indexed by post_id."""
    if not zernio_api_key:
        return {}
    metrics_by_id: dict[str, dict[str, Any]] = {}
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                "https://zernio.com/api/v1/analytics?limit=100",
                headers={"Authorization": f"Bearer {zernio_api_key}"},
            )
            if resp.status_code != 200:
                logger.warning("Zernio analytics returned %s: %s", resp.status_code, resp.text[:200])
                return {}
            data = resp.json()
    except Exception as exc:
        logger.warning("Zernio analytics fetch failed: %s", exc)
        return {}
    for post in data.get("posts") or []:
        if (post.get("platform") or "").lower() != "tiktok":
            continue
        an = post.get("analytics") or {}
        entry = {
            "views": int(an.get("views") or 0),
            "likes": int(an.get("likes") or 0),
            "comments": int(an.get("comments") or 0),
            "shares": int(an.get("shares") or 0),
            "saves": int(an.get("saves") or 0),
            "completion_rate": float(an.get("completionRate") or 0.0),
        }
        for key in (post.get("latePostId"), post.get("_id")):
            if key:
                metrics_by_id[str(key)] = entry
    return metrics_by_id


async def resolve_telegram_channel_username(channel_ref: str | None, bot_token: str | None) -> str | None:
    """Resolve public @username from @slug or numeric chat_id via Bot API getChat."""
    raw = (channel_ref or "").strip()
    if not raw:
        return None
    if raw.startswith("@"):
        return raw.lstrip("@")
    if raw in _TG_USERNAME_CACHE:
        return _TG_USERNAME_CACHE[raw]
    if not bot_token or not raw.lstrip("-").isdigit():
        return None
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(
                f"https://api.telegram.org/bot{bot_token}/getChat",
                params={"chat_id": raw},
            )
        if resp.status_code == 200:
            uname = (resp.json().get("result") or {}).get("username")
            if uname:
                _TG_USERNAME_CACHE[raw] = str(uname).lstrip("@")
                return _TG_USERNAME_CACHE[raw]
    except Exception as exc:
        logger.warning("Telegram getChat username resolution failed for %s: %s", raw, exc)
    return None


async def fetch_telegram_post_stats(username: str, post_id: str) -> dict[str, int] | None:
    """Fetch public channel post views & reactions via official Telegram embed widget."""
    if not username or not post_id or not str(post_id).isdigit():
        return None
    url = f"https://t.me/{username}/{post_id}?embed=1"
    try:
        async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
            resp = await client.get(url)
        if resp.status_code != 200:
            return None
        views_match = re.search(r'tgme_widget_message_views[^>]*>([^<]+)<', resp.text)
        views = _parse_compact_count(views_match.group(1)) if views_match else 0
        reacts = sum(
            _parse_compact_count(cnt)
            for cnt in re.findall(r'tgme_reaction[^>]*>.*?<b>([^<]+)</b>', resp.text, flags=re.S)
        )
        return {"views": views, "reactions": reacts}
    except Exception as exc:
        logger.warning("Telegram embed fetch failed for %s/%s: %s", username, post_id, exc)
        return None


async def fetch_youtube_video_stats(video_ids: list[str], api_key: str) -> dict[str, dict[str, int]]:
    """Fetch YouTube Data API v3 view/like/comment statistics in batches of 50."""
    if not api_key or not video_ids:
        return {}
    out: dict[str, dict[str, int]] = {}
    async with httpx.AsyncClient(timeout=12.0) as client:
        for i in range(0, len(video_ids), 50):
            chunk = video_ids[i : i + 50]
            try:
                resp = await client.get(
                    "https://www.googleapis.com/youtube/v3/videos",
                    params={"part": "statistics", "id": ",".join(chunk), "key": api_key},
                )
                if resp.status_code != 200:
                    logger.warning("YouTube Data API returned %s: %s", resp.status_code, resp.text[:200])
                    continue
                items = resp.json().get("items") or []
            except Exception as exc:
                logger.warning("YouTube Data API fetch failed: %s", exc)
                continue
            for item in items:
                vid = item.get("id")
                st = item.get("statistics") or {}
                if vid:
                    out[str(vid)] = {
                        "views": int(st.get("viewCount") or 0),
                        "likes": int(st.get("likeCount") or 0),
                        "comments": int(st.get("commentCount") or 0),
                    }
    return out


_NOISE_HASHTAGS = {"kino", "uzbekkino", "tarjimakinolar", "kinokod", "mediaplus", "serial", "fakt"}


def _extract_movie_code_from_caption(caption: str | None) -> str | None:
    """Extract our unique Kinochi movie/series code from a Meta/Telegram caption."""
    text = str(caption or "")
    m_labeled = re.search(r"(?:Kino\s+kodi|Kod)\s*:\s*#?([A-Za-z0-9_]{2,16})", text, flags=re.IGNORECASE)
    if m_labeled:
        return m_labeled.group(1)
    for tag in re.findall(r"#([A-Za-z0-9_]{3,12})\b", text):
        if tag.lower() not in _NOISE_HASHTAGS and (tag.isdigit() or any(ch.isdigit() for ch in tag) or tag.isupper()):
            return tag
    return None


def _extract_make_items(payload: Any) -> list[dict[str, Any]]:
    """Flatten Make.com JSON responses, including strings and malformed unbracketed objects."""
    if isinstance(payload, str):
        text = payload.strip()
        if not text:
            return []
        try:
            return _extract_make_items(json.loads(text))
        except Exception:
            decoder = json.JSONDecoder()
            parsed: list[dict[str, Any]] = []
            idx = 0
            while idx < len(text):
                brace = text.find("{", idx)
                if brace == -1:
                    break
                # Skip outer wrapper `{"items": ...` so raw_decode finds inner post dicts
                if brace == 0 and re.match(r'^\{\s*"(?:items|posts|data|media)"\s*:', text):
                    idx = text.find(":", brace) + 1
                    continue
                try:
                    obj, end_idx = decoder.raw_decode(text, brace)
                    if isinstance(obj, dict):
                        parsed.extend(_extract_make_items(obj))
                    idx = max(end_idx, brace + 1)
                except Exception:
                    idx = brace + 1
            return parsed

    out: list[dict[str, Any]] = []
    if isinstance(payload, list):
        for elem in payload:
            out.extend(_extract_make_items(elem))
        return out
    if isinstance(payload, dict):
        for key in ("items", "posts", "data", "media"):
            if isinstance(payload.get(key), (list, str)):
                out.extend(_extract_make_items(payload[key]))
                return out
        if any(k in payload for k in ("post_id", "id", "media_id", "movie_code", "caption", "views", "likes")):
            out.append(payload)
    return out


async def fetch_make_platform_stats(webhook_url: str, platform: str, limit: int = 20) -> tuple[bool, list[dict[str, Any]]]:
    """Trigger Make Router branch (`action=stats`) and parse returned JSON items."""
    url = (webhook_url or "").strip()
    if not url:
        return False, []
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(url, json={"action": "stats", "platform": platform, "limit": limit})
        if resp.status_code >= 400:
            logger.warning("Make %s stats webhook HTTP %s: %s", platform, resp.status_code, resp.text[:200])
            return False, []
        raw_text = (resp.text or "").strip()
        if not raw_text or raw_text.lower() == "accepted":
            return False, []
        try:
            body: Any = resp.json()
        except Exception:
            body = raw_text
        return True, _extract_make_items(body)
    except Exception as exc:
        logger.warning("Make %s stats webhook failed: %s", platform, exc)
        return False, []


def _normalize_external_stat_item(item: dict[str, Any], now_iso: str) -> tuple[str | None, str | None, dict[str, Any]]:
    """Normalize diverse Make/Meta JSON field names into unified SMM stat metrics."""
    post_id = item.get("post_id") or item.get("media_id") or item.get("id")
    code = item.get("movie_code") or _extract_movie_code_from_caption(
        item.get("caption") or item.get("message") or item.get("description")
    )
    views = int(item.get("views") or item.get("video_views") or item.get("plays") or item.get("reach") or 0)
    likes = int(item.get("likes") or item.get("reactions") or item.get("like_count") or 0)
    comments = int(item.get("comments") or item.get("comments_count") or 0)
    shares = int(item.get("shares") or item.get("shares_count") or 0)
    saves = int(item.get("saves") or item.get("saved") or 0)
    stats = {"views": views, "likes": likes, "comments": comments, "shares": shares, "saves": saves, "synced_at": now_iso}
    return (str(post_id).strip() if post_id else None), (str(code).strip() if code else None), stats


def _match_and_apply_external_items(
    jobs: list[SmmClipJobModel],
    platform: str,
    items: list[dict[str, Any]],
    now_iso: str,
) -> int:
    """Match Make/Meta items to jobs by post_id first, then newest job matching movie_code."""
    if not items:
        return 0
    by_pid: dict[str, SmmClipJobModel] = {}
    by_code: dict[str, SmmClipJobModel] = {}
    for job in sorted(jobs, key=lambda j: j.id, reverse=True):
        st = (job.platforms_status or {}).get(platform)
        if isinstance(st, dict):
            pid = str(st.get("post_id") or "").strip()
            if pid and pid.lower() != "accepted":
                by_pid.setdefault(pid, job)
        by_code.setdefault(str(job.movie_code).strip(), job)

    merged: dict[int, tuple[SmmClipJobModel, str | None, dict[str, Any]]] = {}
    for item in items:
        pid, code, stats = _normalize_external_stat_item(item, now_iso)
        target = (by_pid.get(pid) if pid else None) or (by_code.get(code) if code else None)
        if not target:
            continue
        if target.id not in merged:
            merged[target.id] = (target, pid, dict(stats))
            continue
        _, prev_pid, prev_stats = merged[target.id]
        for metric in ("views", "likes", "comments", "shares", "saves"):
            prev_stats[metric] = max(int(prev_stats.get(metric) or 0), int(stats.get(metric) or 0))
        if not prev_pid and pid:
            merged[target.id] = (target, pid, prev_stats)

    # Anti-clone guard: if >= 5 distinct posts report the exact same non-zero views
    # (caused by Make insights using a hardcoded sample post ID), discard cloned views.
    nz_views = [st["views"] for _, _, st in merged.values() if st["views"] > 0]
    if len(nz_views) >= 5 and len(set(nz_views)) == 1:
        logger.warning(
            "Make %s insights returned identical views=%s across %s posts (likely hardcoded Post ID); discarding cloned views",
            platform,
            nz_views[0],
            len(nz_views),
        )
        for _, _, st in merged.values():
            st["views"] = 0

    for target, pid, stats in merged.values():
        ps = {k: (dict(v) if isinstance(v, dict) else v) for k, v in (target.platforms_status or {}).items()}
        entry = dict(ps.get(platform) or {"enabled": True, "status": "published", "error": None})
        if pid and (not entry.get("post_id") or str(entry.get("post_id")).lower() == "accepted"):
            entry["post_id"] = pid
        entry["stats"] = stats
        ps[platform] = entry
        target.platforms_status = ps
        flag_modified(target, "platforms_status")
    return len(merged)


async def apply_make_stats_ingest(
    db: AsyncSession,
    platform: str,
    items: list[dict[str, Any]],
) -> dict[str, Any]:
    """Persist pushed Make.com Facebook/Instagram metrics and return updated count."""
    jobs = (
        await db.execute(select(SmmClipJobModel).where(SmmClipJobModel.status == "completed"))
    ).scalars().all()
    now_iso = datetime.now(timezone.utc).isoformat()
    updated = _match_and_apply_external_items(list(jobs), platform, items, now_iso)
    await db.flush()
    summary = _aggregate_jobs_summary(list(jobs), last_synced_at=now_iso)
    await set_cache(_STATS_CACHE_KEY, summary, ttl_seconds=_STATS_CACHE_TTL_SEC)
    return {"updated": updated, "summary": summary}


def _build_platform_connection_meta() -> dict[str, tuple[bool, str | None]]:
    """Report honest API connection availability without fabricating metrics."""
    zernio_ok = bool((os.getenv("ZERNIO_API_KEY") or "").strip())
    tg_ok = bool((os.getenv("BOT_TOKEN") or settings.BOT_TOKEN or "").strip())
    yt_ok = bool((os.getenv("YOUTUBE_API_KEY") or "").strip())
    return {
        "tiktok": (zernio_ok, None if zernio_ok else "ZERNIO_API_KEY ulanmagan"),
        "telegram": (tg_ok, None if tg_ok else "Telegram kanal/bot ulanmagan"),
        "youtube": (yt_ok, None if yt_ok else "YOUTUBE_API_KEY ulanmagan"),
        "instagram": (False, "Meta / Make Router ulanmagan"),
        "facebook": (False, "Meta / Make Router ulanmagan"),
    }


def _aggregate_jobs_summary(
    jobs: list[SmmClipJobModel],
    *,
    last_synced_at: str | None = None,
    tg_connected_override: bool | None = None,
    make_connected: dict[str, bool] | None = None,
    days: int = 0,
) -> dict[str, Any]:
    """Aggregate stored per-clip platform statistics and per-platform daily trends."""
    conn_meta = _build_platform_connection_meta()
    if tg_connected_override is not None:
        conn_meta["telegram"] = (
            tg_connected_override,
            None if tg_connected_override else "Ommaviy kanal @username topilmadi",
        )

    tz_local = timezone(timedelta(hours=5))
    today_local = datetime.now(tz_local).date()
    safe_days = max(0, int(days or 0))
    start_date = (today_local - timedelta(days=safe_days - 1)) if safe_days > 0 else None

    platforms: dict[str, dict[str, Any]] = {}
    daily_buckets: dict[str, dict[str, dict[str, Any]]] = {}
    observed_dates: set[str] = set()
    for plat, (connected, reason) in conn_meta.items():
        platforms[plat] = {
            "connected": connected,
            "reason": reason,
            "views": 0,
            "likes": 0,
            "comments": 0,
            "shares": 0,
            "saves": 0,
            "posts_with_stats": 0,
            "published_posts": 0,
            "daily_trend": [],
        }
        daily_buckets[plat] = {}

    latest_sync = last_synced_at
    for job in jobs:
        job_dt = getattr(job, "scheduled_at", None) or getattr(job, "created_at", None) or datetime.now(timezone.utc)
        if job_dt.tzinfo is None:
            job_dt = job_dt.replace(tzinfo=timezone.utc)
        job_date = job_dt.astimezone(tz_local).date()

        ps = job.platforms_status or {}
        for plat, state in ps.items():
            if plat not in platforms or not isinstance(state, dict):
                continue
            p_date = job_date
            pub_raw = state.get("published_at")
            if pub_raw:
                try:
                    p_dt = datetime.fromisoformat(str(pub_raw).replace("Z", "+00:00"))
                    if p_dt.tzinfo is None:
                        p_dt = p_dt.replace(tzinfo=timezone.utc)
                    p_date = p_dt.astimezone(tz_local).date()
                except ValueError:
                    p_date = job_date
            if start_date is not None and (p_date < start_date or p_date > today_local):
                continue
            date_key = p_date.isoformat()
            observed_dates.add(date_key)

            bucket = daily_buckets[plat].setdefault(
                date_key,
                {"date": date_key, "views": 0, "likes": 0, "comments": 0, "shares": 0, "posts": 0},
            )
            if state.get("status") == "published":
                platforms[plat]["published_posts"] += 1
                bucket["posts"] += 1
            stats = state.get("stats")
            if isinstance(stats, dict) and stats:
                v = int(stats.get("views") or 0)
                lk = int(stats.get("likes") or 0)
                cm = int(stats.get("comments") or 0)
                sh = int(stats.get("shares") or 0)
                platforms[plat]["views"] += v
                platforms[plat]["likes"] += lk
                platforms[plat]["comments"] += cm
                platforms[plat]["shares"] += sh
                platforms[plat]["saves"] += int(stats.get("saves") or 0)
                platforms[plat]["posts_with_stats"] += 1
                bucket["views"] += v
                bucket["likes"] += lk
                bucket["comments"] += cm
                bucket["shares"] += sh
                synced = stats.get("synced_at")
                if synced and (not latest_sync or str(synced) > str(latest_sync)):
                    latest_sync = str(synced)

    if safe_days > 0 and start_date is not None:
        date_axis = [(start_date + timedelta(days=i)).isoformat() for i in range(safe_days)]
    elif observed_dates:
        min_d = datetime.fromisoformat(min(observed_dates)).date()
        max_d = max(today_local, datetime.fromisoformat(max(observed_dates)).date())
        span = min(45, (max_d - min_d).days + 1)
        axis_start = max_d - timedelta(days=span - 1)
        date_axis = [(axis_start + timedelta(days=i)).isoformat() for i in range(span)]
    else:
        date_axis = [(today_local - timedelta(days=6 - i)).isoformat() for i in range(7)]

    for plat in platforms:
        platforms[plat]["daily_trend"] = [
            daily_buckets[plat].get(
                dk,
                {"date": dk, "views": 0, "likes": 0, "comments": 0, "shares": 0, "posts": 0},
            )
            for dk in date_axis
        ]

    for plat in ("facebook", "instagram"):
        override_val = (make_connected or {}).get(plat)
        if override_val is True or platforms[plat]["posts_with_stats"] > 0:
            platforms[plat]["connected"] = True
            platforms[plat]["reason"] = None

    totals = {
        "views": sum(p["views"] for p in platforms.values()),
        "likes": sum(p["likes"] for p in platforms.values()),
        "comments": sum(p["comments"] for p in platforms.values()),
        "shares": sum(p["shares"] for p in platforms.values()),
        "saves": sum(p["saves"] for p in platforms.values()),
        "posts_with_stats": sum(p["posts_with_stats"] for p in platforms.values()),
    }
    return {"days": safe_days, "totals": totals, "platforms": platforms, "last_synced_at": latest_sync}


async def summarize_smm_social_stats(db: AsyncSession, days: int = 0) -> dict[str, Any]:
    """Read persisted SMM clip metrics quickly from DB without hitting external APIs."""
    jobs = (
        await db.execute(select(SmmClipJobModel).where(SmmClipJobModel.status == "completed"))
    ).scalars().all()
    return _aggregate_jobs_summary(list(jobs), days=days)


async def sync_smm_social_stats(
    db: AsyncSession,
    *,
    force: bool = False,
    include_make: bool = False,
) -> dict[str, Any]:
    """Sync live SMM clip metrics from Zernio, Telegram embed, optional YouTube, and Make Router."""
    if not force:
        cached = await get_cache(_STATS_CACHE_KEY)
        if isinstance(cached, dict) and "totals" in cached:
            return cached

    cfg = (await db.execute(select(SmmSettingsModel).where(SmmSettingsModel.id == 1))).scalar_one_or_none()
    jobs = (
        await db.execute(select(SmmClipJobModel).where(SmmClipJobModel.status == "completed"))
    ).scalars().all()

    zernio_key = (os.getenv("ZERNIO_API_KEY") or "").strip()
    yt_key = (os.getenv("YOUTUBE_API_KEY") or "").strip()
    bot_token = (os.getenv("BOT_TOKEN") or settings.BOT_TOKEN or "").strip()
    tg_channel_ref = (cfg.telegram_channel_id if cfg and cfg.telegram_channel_id else None) or os.getenv("SMM_TELEGRAM_CHANNEL_ID")

    tiktok_map = await fetch_zernio_tiktok_stats(zernio_key) if zernio_key else {}
    tg_username = await resolve_telegram_channel_username(tg_channel_ref, bot_token)

    yt_ids = [
        str(st.get("post_id"))
        for j in jobs
        for st in [((j.platforms_status or {}).get("youtube") or {})]
        if isinstance(st, dict) and st.get("status") == "published" and st.get("post_id")
    ]
    yt_map = await fetch_youtube_video_stats(yt_ids, yt_key) if yt_key and yt_ids else {}

    sem = asyncio.Semaphore(5)

    async def _fetch_tg(pid: str) -> tuple[str, dict[str, int] | None]:
        async with sem:
            return pid, await fetch_telegram_post_stats(tg_username or "", pid)

    tg_pids = list({
        str(st.get("post_id"))
        for j in jobs
        for st in [((j.platforms_status or {}).get("telegram") or {})]
        if isinstance(st, dict) and st.get("status") == "published" and st.get("post_id")
    })
    tg_map: dict[str, dict[str, int]] = {}
    if tg_username and tg_pids:
        tg_results = await asyncio.gather(*(_fetch_tg(pid) for pid in tg_pids))
        tg_map = {pid: res for pid, res in tg_results if res is not None}

    now_iso = datetime.now(timezone.utc).isoformat()
    for job in jobs:
        ps = {k: (dict(v) if isinstance(v, dict) else v) for k, v in (job.platforms_status or {}).items()}
        changed = False

        tk = ps.get("tiktok")
        if isinstance(tk, dict) and tk.get("post_id") and str(tk["post_id"]) in tiktok_map:
            tk["stats"] = {**tiktok_map[str(tk["post_id"])], "synced_at": now_iso}
            changed = True

        tg = ps.get("telegram")
        if isinstance(tg, dict) and tg.get("post_id") and str(tg["post_id"]) in tg_map:
            t_data = tg_map[str(tg["post_id"])]
            tg["stats"] = {
                "views": int(t_data.get("views") or 0),
                "likes": int(t_data.get("reactions") or 0),
                "comments": 0,
                "shares": 0,
                "synced_at": now_iso,
            }
            changed = True

        yt = ps.get("youtube")
        if isinstance(yt, dict) and yt.get("post_id") and str(yt["post_id"]) in yt_map:
            yt["stats"] = {**yt_map[str(yt["post_id"])], "shares": 0, "synced_at": now_iso}
            changed = True

        if changed:
            job.platforms_status = ps
            flag_modified(job, "platforms_status")

    make_connected: dict[str, bool] = {}
    router_enabled_env = os.getenv("MAKE_STATS_ROUTER_ENABLED", "").strip().lower() in {"1", "true", "yes"}
    if include_make or router_enabled_env:
        fb_hook = (os.getenv("MAKE_FACEBOOK_STATS_WEBHOOK_URL") or os.getenv("MAKE_FACEBOOK_WEBHOOK_URL") or "").strip()
        ig_hook = (os.getenv("MAKE_INSTAGRAM_STATS_WEBHOOK_URL") or os.getenv("MAKE_WEBHOOK_URL") or "").strip()
        for plat, hook in (("facebook", fb_hook), ("instagram", ig_hook)):
            if hook:
                ok_make, m_items = await fetch_make_platform_stats(hook, plat)
                make_connected[plat] = ok_make
                if ok_make and m_items:
                    _match_and_apply_external_items(list(jobs), plat, m_items, now_iso)

    await db.flush()
    summary = _aggregate_jobs_summary(
        list(jobs),
        last_synced_at=now_iso,
        tg_connected_override=bool(tg_username),
        make_connected=make_connected,
    )
    await set_cache(_STATS_CACHE_KEY, summary, ttl_seconds=_STATS_CACHE_TTL_SEC)
    return summary
