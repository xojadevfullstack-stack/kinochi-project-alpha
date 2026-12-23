"""Unit tests for multi-Render service role splitting in run.py."""

import asyncio
import importlib.util
import json
from pathlib import Path

import pytest


def _load_root_run_module():
    repo_root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("kinochi_root_run", repo_root / "run.py")
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def test_resolve_runtime_flags_defaults_all_enabled():
    run_mod = _load_root_run_module()
    flags = run_mod.resolve_runtime_flags({})
    assert flags == {
        "role": "all",
        "api": True,
        "bot": True,
        "redirect_bot": True,
        "catalog": True,
        "smm": True,
    }


@pytest.mark.parametrize(
    ("role", "expected"),
    [
        (
            "api_bot",
            {"role": "api_bot", "api": True, "bot": True, "redirect_bot": True, "catalog": False, "smm": False},
        ),
        (
            "catalog",
            {"role": "catalog", "api": False, "bot": False, "redirect_bot": False, "catalog": True, "smm": False},
        ),
        (
            "smm",
            {"role": "smm", "api": False, "bot": False, "redirect_bot": False, "catalog": False, "smm": True},
        ),
        (
            "api",
            {"role": "api", "api": True, "bot": False, "redirect_bot": False, "catalog": False, "smm": False},
        ),
        (
            "bot",
            {"role": "bot", "api": False, "bot": True, "redirect_bot": True, "catalog": False, "smm": False},
        ),
    ],
)
def test_resolve_runtime_flags_presets(role, expected):
    run_mod = _load_root_run_module()
    assert run_mod.resolve_runtime_flags({"SERVICE_ROLE": role}) == expected


def test_resolve_runtime_flags_explicit_overrides_and_invalid_role():
    run_mod = _load_root_run_module()
    flags = run_mod.resolve_runtime_flags(
        {
            "SERVICE_ROLE": "catalog",
            "RUN_SMM_WORKER": "true",
            "RUN_API": "false",
        }
    )
    assert flags["catalog"] is True
    assert flags["smm"] is True
    assert flags["api"] is False

    flags2 = run_mod.resolve_runtime_flags(
        {
            "SERVICE_ROLE": "api_bot",
            "RUN_REDIRECT_BOT": "false",
        }
    )
    assert flags2["api"] is True
    assert flags2["bot"] is True
    assert flags2["redirect_bot"] is False

    with pytest.raises(ValueError, match="SERVICE_ROLE"):
        run_mod.resolve_runtime_flags({"SERVICE_ROLE": "unknown_role"})


@pytest.mark.asyncio
async def test_worker_health_server_responds_to_health_and_head():
    run_mod = _load_root_run_module()
    server = await run_mod.start_worker_health_server(host="127.0.0.1", port=0, role="catalog")
    try:
        sock = server.sockets[0]
        port = sock.getsockname()[1]

        async def _req(raw: bytes) -> bytes:
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            writer.write(raw)
            await writer.drain()
            data = await asyncio.wait_for(reader.read(4096), timeout=3.0)
            writer.close()
            await writer.wait_closed()
            return data

        resp = await _req(b"GET /health HTTP/1.1\r\nHost: localhost\r\n\r\n")
        head, body = resp.split(b"\r\n\r\n", 1)
        assert b"200 OK" in head
        payload = json.loads(body.decode("utf-8"))
        assert payload["status"] == "healthy"
        assert payload["mode"] == "worker"
        assert payload["role"] == "catalog"

        head_resp = await _req(b"HEAD / HTTP/1.1\r\nHost: localhost\r\n\r\n")
        h_head, h_body = head_resp.split(b"\r\n\r\n", 1)
        assert b"200 OK" in h_head
        assert h_body == b""

        not_found = await _req(b"GET /does-not-exist HTTP/1.1\r\nHost: localhost\r\n\r\n")
        assert b"404 Not Found" in not_found
    finally:
        server.close()
        await server.wait_closed()


def test_worker_db_pool_settings_respected_on_render(monkeypatch):
    from app.infrastructure.db import session as db_session

    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setattr(db_session.settings, "DB_POOL_SIZE", 2)
    monkeypatch.setattr(db_session.settings, "DB_MAX_OVERFLOW", 2)
    kwargs = db_session.get_engine_kwargs("postgresql+asyncpg://user:pass@host/db")
    assert kwargs["pool_size"] == 2
    assert kwargs["max_overflow"] == 2


def test_should_run_standalone_channel_digest_for_api_bot_without_smm():
    run_mod = _load_root_run_module()
    assert run_mod.should_run_standalone_channel_digest({"api": True, "bot": True, "smm": False}) is True
    assert run_mod.should_run_standalone_channel_digest({"api": True, "bot": False, "smm": False}) is True
    assert run_mod.should_run_standalone_channel_digest({"api": False, "bot": False, "smm": True}) is False
    assert run_mod.should_run_standalone_channel_digest({"api": True, "bot": True, "smm": True}) is False
    assert run_mod.should_run_standalone_channel_digest({"api": False, "bot": False, "catalog": True, "smm": False}) is False


@pytest.mark.asyncio
async def test_run_standalone_channel_digest_tick_flushes_even_if_announce_disabled(monkeypatch):
    from unittest.mock import AsyncMock, MagicMock, patch

    run_mod = _load_root_run_module()
    monkeypatch.setenv("CHANNEL_ANNOUNCE_ENABLED", "0")
    monkeypatch.setenv("CHANNEL_DIGEST_ENABLED", "1")

    fake_db = AsyncMock()
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=fake_db)
    cm.__aexit__ = AsyncMock(return_value=False)

    with (
        patch("app.infrastructure.db.session.async_session_factory", return_value=cm),
        patch("app.core.channel_digest.flush_due_channel_digest", new=AsyncMock(return_value=1)) as mock_digest,
    ):
        sent = await run_mod.run_standalone_channel_digest_tick()
        assert sent == 1
        mock_digest.assert_awaited_once_with(fake_db)
        fake_db.commit.assert_awaited_once()

