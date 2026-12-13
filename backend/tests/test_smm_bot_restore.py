"""Regression test for restoring SMM clips on Render A via Bot API without Telethon session."""

import pytest


class _FakeBotResp:
    def __init__(self, status_code: int, json_data=None, content: bytes = b""):
        self.status_code = status_code
        self._json = json_data or {}
        self.content = content

    def json(self):
        return self._json


@pytest.mark.asyncio
async def test_restore_clip_falls_back_to_bot_api_when_telethon_session_absent(tmp_path, monkeypatch):
    from app.api.v1 import smm as smm_api

    monkeypatch.delenv("SMM_TELEGRAM_STRING_SESSION", raising=False)
    monkeypatch.delenv("TELEGRAM_STRING_SESSION", raising=False)
    monkeypatch.setattr(smm_api.settings, "BOT_TOKEN", "bot_tok_test")
    monkeypatch.setattr(smm_api.settings, "STORAGE_CHANNEL_ID", "-1003762157591")

    called = {"forward": 0, "get_file": 0, "download": 0, "delete": 0}

    class _FakeHttpClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, json=None, data=None, **kwargs):
            if url.endswith("/forwardMessage"):
                called["forward"] += 1
                assert json["message_id"] == 7445
                return _FakeBotResp(200, {"ok": True, "result": {"message_id": 9901, "video": {"file_id": "BAACAgTestClipFileId"}}})
            if url.endswith("/deleteMessage"):
                called["delete"] += 1
                assert json["message_id"] == 9901
                return _FakeBotResp(200, {"ok": True, "result": True})
            return _FakeBotResp(404)

        async def get(self, url, params=None, **kwargs):
            if url.endswith("/getFile"):
                called["get_file"] += 1
                assert params["file_id"] == "BAACAgTestClipFileId"
                return _FakeBotResp(200, {"ok": True, "result": {"file_path": "videos/clip_168.mp4"}})
            if "/file/bot" in url:
                called["download"] += 1
                return _FakeBotResp(200, content=b"MP4_VIDEO_BYTES")
            return _FakeBotResp(404)

    monkeypatch.setattr("httpx.AsyncClient", _FakeHttpClient)
    dest = tmp_path / "clip_168.mp4"
    ok = await smm_api._restore_clip_from_telegram(str(dest), 7445)
    assert ok is True
    assert dest.read_bytes() == b"MP4_VIDEO_BYTES"
    assert called == {"forward": 1, "get_file": 1, "download": 1, "delete": 1}
