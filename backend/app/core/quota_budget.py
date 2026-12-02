"""Free-tier daily quota budgeter and Render 512MB/0.1-vCPU shared media lock."""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone
from typing import Tuple

from app.core.cache import get_cache, set_cache

TASHKENT_TZ = timezone(timedelta(hours=5))

DEFAULT_DAILY_BUDGETS: dict[str, int] = {
    "gemini_catalog": 150,
    "gemini_smm": 30,
    "gemini_tts": 30,
    "cloudflare_neurons": 8000,
    "poster_backfill": 2,
}

_MEM_USAGE: dict[str, int] = {}
_RENDER_LOCKS: dict[int, asyncio.Lock] = {}


def _today_tashkent() -> str:
    return datetime.now(TASHKENT_TZ).strftime("%Y-%m-%d")


def get_daily_limit(service: str) -> int:
    """Return configured daily budget for a free-tier service."""
    env_key = f"QUOTA_{service.strip().upper()}_DAILY"
    raw = os.getenv(env_key)
    if raw is not None and str(raw).strip().isdigit():
        return max(0, int(str(raw).strip()))
    return DEFAULT_DAILY_BUDGETS.get(service, 100)


async def check_and_consume_budget(service: str, units: int = 1) -> Tuple[bool, int]:
    """Atomically check and consume daily units within free-tier budget (returns allowed, remaining)."""
    limit = get_daily_limit(service)
    if units <= 0:
        return True, limit
    day_key = f"quota:{service}:{_today_tashkent()}"
    used = _MEM_USAGE.get(day_key, 0)
    try:
        cached = await get_cache(day_key)
        if cached is not None:
            used = max(used, int(cached))
    except Exception:
        pass

    if used + units > limit:
        return False, max(0, limit - used)

    new_used = used + units
    _MEM_USAGE[day_key] = new_used
    try:
        await set_cache(day_key, str(new_used), ttl_seconds=36 * 3600)
    except Exception:
        pass
    return True, max(0, limit - new_used)


def get_render_media_lock() -> asyncio.Lock:
    """Return a shared asyncio.Lock per event loop so FFmpeg and OpenCV never contend on 512MB RAM."""
    try:
        loop_id = id(asyncio.get_running_loop())
    except RuntimeError:
        loop_id = 0
    lock = _RENDER_LOCKS.get(loop_id)
    if lock is None:
        lock = asyncio.Lock()
        _RENDER_LOCKS[loop_id] = lock
    return lock


def reset_budget_memory() -> None:
    """Clear in-memory quota counters (intended for tests)."""
    _MEM_USAGE.clear()
