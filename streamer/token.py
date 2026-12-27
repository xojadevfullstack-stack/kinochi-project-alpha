"""Stateless HMAC-SHA256 stream token verifier for the standalone streamer."""

import base64
import hashlib
import hmac
import json
import time
from typing import Any


def _b64u_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def _sign(secret: str, payload_b64: str) -> str:
    digest = hmac.new(
        secret.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def verify_stream_token(secret: str, token: str, now: int | None = None) -> dict[str, Any]:
    """Verify HMAC-SHA256 signature and expiration of a stream token."""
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
