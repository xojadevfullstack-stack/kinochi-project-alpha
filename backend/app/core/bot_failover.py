"""Primary/backup Telegram bot failover resolver and permanent redirect link builder."""
from __future__ import annotations

import logging
import re
import time
from typing import Optional

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

_DEFAULT_BOT_USERNAME = "MediaPlusOfficialBot"
_FAILOVER_TTL_SEC = 60.0
_cache_expires_at: float = 0.0
_cached_result: Optional[tuple[str, str]] = None


def reset_failover_cache() -> None:
    """Clear the cached active bot result (used in tests and manual resets)."""
    global _cache_expires_at, _cached_result
    _cache_expires_at = 0.0
    _cached_result = None


def _clean_username(raw: Optional[str]) -> str:
    cleaned = str(raw or "").strip().lstrip("@")
    if not cleaned or cleaned.lower() == "kinochi_mvp_bot":
        return ""
    return cleaned


def get_primary_bot_username() -> str:
    return _clean_username(getattr(settings, "BOT_USERNAME", "")) or _DEFAULT_BOT_USERNAME


def get_backup_bot_token() -> str:
    primary = str(getattr(settings, "BOT_TOKEN", "") or "").strip()
    backup = str(getattr(settings, "BACKUP_BOT_TOKEN", "") or "").strip()
    if not backup or backup == primary:
        return ""
    return backup


def get_backup_bot_username() -> str:
    return _clean_username(getattr(settings, "BACKUP_BOT_USERNAME", ""))


def is_backup_bot_configured() -> bool:
    return bool(get_backup_bot_token())


def get_all_bot_tokens() -> list[str]:
    """Return deduplicated list of configured bot tokens [primary, backup?]."""
    tokens: list[str] = []
    for raw in (getattr(settings, "BOT_TOKEN", ""), getattr(settings, "BACKUP_BOT_TOKEN", "")):
        tok = str(raw or "").strip()
        if tok and tok not in tokens:
            tokens.append(tok)
    return tokens


def sanitize_start_payload(start_payload: Optional[str]) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "", str(start_payload or "").strip())[:64]


def should_retry_with_backup(error: Optional[str]) -> bool:
    """Return True when a Telegram send error indicates the primary bot token is unauthorized/blocked."""
    err = str(error or "").strip().lower()
    if not err or err.startswith("429:"):
        return False
    return any(code in err for code in ("http 401", "http 403", "unauthorized", "bot was kicked", "deactivated"))


def build_bot_redirect_url(start_payload: Optional[str], *, bot_username: Optional[str] = None) -> str:
    """Build permanent domain redirect URL (/b/<payload>) when backup/redirect mode is enabled."""
    payload = sanitize_start_payload(start_payload)
    use_redirect = bool(getattr(settings, "CHANNEL_USE_REDIRECT_LINKS", False)) or is_backup_bot_configured()
    base = str(getattr(settings, "WEBSITE_URL", "") or "").strip().rstrip("/")
    if use_redirect and base.startswith(("http://", "https://")):
        return f"{base}/b/{payload or 'start'}"

    clean_bot = _clean_username(bot_username) or get_primary_bot_username()
    if payload:
        return f"https://t.me/{clean_bot}?start={payload}"
    return f"https://t.me/{clean_bot}"


async def _probe_bot_get_me(token: str) -> tuple[bool, Optional[str]]:
    """Check whether a Telegram bot token is alive via getMe and return its username."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"https://api.telegram.org/bot{token}/getMe")
        if resp.status_code == 200:
            data = resp.json()
            if data.get("ok") and isinstance(data.get("result"), dict):
                return True, _clean_username(data["result"].get("username")) or None
        logger.warning("Bot getMe failed with HTTP %s", resp.status_code)
        return False, None
    except Exception as exc:
        logger.warning("Bot getMe probe error: %s", exc)
        return False, None


async def resolve_active_bot(*, force_refresh: bool = False) -> tuple[str, str]:
    """Return (active_username, active_token), failing over to backup when primary getMe fails."""
    global _cache_expires_at, _cached_result

    primary_token = str(getattr(settings, "BOT_TOKEN", "") or "").strip()
    primary_username = get_primary_bot_username()
    backup_token = get_backup_bot_token()
    if not backup_token:
        return primary_username, primary_token

    now = time.monotonic()
    if not force_refresh and _cached_result is not None and now < _cache_expires_at:
        return _cached_result

    p_ok, p_user = await _probe_bot_get_me(primary_token) if primary_token else (False, None)
    if p_ok:
        result = (p_user or primary_username, primary_token)
    else:
        b_ok, b_user = await _probe_bot_get_me(backup_token)
        if b_ok:
            result = (b_user or get_backup_bot_username() or primary_username, backup_token)
            logger.warning("Primary bot unavailable; failing over to backup bot @%s", result[0])
        else:
            fallback_user = get_backup_bot_username() or primary_username
            result = (fallback_user if not primary_token else primary_username, primary_token or backup_token)

    _cached_result = result
    _cache_expires_at = now + _FAILOVER_TTL_SEC
    return result
