"""Tests for backup bot failover resolver, universal redirect URL, and dual-token auth."""
import hashlib
import hmac
import time
from urllib.parse import urlencode

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.limiter import limiter
from app.core.config import settings
from app.main import app


@pytest.fixture(autouse=True)
def _disable_limiter():
    limiter.enabled = False
    yield
    limiter.enabled = True


@pytest.fixture(autouse=True)
def _reset_failover_cache():
    from app.core import bot_failover

    bot_failover.reset_failover_cache()
    yield
    bot_failover.reset_failover_cache()


def test_get_all_bot_tokens_dedup_and_order(monkeypatch):
    from app.core import bot_failover

    monkeypatch.setattr(settings, "BOT_TOKEN", "111:primary")
    monkeypatch.setattr(settings, "BACKUP_BOT_TOKEN", "222:backup")
    assert bot_failover.get_all_bot_tokens() == ["111:primary", "222:backup"]

    monkeypatch.setattr(settings, "BACKUP_BOT_TOKEN", "111:primary")
    assert bot_failover.get_all_bot_tokens() == ["111:primary"]

    monkeypatch.setattr(settings, "BACKUP_BOT_TOKEN", "")
    assert bot_failover.get_all_bot_tokens() == ["111:primary"]


def test_build_bot_redirect_url_uses_domain_when_enabled(monkeypatch):
    from app.core import bot_failover

    monkeypatch.setattr(settings, "WEBSITE_URL", "https://kinochi-project-alpha.vercel.app/")
    monkeypatch.setattr(settings, "BOT_USERNAME", "MediaPlusOfficialBot")
    monkeypatch.setattr(settings, "BACKUP_BOT_TOKEN", "222:backup")
    monkeypatch.setattr(settings, "CHANNEL_USE_REDIRECT_LINKS", True)

    assert (
        bot_failover.build_bot_redirect_url("m_1001")
        == "https://kinochi-project-alpha.vercel.app/b/m_1001"
    )
    assert (
        bot_failover.build_bot_redirect_url("s_42?bad!")
        == "https://kinochi-project-alpha.vercel.app/b/s_42bad"
    )
    assert (
        bot_failover.build_bot_redirect_url("")
        == "https://kinochi-project-alpha.vercel.app/b/start"
    )


def test_build_bot_redirect_url_falls_back_to_tme_without_backup(monkeypatch):
    from app.core import bot_failover

    monkeypatch.setattr(settings, "BOT_USERNAME", "@MediaPlusOfficialBot")
    monkeypatch.setattr(settings, "BACKUP_BOT_TOKEN", "")
    monkeypatch.setattr(settings, "CHANNEL_USE_REDIRECT_LINKS", False)

    assert (
        bot_failover.build_bot_redirect_url("m_1001")
        == "https://t.me/MediaPlusOfficialBot?start=m_1001"
    )


@pytest.mark.asyncio
async def test_resolve_active_bot_switches_to_backup_on_primary_failure(monkeypatch):
    from app.core import bot_failover

    monkeypatch.setattr(settings, "BOT_TOKEN", "111:dead")
    monkeypatch.setattr(settings, "BOT_USERNAME", "MediaPlusOfficialBot")
    monkeypatch.setattr(settings, "BACKUP_BOT_TOKEN", "222:alive")
    monkeypatch.setattr(settings, "BACKUP_BOT_USERNAME", "")

    calls = []

    async def fake_probe(token: str) -> tuple[bool, str | None]:
        calls.append(token)
        if token == "111:dead":
            return False, None
        if token == "222:alive":
            return True, "MediaPlusBackupBot"
        return False, None

    monkeypatch.setattr(bot_failover, "_probe_bot_get_me", fake_probe)

    active_username, active_token = await bot_failover.resolve_active_bot()
    assert active_username == "MediaPlusBackupBot"
    assert active_token == "222:alive"
    assert calls == ["111:dead", "222:alive"]

    # Second call uses TTL cache
    active_username_2, active_token_2 = await bot_failover.resolve_active_bot()
    assert (active_username_2, active_token_2) == ("MediaPlusBackupBot", "222:alive")
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_webapp_and_widget_auth_accept_backup_bot_token(monkeypatch):
    import app.api.v1.telegram_auth as auth_module
    from app.api.deps import get_db_session

    app.dependency_overrides[get_db_session] = lambda: None

    class MockUser:
        id = 7
        telegram_id = 555666777
        is_banned = False

    async def mock_upsert(*args, **kwargs):
        return MockUser()

    monkeypatch.setattr(auth_module, "_upsert_telegram_user", mock_upsert)
    monkeypatch.setattr(settings, "BOT_TOKEN", "111:primary")
    monkeypatch.setattr(settings, "BACKUP_BOT_TOKEN", "222:backup")

    auth_date = int(time.time())
    # 1. WebApp initData signed with BACKUP_BOT_TOKEN
    raw_data = {
        "query_id": "AAExx",
        "user": '{"id":555666777,"first_name":"BackupUser"}',
        "auth_date": str(auth_date),
    }
    dcs = "\n".join(f"{k}={v}" for k, v in sorted(raw_data.items()))
    secret_key = hmac.new(b"WebAppData", b"222:backup", hashlib.sha256).digest()
    raw_data["hash"] = hmac.new(secret_key, dcs.encode("utf-8"), hashlib.sha256).hexdigest()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        ok_wa = await ac.post("/api/v1/auth/telegram-webapp", json={"initData": urlencode(raw_data)})
        assert ok_wa.status_code == 200
        assert "access_token" in ok_wa.json()

        bad_data = dict(raw_data, hash="0" * 64)
        bad_wa = await ac.post("/api/v1/auth/telegram-webapp", json={"initData": urlencode(bad_data)})
        assert bad_wa.status_code == 401

        # 2. Widget login signed with BACKUP_BOT_TOKEN
        w_payload = {"id": 555666777, "first_name": "BackupUser", "auth_date": auth_date}
        w_dcs = "\n".join(f"{k}={v}" for k, v in sorted(w_payload.items()))
        w_secret = hashlib.sha256(b"222:backup").digest()
        w_payload["hash"] = hmac.new(w_secret, w_dcs.encode("utf-8"), hashlib.sha256).hexdigest()
        ok_w = await ac.post("/api/v1/auth/telegram-login", json=w_payload)
        assert ok_w.status_code == 200


@pytest.mark.asyncio
async def test_public_config_reflects_active_failover_bot(monkeypatch):
    from app.core import bot_failover

    monkeypatch.setattr(settings, "BOT_TOKEN", "111:dead")
    monkeypatch.setattr(settings, "BOT_USERNAME", "MediaPlusOfficialBot")
    monkeypatch.setattr(settings, "BACKUP_BOT_TOKEN", "222:alive")
    monkeypatch.setattr(settings, "BACKUP_BOT_USERNAME", "MediaPlusReserveBot")

    async def fake_probe(token: str) -> tuple[bool, str | None]:
        return (False, None) if token == "111:dead" else (True, "MediaPlusReserveBot")

    monkeypatch.setattr(bot_failover, "_probe_bot_get_me", fake_probe)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.get("/api/v1/auth/public-config")
    assert resp.status_code == 200
    data = resp.json()
    assert data["bot_username"] == "MediaPlusReserveBot"
    assert data["backup_bot_configured"] is True
    assert data["social_links"]["telegram_bot"] == "https://t.me/MediaPlusReserveBot"
