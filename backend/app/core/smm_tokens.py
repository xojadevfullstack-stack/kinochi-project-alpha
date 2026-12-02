"""Read-only SMM token health and expiration monitor (never exposes raw secret tokens)."""

import asyncio
from datetime import datetime, timezone
import logging
import os
from typing import Any

import httpx

from app.core.cache import get_cache, set_cache
from app.core.config import settings

logger = logging.getLogger(__name__)

_TOKENS_CACHE_KEY = "cache:smm:tokens_status"
_TOKENS_CACHE_TTL_SEC = 600


async def _fetch_meta_debug_json(token: str, app_access: str) -> tuple[int, dict[str, Any]]:
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(
            "https://graph.facebook.com/v21.0/debug_token",
            params={"input_token": token, "access_token": app_access},
        )
    data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
    return resp.status_code, (data if isinstance(data, dict) else {})


async def check_meta_token_status(
    token: str,
    *,
    app_id: str = "",
    app_secret: str = "",
) -> dict[str, Any]:
    """Inspect Meta IG/FB access token validity and expiration timestamp via /debug_token."""
    clean = (token or "").strip()
    if not clean:
        return {
            "configured": False,
            "valid": False,
            "status": "missing",
            "never_expires": False,
            "expires_at": None,
            "days_left": None,
            "detail": "Token kiritilmagan",
        }

    app_access = f"{app_id.strip()}|{app_secret.strip()}" if app_id.strip() and app_secret.strip() else clean
    try:
        code, body = await _fetch_meta_debug_json(clean, app_access)
    except Exception as exc:
        logger.warning("Meta debug_token request failed: %s", exc)
        return {
            "configured": True,
            "valid": False,
            "status": "error",
            "never_expires": False,
            "expires_at": None,
            "days_left": None,
            "detail": "Meta API ga ulanib bo'lmadi",
        }

    data = body.get("data") if isinstance(body.get("data"), dict) else {}
    if code == 200 and data.get("is_valid"):
        exp = int(data.get("expires_at") or 0)
        if exp == 0:
            return {
                "configured": True,
                "valid": True,
                "status": "active",
                "never_expires": True,
                "expires_at": None,
                "days_left": None,
                "detail": "Muddatsiz (Never expires)",
            }
        now_ts = int(datetime.now(timezone.utc).timestamp())
        days_left = max(0, (exp - now_ts) // 86400)
        exp_iso = datetime.fromtimestamp(exp, tz=timezone.utc).isoformat()
        return {
            "configured": True,
            "valid": True,
            "status": "expiring" if days_left <= 7 else "active",
            "never_expires": False,
            "expires_at": exp_iso,
            "days_left": days_left,
            "detail": f"{days_left} kun qoldi",
        }

    err_msg = ((body.get("error") or {}).get("message") if isinstance(body.get("error"), dict) else None) or "Token yaroqsiz yoki muddati tugagan"
    return {
        "configured": True,
        "valid": False,
        "status": "expired",
        "never_expires": False,
        "expires_at": None,
        "days_left": 0,
        "detail": str(err_msg)[:160],
    }


async def _check_youtube_oauth() -> dict[str, Any]:
    cid = (os.getenv("YOUTUBE_CLIENT_ID") or "").strip()
    csec = (os.getenv("YOUTUBE_CLIENT_SECRET") or "").strip()
    rtok = (os.getenv("YOUTUBE_REFRESH_TOKEN") or "").strip()
    if not (cid and csec and rtok):
        return {"configured": False, "valid": False, "status": "missing", "never_expires": False, "expires_at": None, "days_left": None, "detail": "OAuth kalitlari kiritilmagan"}
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                "https://oauth2.googleapis.com/token",
                data={"client_id": cid, "client_secret": csec, "refresh_token": rtok, "grant_type": "refresh_token"},
            )
        if resp.status_code == 200:
            return {"configured": True, "valid": True, "status": "active", "never_expires": True, "expires_at": None, "days_left": None, "detail": "Faol (OAuth refresh ishlayapti)"}
        return {"configured": True, "valid": False, "status": "expired", "never_expires": False, "expires_at": None, "days_left": 0, "detail": f"OAuth refresh xato (HTTP {resp.status_code})"}
    except Exception as exc:
        logger.warning("YouTube OAuth check failed: %s", exc)
        return {"configured": True, "valid": False, "status": "error", "never_expires": False, "expires_at": None, "days_left": None, "detail": "Google OAuth ulanish xatosi"}


