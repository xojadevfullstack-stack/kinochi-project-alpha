"""Shared role-based Gemini/TTS API key separation, rotation, and cooldown registry."""

from __future__ import annotations

import os
import time
from typing import Optional

_ROLE_ENV_VARS: dict[str, tuple[str, ...]] = {
    "vision": ("GEMINI_VISION_API_KEYS", "GEMINI_VISION_API_KEY"),
    "tts": ("GEMINI_TTS_API_KEYS", "GEMINI_TTS_API_KEY"),
    "smm": ("GEMINI_SMM_API_KEYS", "GEMINI_SMM_API_KEY"),
    "poster": ("GEMINI_POSTER_API_KEYS", "GEMINI_POSTER_API_KEY"),
    "enrich": ("GEMINI_ENRICH_API_KEYS", "GEMINI_ENRICH_API_KEY"),
}

_COOLDOWNS: dict[tuple[str, str], float] = {}


def _append_keys(target: list[str], raw: Optional[str]) -> None:
    if not raw:
        return
    for part in str(raw).split(","):
        val = part.strip()
        if val and not val.lower().startswith("dummy") and val not in target:
            target.append(val)


def resolve_gemini_keys(
    role: Optional[str] = None,
    api_key: Optional[str] = None,
    fallback_key: Optional[str] = None,
) -> list[str]:
    """Return deduplicated API keys prioritizing explicit arg, dedicated role vars, fallback, then shared pool."""
    keys: list[str] = []
    _append_keys(keys, api_key)
    for env_name in _ROLE_ENV_VARS.get((role or "").strip().lower(), ()):
        _append_keys(keys, os.getenv(env_name))
    _append_keys(keys, fallback_key)
    _append_keys(keys, os.getenv("GEMINI_API_KEYS"))
    _append_keys(keys, os.getenv("GEMINI_API_KEY"))
    return keys


def is_key_model_cooled_down(api_key: str, model: str) -> bool:
    """Return True when the given key/model pair is currently in rate-limit or error cooldown."""
    now = time.monotonic()
    for pair in ((api_key, model), (api_key, "*"), ("*", model)):
        until = _COOLDOWNS.get(pair, 0.0)
        if until > now:
            return True
        if pair in _COOLDOWNS:
            _COOLDOWNS.pop(pair, None)
    return False


def mark_key_model_cooldown(api_key: str, model: str, status_code: int = 429) -> None:
    """Place an exhausted or invalid key/model pair into cooldown to avoid wasted retries."""
    now = time.monotonic()
    if status_code in (401, 403):
        _COOLDOWNS[(api_key, "*")] = now + 600.0
    elif status_code == 404:
        _COOLDOWNS[("*", model)] = now + 600.0
    elif status_code == 429:
        _COOLDOWNS[(api_key, model)] = now + 120.0
    else:
        _COOLDOWNS[(api_key, model)] = now + 45.0


def clear_gemini_cooldowns() -> None:
    """Reset in-memory key/model cooldowns (intended for tests)."""
    _COOLDOWNS.clear()


_NETWORK_ERROR_SEQ: int = 0


def record_network_error() -> None:
    """Increment transient network error counter so backfill avoids 7-day skipping offline items."""
    global _NETWORK_ERROR_SEQ
    _NETWORK_ERROR_SEQ += 1


def get_network_error_seq() -> int:
    """Return monotonic transient network error count across external clients."""
    return _NETWORK_ERROR_SEQ
