"""Stateless HMAC-SHA256 stream token signing and verification helpers."""

import base64
import hashlib
import hmac
import json
import time
from typing import Any


def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64u_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def _sign(secret: str, payload_b64: str) -> str:
    digest = hmac.new(
        secret.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return _b64u_encode(digest)


def create_stream_token(
    secret: str,
    chat_id: int | str,
    message_id: int,
    media_type: str,
    translation_id: int,
    ttl_seconds: int = 14400,
    now: int | None = None,
) -> str:
    """Create a URL-safe HMAC-signed token authorizing a single Telegram storage message stream."""
    if not secret:
        raise ValueError("Stream signing secret must not be empty")
    current_ts = int(time.time()) if now is None else int(now)
    payload = {
        "c": str(chat_id),
        "m": int(message_id),
        "t": str(media_type),
        "tid": int(translation_id),
        "exp": current_ts + max(60, int(ttl_seconds)),
    }
    raw_json = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_b64 = _b64u_encode(raw_json)
    sig_b64 = _sign(secret, payload_b64)
    return f"{payload_b64}.{sig_b64}"


def verify_stream_token(secret: str, token: str, now: int | None = None) -> dict[str, Any]:
    """Verify HMAC signature and expiration of a stream token, returning its claims."""
    if not secret or not token or "." not in token:
        raise ValueError("Invalid stream token")
    parts = token.split(".")
    if len(parts) != 2:
        raise ValueError("Malformed stream token")
    payload_b64, sig_b64 = parts
    expected_sig = _sign(secret, payload_b64)
    if not hmac.compare_digest(sig_b64, expected_sig):
        raise ValueError("Invalid stream token signature")
    try:
        payload = json.loads(_b64u_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise ValueError("Corrupt stream token payload") from exc
    if not isinstance(payload, dict) or "exp" not in payload or "m" not in payload or "c" not in payload:
        raise ValueError("Incomplete stream token claims")
    current_ts = int(time.time()) if now is None else int(now)
    if int(payload["exp"]) < current_ts:
        raise ValueError("Stream token expired")
    return payload
