import base64
import hashlib
import hmac
import json
import time

import pytest
from httpx import ASGITransport, AsyncClient


def _make_token(secret: str, chat_id: str, message_id: int, exp_offset: int = 3600) -> str:
    payload = {
        "c": str(chat_id),
        "m": int(message_id),
        "t": "movie",
        "tid": 1,
        "exp": int(time.time()) + exp_offset,
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    p_b64 = base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
    sig = hmac.new(secret.encode("utf-8"), p_b64.encode("ascii"), hashlib.sha256).digest()
    s_b64 = base64.urlsafe_b64encode(sig).rstrip(b"=").decode("ascii")
    return f"{p_b64}.{s_b64}"


def test_parse_range_header_and_chunk_plan():
    from streamer.range_utils import CHUNK_SIZE, compute_chunk_plan, parse_range_header

    assert parse_range_header(None, 5_000_000) is None
    assert parse_range_header("bytes=0-999", 5_000_000) == (0, 999)
    assert parse_range_header("bytes=1500000-", 5_000_000) == (1_500_000, 4_999_999)
    assert parse_range_header("bytes=4000000-9999999", 5_000_000) == (4_000_000, 4_999_999)
    assert parse_range_header("bytes=-500", 5_000_000) == (4_999_500, 4_999_999)

    with pytest.raises(ValueError):
        parse_range_header("bytes=5000000-5000100", 5_000_000)
    with pytest.raises(ValueError):
        parse_range_header("bytes=200-100", 5_000_000)

    first_chunk, limit, skip = compute_chunk_plan(1_500_000, 2_500_000)
    assert CHUNK_SIZE == 1024 * 1024
    assert first_chunk == 1
    assert limit == 2
    assert skip == 1_500_000 - CHUNK_SIZE


@pytest.mark.asyncio
async def test_slice_chunk_stream_exact_bytes():
    from streamer.range_utils import slice_chunk_stream

    # Simulate 3 chunks of 10 bytes each (total 30 bytes: b"0123456789abcdefghijABCDEFGHIJ")
    full = b"0123456789abcdefghijABCDEFGHIJ"

    async def fake_chunks():
        yield full[10:20]  # chunk 1
        yield full[20:30]  # chunk 2

    out = bytearray()
    async for part in slice_chunk_stream(fake_chunks(), start=13, end=24, chunk_size=10):
        out.extend(part)

    assert bytes(out) == full[13:25]


@pytest.mark.asyncio
async def test_bot_pool_failover_and_http_range_endpoints(monkeypatch):
    from streamer import app as streamer_app_module
    from streamer.bot_pool import BotPool, MediaMeta

    secret = "vps-stream-secret-xyz"
    monkeypatch.setenv("STREAM_SIGNING_SECRET", secret)

    fake_video = bytes((i % 251) for i in range(2500))

    class FakeFloodWait(Exception):
        def __init__(self, value: int):
            self.value = value

    class FakeBot:
        def __init__(self, fail_flood: bool = False):
            self.fail_flood = fail_flood
            self.calls = 0

        async def get_messages(self, chat_id, message_id):
            class Video:
                file_id = "fresh-file-id"
                file_size = len(fake_video)
                mime_type = "video/mp4"
                file_name = "movie.mp4"

            class Msg:
                video = Video()
                document = None

            return Msg()

        async def stream_media(self, file_id, limit=0, offset=0):
            self.calls += 1
            if self.fail_flood:
                raise FakeFloodWait(30)
            chunk_size = 1024
            start_chunk = offset
            end_chunk = offset + limit if limit > 0 else 999
            for c_idx in range(start_chunk, end_chunk):
                s = c_idx * chunk_size
                if s >= len(fake_video):
                    break
                yield fake_video[s : s + chunk_size]

    class FakeRedis:
        def __init__(self):
            self.store = {}

        async def get(self, key):
            return self.store.get(key)

        async def set(self, key, value, ex=None):
            self.store[key] = value

    fake_redis = FakeRedis()
    bot_bad = FakeBot(fail_flood=True)
    bot_good = FakeBot(fail_flood=False)
    pool = BotPool(
        bot_tokens=["111:BAD", "222:GOOD"],
        api_id=1,
        api_hash="hash",
        redis_client=fake_redis,
        flood_wait_exc_types=(FakeFloodWait,),
        chunk_size=1024,
    )
    pool._clients = [bot_bad, bot_good]

    meta = await pool.get_media_meta("-100123", 42)
    assert isinstance(meta, MediaMeta)
    assert meta.file_size == 2500
    assert "stream:meta:-100123:42" in fake_redis.store

    # Inject pool into FastAPI app state
    streamer_app_module.app.state.pool = pool
    streamer_app_module.app.state.signing_secret = secret

    valid_token = _make_token(secret, "-100123", 42, exp_offset=3600)
    expired_token = _make_token(secret, "-100123", 42, exp_offset=-60)

    async with AsyncClient(
        transport=ASGITransport(app=streamer_app_module.app),
        base_url="http://stream.test",
    ) as ac:
        # Invalid/expired token -> 403
        r_bad = await ac.get("/s/bad.token")
        assert r_bad.status_code == 403
        r_exp = await ac.get(f"/s/{expired_token}")
        assert r_exp.status_code == 403

        # HEAD returns Content-Length + Accept-Ranges
        r_head = await ac.head(f"/s/{valid_token}")
        assert r_head.status_code == 200
        assert r_head.headers["accept-ranges"] == "bytes"
        assert r_head.headers["content-length"] == "2500"

        # Force round-robin to start on bot_bad to prove FloodWait failover
        pool._rr_index = 0
        # Range request crossing 1024-byte chunk boundary -> 206 Partial Content
        r_range = await ac.get(
            f"/s/{valid_token}",
            headers={"Range": "bytes=900-1500"},
        )
        assert r_range.status_code == 206
        assert r_range.headers["content-range"] == "bytes 900-1500/2500"
        assert r_range.headers["content-length"] == "601"
        assert r_range.content == fake_video[900:1501]
        assert bot_bad.calls == 1  # failed over after FloodWait
        assert bot_good.calls == 1

        # Out-of-bounds range -> 416
        r_oob = await ac.get(
            f"/s/{valid_token}",
            headers={"Range": "bytes=9999-10000"},
        )
        assert r_oob.status_code == 416

        # Empty media file (file_size == 0) -> 404 instead of 200 with end=-1
        empty_token = _make_token(secret, "-100123", 99, exp_offset=3600)
        fake_redis.store["stream:meta:-100123:99"] = json.dumps(
            {
                "file_id": "empty-file-id",
                "file_size": 0,
                "mime_type": "video/mp4",
                "file_name": "empty.mp4",
            }
        )
        r_empty_head = await ac.head(f"/s/{empty_token}")
        assert r_empty_head.status_code == 404
        r_empty_get = await ac.get(f"/s/{empty_token}")
        assert r_empty_get.status_code == 404
