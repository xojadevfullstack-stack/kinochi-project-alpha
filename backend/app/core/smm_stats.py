"""On-demand SMM social metrics aggregator (Zernio TikTok + Telegram + optional YouTube)."""

import asyncio
from datetime import datetime, timezone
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
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(
            "https://zernio.com/api/v1/analytics?limit=100",
            headers={"Authorization": f"Bearer {zernio_api_key}"},
        )
        if resp.status_code != 200:
            logger.warning("Zernio analytics returned %s: %s", resp.status_code, resp.text[:200])
            return {}
        data = resp.json()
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
            resp = await client.get(
                "https://www.googleapis.com/youtube/v3/videos",
                params={"part": "statistics", "id": ",".join(chunk), "key": api_key},
            )
            if resp.status_code != 200:
                logger.warning("YouTube Data API returned %s: %s", resp.status_code, resp.text[:200])
                continue
            for item in resp.json().get("items") or []:
                vid = item.get("id")
                st = item.get("statistics") or {}
                if vid:
                    out[str(vid)] = {
                        "views": int(st.get("viewCount") or 0),
                        "likes": int(st.get("likeCount") or 0),
                        "comments": int(st.get("commentCount") or 0),
                    }
    return out


def _build_platform_connection_meta() -> dict[str, tuple[bool, str | None]]:
    """Report honest API connection availability without fabricating metrics."""
    zernio_ok = bool((os.getenv("ZERNIO_API_KEY") or "").strip())
    tg_ok = bool((os.getenv("BOT_TOKEN") or settings.BOT_TOKEN or "").strip())
    yt_ok = bool((os.getenv("YOUTUBE_API_KEY") or "").strip())
    return {
        "tiktok": (zernio_ok, None if zernio_ok else "ZERNIO_API_KEY ulanmagan"),
        "telegram": (tg_ok, None if tg_ok else "Telegram kanal/bot ulanmagan"),
        "youtube": (yt_ok, None if yt_ok else "YOUTUBE_API_KEY ulanmagan"),
        "instagram": (False, "Meta token ulanmagan"),
        "facebook": (False, "Meta token ulanmagan"),
    }


def _aggregate_jobs_summary(
    jobs: list[SmmClipJobModel],
    *,
    last_synced_at: str | None = None,
    tg_connected_override: bool | None = None,
) -> dict[str, Any]:
    """Aggregate stored per-clip platform statistics without performing external calls."""
    conn_meta = _build_platform_connection_meta()
    if tg_connected_override is not None:
        conn_meta["telegram"] = (
            tg_connected_override,
            None if tg_connected_override else "Ommaviy kanal @username topilmadi",
        )

    platforms: dict[str, dict[str, Any]] = {}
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
        }

    latest_sync = last_synced_at
    for job in jobs:
        ps = job.platforms_status or {}
        for plat, state in ps.items():
            if plat not in platforms or not isinstance(state, dict):
                continue
            if state.get("status") == "published":
                platforms[plat]["published_posts"] += 1
            stats = state.get("stats")
            if isinstance(stats, dict) and stats:
                platforms[plat]["views"] += int(stats.get("views") or 0)
                platforms[plat]["likes"] += int(stats.get("likes") or 0)
                platforms[plat]["comments"] += int(stats.get("comments") or 0)
                platforms[plat]["shares"] += int(stats.get("shares") or 0)
                platforms[plat]["saves"] += int(stats.get("saves") or 0)
                platforms[plat]["posts_with_stats"] += 1
                synced = stats.get("synced_at")
                if synced and (not latest_sync or str(synced) > str(latest_sync)):
                    latest_sync = str(synced)

    totals = {
        "views": sum(p["views"] for p in platforms.values()),
        "likes": sum(p["likes"] for p in platforms.values()),
        "comments": sum(p["comments"] for p in platforms.values()),
        "shares": sum(p["shares"] for p in platforms.values()),
        "saves": sum(p["saves"] for p in platforms.values()),
        "posts_with_stats": sum(p["posts_with_stats"] for p in platforms.values()),
    }
    return {"totals": totals, "platforms": platforms, "last_synced_at": latest_sync}


async def summarize_smm_social_stats(db: AsyncSession) -> dict[str, Any]:
    """Read persisted SMM clip metrics quickly from DB without hitting external APIs."""
    jobs = (
        await db.execute(select(SmmClipJobModel).where(SmmClipJobModel.status == "completed"))
    ).scalars().all()
    return _aggregate_jobs_summary(list(jobs))


async def sync_smm_social_stats(db: AsyncSession, *, force: bool = False) -> dict[str, Any]:
    """Sync live SMM clip metrics from Zernio (TikTok), Telegram embed, and optional YouTube."""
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

    await db.flush()
    summary = _aggregate_jobs_summary(
        list(jobs),
        last_synced_at=now_iso,
        tg_connected_override=bool(tg_username),
    )
    await set_cache(_STATS_CACHE_KEY, summary, ttl_seconds=_STATS_CACHE_TTL_SEC)
    return summary