async def _check_youtube_api_key() -> dict[str, Any]:
    api_key = (os.getenv("YOUTUBE_API_KEY") or "").strip()
    if not api_key:
        return {"configured": False, "valid": False, "status": "missing", "never_expires": False, "expires_at": None, "days_left": None, "detail": "YOUTUBE_API_KEY kiritilmagan"}
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                "https://www.googleapis.com/youtube/v3/videos",
                params={"part": "id", "id": "dQw4w9WgXcQ", "key": api_key},
            )
        if resp.status_code == 200:
            return {"configured": True, "valid": True, "status": "active", "never_expires": True, "expires_at": None, "days_left": None, "detail": "Faol (Muddatsiz API Key)"}
        return {"configured": True, "valid": False, "status": "error", "never_expires": False, "expires_at": None, "days_left": None, "detail": f"API key xatosi (HTTP {resp.status_code})"}
    except Exception as exc:
        logger.warning("YouTube API key check failed: %s", exc)
        return {"configured": True, "valid": False, "status": "error", "never_expires": False, "expires_at": None, "days_left": None, "detail": "YouTube API ulanish xatosi"}


async def _check_zernio_status() -> dict[str, Any]:
    z_key = (os.getenv("ZERNIO_API_KEY") or "").strip()
    if not z_key:
        return {"configured": False, "valid": False, "status": "missing", "never_expires": False, "expires_at": None, "days_left": None, "detail": "ZERNIO_API_KEY kiritilmagan"}
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get("https://zernio.com/api/v1/accounts", headers={"Authorization": f"Bearer {z_key}"})
        if resp.status_code == 200:
            cnt = len((resp.json() or {}).get("accounts") or [])
            return {"configured": True, "valid": True, "status": "active", "never_expires": True, "expires_at": None, "days_left": None, "detail": f"Faol ({cnt} ta akkaunt ulangan, muddatsiz)"}
        return {"configured": True, "valid": False, "status": "error", "never_expires": False, "expires_at": None, "days_left": None, "detail": f"Zernio HTTP {resp.status_code}"}
    except Exception as exc:
        logger.warning("Zernio token check failed: %s", exc)
        return {"configured": True, "valid": False, "status": "error", "never_expires": False, "expires_at": None, "days_left": None, "detail": "Zernio ulanish xatosi"}


async def _check_telegram_bot_status() -> dict[str, Any]:
    tok = (os.getenv("BOT_TOKEN") or settings.BOT_TOKEN or "").strip()
    if not tok:
        return {"configured": False, "valid": False, "status": "missing", "never_expires": False, "expires_at": None, "days_left": None, "detail": "BOT_TOKEN kiritilmagan"}
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(f"https://api.telegram.org/bot{tok}/getMe")
        if resp.status_code == 200 and resp.json().get("ok"):
            uname = (resp.json().get("result") or {}).get("username") or "bot"
            return {"configured": True, "valid": True, "status": "active", "never_expires": True, "expires_at": None, "days_left": None, "detail": f"Faol (@{uname}, muddatsiz)"}
        return {"configured": True, "valid": False, "status": "error", "never_expires": False, "expires_at": None, "days_left": None, "detail": f"Bot API HTTP {resp.status_code}"}
    except Exception as exc:
        logger.warning("Telegram getMe check failed: %s", exc)
        return {"configured": True, "valid": False, "status": "error", "never_expires": False, "expires_at": None, "days_left": None, "detail": "Telegram API ulanish xatosi"}


