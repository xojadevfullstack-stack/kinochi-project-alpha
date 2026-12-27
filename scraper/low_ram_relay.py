"""Unified Autopilot Slice 3: low-RAM (1-conn) chunked relay helpers for non-protected media."""
from __future__ import annotations

import os
from collections.abc import AsyncIterator

from scraper.media_cascade import get_donor_max_file_bytes

DEFAULT_LOW_RAM_RELAY_MAX_MB = 700
DEFAULT_RELAY_CHUNK_BYTES = 512 * 1024


def build_low_ram_transfer_kwargs() -> dict[str, int]:
    """Single-connection, bounded-part MTProto transfer settings safe for 512 MB RAM."""
    return {"connection_count": 1, "part_size_kb": 512}


def get_low_ram_relay_max_bytes(*, is_premium: bool = False) -> int:
    """Return max allowed bytes for low-RAM chunked relay (capped by Telegram 2GB/4GB)."""
    hard_cap = get_donor_max_file_bytes(is_premium=is_premium)
    raw = os.getenv("LOW_RAM_RELAY_MAX_MB", str(DEFAULT_LOW_RAM_RELAY_MAX_MB)).strip()
    try:
        mb = max(50, int(raw))
    except ValueError:
        mb = DEFAULT_LOW_RAM_RELAY_MAX_MB
    return min(hard_cap, mb * 1024 * 1024)


def validate_relay_eligibility(
    *,
    forwards_allowed: bool,
    file_size_bytes: int,
    free_ram_mb: float | None,
    min_free_ram_mb: float = 110.0,
    is_premium: bool = False,
) -> tuple[bool, str]:
    """Check whether a media item may use low-RAM chunked relay (never bypasses noforwards)."""
    if not forwards_allowed:
        return False, "noforwards_blocked"
    if file_size_bytes <= 0:
        return False, "empty_file"
    if free_ram_mb is not None and free_ram_mb < float(min_free_ram_mb):
        return False, "low_memory"
    if file_size_bytes > get_low_ram_relay_max_bytes(is_premium=is_premium):
        return False, "exceeds_relay_cap"
    return True, "ok"


async def stream_url_to_chunks(
    url: str,
    *,
    chunk_size: int = DEFAULT_RELAY_CHUNK_BYTES,
    max_bytes: int | None = None,
    timeout_sec: float = 120.0,
) -> AsyncIterator[bytes]:
    """Yield fixed-size chunks from a non-protected HTTP stream without buffering full file."""
    import httpx

    cap = max_bytes if max_bytes is not None else get_low_ram_relay_max_bytes()
    read_size = max(64 * 1024, min(512 * 1024, int(chunk_size)))
    transferred = 0
    async with httpx.AsyncClient(timeout=timeout_sec, follow_redirects=True) as client:
        async with client.stream("GET", url) as resp:
            resp.raise_for_status()
            async for chunk in resp.aiter_bytes(chunk_size=read_size):
                if not chunk:
                    continue
                transferred += len(chunk)
                if transferred > cap:
                    raise ValueError(f"stream_exceeds_relay_cap: {transferred} > {cap}")
                yield chunk
