"""Regression tests: auto_index API calls survive a closed shared httpx.AsyncClient during shutdown."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest

BOT_DIR = str(Path(__file__).resolve().parents[1])
if BOT_DIR not in sys.path:
    sys.path.insert(0, BOT_DIR)


@pytest.mark.asyncio
async def test_api_request_resilient_retries_with_fresh_client_when_closed():
    from handlers import auto_index

    closed_client = AsyncMock()
    closed_client.is_closed = True
    closed_client.base_url = httpx.URL("http://example.test/api/v1")
    closed_client.headers = httpx.Headers({"X-Bot-Secret": "sec"})

    fake_resp = httpx.Response(200, json={"ok": True})
    fresh_client = AsyncMock()
    fresh_client.post = AsyncMock(return_value=fake_resp)
    fresh_ctx = AsyncMock()
    fresh_ctx.__aenter__ = AsyncMock(return_value=fresh_client)
    fresh_ctx.__aexit__ = AsyncMock(return_value=False)

    fake_api = SimpleNamespace(client=closed_client, base_url="http://example.test/api/v1")
    with patch.object(auto_index, "api_client", fake_api), \
         patch.object(auto_index.httpx, "AsyncClient", return_value=fresh_ctx):
        resp = await auto_index._api_request_resilient("POST", "/series/episodes/99/link-video", json={"message_id": 123})

    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    fresh_client.post.assert_awaited_once_with("/series/episodes/99/link-video", json={"message_id": 123})


@pytest.mark.asyncio
async def test_api_request_resilient_retries_on_runtime_error_client_closed_mid_call():
    from handlers import auto_index

    open_client = AsyncMock()
    open_client.is_closed = False
    open_client.base_url = httpx.URL("http://example.test/api/v1")
    open_client.headers = httpx.Headers({"X-Bot-Secret": "sec"})
    open_client.post = AsyncMock(side_effect=RuntimeError("Cannot send a request, as the client has been closed."))

    fake_resp = httpx.Response(200, json={"linked": True})
    fresh_client = AsyncMock()
    fresh_client.post = AsyncMock(return_value=fake_resp)
    fresh_ctx = AsyncMock()
    fresh_ctx.__aenter__ = AsyncMock(return_value=fresh_client)
    fresh_ctx.__aexit__ = AsyncMock(return_value=False)

    fake_api = SimpleNamespace(client=open_client, base_url="http://example.test/api/v1")
    with patch.object(auto_index, "api_client", fake_api), \
         patch.object(auto_index.httpx, "AsyncClient", return_value=fresh_ctx):
        resp = await auto_index._api_request_resilient("POST", "/movies/1/link-video", json={"message_id": 55})

    assert resp.status_code == 200
    assert resp.json() == {"linked": True}
    open_client.post.assert_awaited_once()
    fresh_client.post.assert_awaited_once()


@pytest.mark.asyncio
async def test_drain_active_flush_tasks_waits_for_in_flight_batch():
    import asyncio
    from handlers import auto_index

    finished = []

    async def _job():
        await asyncio.sleep(0.05)
        finished.append("done")

    task = asyncio.create_task(_job())
    auto_index._register_flush_task(task)
    await auto_index.drain_active_flush_tasks(timeout=2.0)
    assert finished == ["done"]
