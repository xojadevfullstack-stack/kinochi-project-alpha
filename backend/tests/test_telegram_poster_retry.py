"""Unit tests for resilient Telegram poster byte downloads."""

import pytest


class _FakeResp:
    def __init__(self, status_code: int, json_data=None, content: bytes = b""):
        self.status_code = status_code
        self._json = json_data or {}
        self.content = content

    def json(self):
        return self._json


class _FakeAsyncClient:
    def __init__(self, responder):
        self._responder = responder

    async def get(self, url, **kwargs):
        return self._responder(url, kwargs)


@pytest.mark.asyncio
async def test_download_bytes_retries_on_transient_error_and_stale_cached_path(monkeypatch):
    from app.infrastructure.telegram.telegram_client import TelegramClient

    cache_store: dict[str, str] = {}

    async def _fake_get_cache(key):
        return cache_store.get(key)

    async def _fake_set_cache(key, val, ttl_seconds=0):
        cache_store[key] = val

    async def _fake_delete_cache(key):
        cache_store.pop(key, None)

    monkeypatch.setattr("app.core.cache.get_cache", _fake_get_cache)
    monkeypatch.setattr("app.core.cache.set_cache", _fake_set_cache)
    monkeypatch.setattr("app.core.cache.delete_cache", _fake_delete_cache, raising=False)

    # Case 1: transient 502 on getFile then 200 OK
    calls = []

    def _resp_transient(url, kwargs):
        calls.append(url)
        if "/getFile" in url:
            if len([c for c in calls if "/getFile" in c]) == 1:
                return _FakeResp(502, {"ok": False})
            return _FakeResp(200, {"ok": True, "result": {"file_path": "photos/fresh.jpg"}})
        return _FakeResp(200, content=b"IMG_BYTES")

    tc = TelegramClient()
    res1 = await tc._download_bytes_with_token(_FakeAsyncClient(_resp_transient), "tok1", "fid_abc123")
    assert res1 == (b"IMG_BYTES", "image/jpeg")

    # Case 2: stale cached file_path returns 404 -> evicts cache, fetches fresh getFile -> 200 OK
    import hashlib

    tok_tag = hashlib.sha256(b"tok2").hexdigest()[:8]
    cache_store[f"cache:tg_file_path:{tok_tag}:fid_stale"] = "photos/old_expired.jpg"

    def _resp_stale(url, kwargs):
        if "old_expired.jpg" in url:
            return _FakeResp(404)
        if "/getFile" in url:
            return _FakeResp(200, {"ok": True, "result": {"file_path": "photos/new_valid.png"}})
        if "new_valid.png" in url:
            return _FakeResp(200, content=b"PNG_BYTES")
        return _FakeResp(500)

    res2 = await tc._download_bytes_with_token(_FakeAsyncClient(_resp_stale), "tok2", "fid_stale")
    assert res2 == (b"PNG_BYTES", "image/png")
