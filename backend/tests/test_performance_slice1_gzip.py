import pytest
from httpx import AsyncClient, ASGITransport

from app.main import app


@pytest.mark.asyncio
async def test_openapi_json_is_gzip_compressed():
    """Large JSON responses must be gzip-compressed when client accepts gzip."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/openapi.json", headers={"Accept-Encoding": "gzip"})
    assert resp.status_code == 200
    assert resp.headers.get("content-encoding") == "gzip"


@pytest.mark.asyncio
async def test_telegram_poster_proxy_skips_gzip_compression(monkeypatch):
    """Binary image proxy /api/v1/posters/tg/{file_id} must bypass GZip to avoid CPU waste."""
    from app.infrastructure.telegram.telegram_client import telegram_client

    fake_jpeg = b"\xff\xd8\xff\xe0" + (b"A" * 2048)

    async def _fake_download(file_id: str):
        return (fake_jpeg, "image/jpeg")

    monkeypatch.setattr(telegram_client, "download_file_bytes", _fake_download)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get(
            "/api/v1/posters/tg/AgACAgIAAxkBAAIBZ2TestFileId1234567890",
            headers={"Accept-Encoding": "gzip"},
        )
    assert resp.status_code == 200
    assert resp.headers.get("content-encoding") is None
    assert resp.content == fake_jpeg