def _check_make_webhooks_status() -> dict[str, Any]:
    ig_ok = bool((os.getenv("MAKE_WEBHOOK_URL") or "").strip())
    fb_ok = bool((os.getenv("MAKE_FACEBOOK_WEBHOOK_URL") or "").strip())
    if not (ig_ok or fb_ok):
        return {"configured": False, "valid": False, "status": "missing", "never_expires": False, "expires_at": None, "days_left": None, "detail": "Make webhook URL lar kiritilmagan"}
    parts = [name for name, ok in (("IG", ig_ok), ("FB", fb_ok)) if ok]
    return {
        "configured": True,
        "valid": True,
        "status": "active",
        "never_expires": False,
        "expires_at": None,
        "days_left": None,
        "detail": f"{'+'.join(parts)} webhook ulangan (Make ichidagi Meta ulanish ~60 kunda yangilanadi)",
    }


async def get_all_smm_tokens_status(*, force: bool = False) -> dict[str, Any]:
    """Return non-secret health and expiration details for all SMM platform tokens."""
    if not force:
        cached = await get_cache(_TOKENS_CACHE_KEY)
        if isinstance(cached, dict) and "tokens" in cached:
            return cached

    app_id = os.getenv("META_APP_ID") or os.getenv("FACEBOOK_APP_ID") or ""
    app_sec = os.getenv("META_APP_SECRET") or os.getenv("FACEBOOK_APP_SECRET") or ""
    ig_tok = os.getenv("META_ACCESS_TOKEN") or ""
    fb_tok = os.getenv("FACEBOOK_ACCESS_TOKEN") or ig_tok

    ig_st, fb_st, yt_oauth, yt_api, zernio_st, tg_st = await asyncio.gather(
        check_meta_token_status(ig_tok, app_id=app_id, app_secret=app_sec),
        check_meta_token_status(fb_tok, app_id=app_id, app_secret=app_sec),
        _check_youtube_oauth(),
        _check_youtube_api_key(),
        _check_zernio_status(),
        _check_telegram_bot_status(),
    )
    ig_via_make = bool((os.getenv("MAKE_WEBHOOK_URL") or "").strip())
    fb_via_make = bool((os.getenv("MAKE_FACEBOOK_WEBHOOK_URL") or "").strip())
    if ig_via_make and not ig_st["valid"]:
        ig_st = {
            "configured": True,
            "valid": True,
            "status": "active",
            "never_expires": False,
            "expires_at": None,
            "days_left": None,
            "detail": "Make.com orqali ishlaydi (Meta token shart emas)",
        }
    if fb_via_make and not fb_st["valid"]:
        fb_st = {
            "configured": True,
            "valid": True,
            "status": "active",
            "never_expires": False,
            "expires_at": None,
            "days_left": None,
            "detail": "Make.com orqali ishlaydi (Meta token shart emas)",
        }

    make_st = _check_make_webhooks_status()

    tokens = [
        {"key": "telegram", "label": "Telegram Bot (BOT_TOKEN)", **tg_st},
        {"key": "zernio", "label": "TikTok (Zernio API Key)", **zernio_st},
        {"key": "make", "label": "Make.com (IG / FB Webhook)", **make_st},
        {"key": "youtube_oauth", "label": "YouTube Upload (OAuth)", **yt_oauth},
        {"key": "youtube_api", "label": "YouTube Statistika (API Key)", **yt_api},
        {"key": "meta_ig", "label": "Instagram (Meta Token)", **ig_st},
        {"key": "meta_fb", "label": "Facebook (Meta Token)", **fb_st},
    ]
    has_warn = any(t["configured"] and t["status"] in ("expiring", "expired", "error") for t in tokens)
    payload = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "has_expiring_warning": has_warn,
        "tokens": tokens,
    }
    await set_cache(_TOKENS_CACHE_KEY, payload, ttl_seconds=_TOKENS_CACHE_TTL_SEC)
    return payload
