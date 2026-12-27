"""Free-tier daily quota budgeter and Render 512MB/0.1-vCPU shared media lock."""

from __future__ import annotations

import asyncio
import ctypes
import gc
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, Tuple

from app.core.cache import get_cache, set_cache

TASHKENT_TZ = timezone(timedelta(hours=5))

DEFAULT_DAILY_BUDGETS: dict[str, int] = {
    "gemini_catalog": 150,
    "gemini_smm": 30,
    "gemini_tts": 30,
    "cloudflare_neurons": 8000,
    "poster_backfill": 2,
    "tavily_search": 30,
}

_MEM_USAGE: dict[str, int] = {}


class _ReentrantAsyncLock:
    """Task-reentrant wrapper around asyncio.Lock so nested Vision/FFmpeg guards never self-deadlock."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._owner: Optional[asyncio.Task[Any]] = None
        self._depth: int = 0

    def locked(self) -> bool:
        return self._lock.locked()

    async def acquire(self) -> bool:
        task = asyncio.current_task()
        if task is not None and self._owner is task and self._depth > 0:
            self._depth += 1
            return True
        await self._lock.acquire()
        self._owner = task
        self._depth = 1
        return True

    def release(self) -> None:
        if self._depth > 1:
            self._depth -= 1
            return
        self._depth = 0
        self._owner = None
        self._lock.release()

    async def __aenter__(self) -> "_ReentrantAsyncLock":
        await self.acquire()
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.release()


_RENDER_LOCKS: dict[int, _ReentrantAsyncLock] = {}
_PROC_MEMINFO_PATH = "/proc/meminfo"
_CGROUP_V2_MAX_PATH = "/sys/fs/cgroup/memory.max"
_CGROUP_V2_CUR_PATH = "/sys/fs/cgroup/memory.current"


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


def get_render_media_lock() -> _ReentrantAsyncLock:
    """Return a shared task-reentrant lock per event loop so FFmpeg and OpenCV never contend on 512MB RAM."""
    try:
        loop_id = id(asyncio.get_running_loop())
    except RuntimeError:
        loop_id = 0
    lock = _RENDER_LOCKS.get(loop_id)
    if lock is None:
        lock = _ReentrantAsyncLock()
        _RENDER_LOCKS[loop_id] = lock
    return lock


def trim_process_memory() -> None:
    """Release Python cyclic garbage and ask glibc to return freed pages to the OS."""
    gc.collect()
    try:
        libc = ctypes.CDLL("libc.so.6")
        libc.malloc_trim(0)
    except Exception:
        pass


def get_available_memory_mb() -> Optional[float]:
    """Return available container/host RAM in MB (min of /proc/meminfo and cgroup v2 limit)."""
    readings: list[float] = []
    try:
        with open(_PROC_MEMINFO_PATH, encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("MemAvailable:"):
                    parts = line.split()
                    if len(parts) >= 2:
                        readings.append(int(parts[1]) / 1024.0)
                    break
    except Exception:
        pass
    try:
        with open(_CGROUP_V2_MAX_PATH, encoding="utf-8") as fm, open(_CGROUP_V2_CUR_PATH, encoding="utf-8") as fc:
            raw_max = fm.read().strip()
            raw_cur = fc.read().strip()
            if raw_max.isdigit() and raw_cur.isdigit():
                readings.append(max(0.0, (int(raw_max) - int(raw_cur)) / (1024.0 * 1024.0)))
    except Exception:
        pass
    return min(readings) if readings else None


def ensure_render_memory_headroom(min_free_mb: Optional[float] = None) -> Tuple[bool, Optional[float]]:
    """Trim RAM and verify free container headroom before heavy FFmpeg/Vision work."""
    target = float(min_free_mb) if min_free_mb is not None else float(os.getenv("RENDER_MIN_FREE_RAM_MB", "110") or "110")
    avail = get_available_memory_mb()
    if avail is None:
        return True, None
    if avail >= target:
        return True, avail
    trim_process_memory()
    avail_after = get_available_memory_mb()
    effective = avail if avail_after is None else avail_after
    return effective >= target, effective


def reset_budget_memory() -> None:
    """Clear in-memory quota counters (intended for tests)."""
    _MEM_USAGE.clear()
