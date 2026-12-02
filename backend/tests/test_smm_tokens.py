"""TDD tests for SMM token health & expiration status monitor."""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest

from app.api.deps import get_current_admin
from app.main import app


@pytest.fixture
def admin_client(client):
    app.dependency_overrides[get_current_admin] = lambda: {"id": 1, "username": "xojadevops", "role": "superadmin"}
    yield client
    app.dependency_overrides.pop(get_current_admin, None)


@pytest.mark.asyncio
async def test_check_meta_token_status_parses_expiry_days_and_never_expires(monkeypatch):
    from app.core.smm_tokens import check_meta_token_status

    future_ts = int((datetime.now(timezone.utc) + timedelta(days=5, hours=2)).timestamp())

    async def fake_debug_expiring(*args, **kwargs):
        return 200, {"data": {"is_valid": True, "expires_at": future_ts, "type": "USER"}}

    with patch("app.core.smm_tokens._fetch_meta_debug_json", new=AsyncMock(side_effect=fake_debug_expiring)):
        res = await check_meta_token_status("secret_meta_tok_123")

    assert res["valid"] is True
    assert res["status"] == "expiring"
    assert res["days_left"] == 5
    assert "secret_meta_tok_123" not in str(res)

    async def fake_debug_permanent(*args, **kwargs):
        return 200, {"data": {"is_valid": True, "expires_at": 0, "type": "PAGE"}}

    with patch("app.core.smm_tokens._fetch_meta_debug_json", new=AsyncMock(side_effect=fake_debug_permanent)):
        perm = await check_meta_token_status("secret_page_tok")

    assert perm["valid"] is True
    assert perm["never_expires"] is True
    assert perm["status"] == "active"

    async def fake_debug_expired(*args, **kwargs):
        return 400, {"error": {"message": "Session has expired on Friday, 20-Nov-26 00:00:00 PST.", "code": 190}}

    with patch("app.core.smm_tokens._fetch_meta_debug_json", new=AsyncMock(side_effect=fake_debug_expired)):
        exp = await check_meta_token_status("expired_tok")

    assert exp["valid"] is False
    assert exp["status"] == "expired"
    assert "20-Nov-26" in exp["detail"]


def test_smm_tokens_status_endpoint_requires_admin_and_never_leaks_secrets(admin_client, client, monkeypatch):
    monkeypatch.setenv("ZERNIO_API_KEY", "zernio_super_secret_xyz")
    monkeypatch.setenv("META_ACCESS_TOKEN", "meta_super_secret_xyz")

    app.dependency_overrides.pop(get_current_admin, None)
    unauth = client.get("/api/v1/smm/tokens-status")
    assert unauth.status_code in (401, 403)

    app.dependency_overrides[get_current_admin] = lambda: {"id": 1, "username": "xojadevops", "role": "superadmin"}
    fake_payload = {
        "checked_at": "2026-12-02T18:00:00+00:00",
        "has_expiring_warning": True,
        "tokens": [
            {"key": "meta_ig", "label": "Instagram (Meta Token)", "configured": True, "valid": False, "status": "expired", "never_expires": False, "expires_at": None, "days_left": None, "detail": "Expired"},
        ],
    }
    with patch("app.core.smm_tokens.get_all_smm_tokens_status", new=AsyncMock(return_value=fake_payload)):
        r = admin_client.get("/api/v1/smm/tokens-status?force=true")

    assert r.status_code == 200
    raw = r.text
    assert "zernio_super_secret_xyz" not in raw
    assert "meta_super_secret_xyz" not in raw
    assert r.json()["has_expiring_warning"] is True
