"""FastAPI entrypoint for the standalone VPS MTProto range-streaming microservice."""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse

from streamer.bot_pool import BotPool
from streamer.range_utils import parse_range_header
from streamer.token import verify_stream_token


def _parse_tokens(raw: str) -> list[str]:
    return [t.strip() for t in (raw or "").split(",") if t.strip()]


@asynccontextmanager
async def lifespan(app_instance: FastAPI):
    redis_client = None
    redis_url = (os.getenv("REDIS_URL") or "").strip()
    if redis_url:
        import redis.asyncio as aioredis

        redis_client = aioredis.from_url(redis_url)

    tokens = _parse_tokens(os.getenv("STREAM_BOT_TOKENS", ""))
    api_id_raw = os.getenv("TELEGRAM_API_ID", "").strip()
    api_id = int(api_id_raw) if api_id_raw.isdigit() else None
    api_hash = os.getenv("TELEGRAM_API_HASH", "").strip()

    pool = BotPool(
        bot_tokens=tokens,
        api_id=api_id,
        api_hash=api_hash,
        redis_client=redis_client,
    )
    await pool.start()
    app_instance.state.pool = pool
    app_instance.state.signing_secret = (os.getenv("STREAM_SIGNING_SECRET") or "").strip()
    try:
        yield
    finally:
        await pool.stop()
        if redis_client is not None:
            await redis_client.aclose()


app = FastAPI(title="MediaPlus MTProto Streamer", lifespan=lifespan)

_cors_raw = os.getenv("CORS_ORIGINS", "*")
_cors_origins = [o.strip() for o in _cors_raw.split(",") if o.strip()] or ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_methods=["GET", "HEAD", "OPTIONS"],
    allow_headers=["Range", "Content-Type"],
    expose_headers=["Accept-Ranges", "Content-Range", "Content-Length", "Content-Type"],
)


@app.get("/health")
async def health():
    pool: BotPool | None = getattr(app.state, "pool", None)
    return {
        "status": "ok",
        "bots_connected": len(pool._clients) if pool else 0,
    }


async def _resolve_stream_context(token: str):
    secret = getattr(app.state, "signing_secret", "") or os.getenv("STREAM_SIGNING_SECRET", "")
    try:
        claims = verify_stream_token(secret, token)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    pool: BotPool | None = getattr(app.state, "pool", None)
    if pool is None:
        raise HTTPException(status_code=503, detail="Stream bot pool is not initialized")

    try:
        meta = await pool.get_media_meta(claims["c"], int(claims["m"]))
    except Exception as exc:
        raise HTTPException(status_code=404, detail=f"Media not found: {exc}") from exc
    if meta.file_size <= 0:
        raise HTTPException(status_code=404, detail="Media file is empty")
    return pool, claims, meta


@app.head("/s/{token}")
async def head_stream(token: str):
    _, _, meta = await _resolve_stream_context(token)
    return Response(
        status_code=200,
        headers={
            "Accept-Ranges": "bytes",
            "Content-Length": str(meta.file_size),
            "Content-Type": meta.mime_type,
            "Cache-Control": "private, max-age=300",
        },
    )


@app.get("/s/{token}")
async def get_stream(token: str, request: Request):
    pool, claims, meta = await _resolve_stream_context(token)
    range_header = request.headers.get("range")
    try:
        parsed_range = parse_range_header(range_header, meta.file_size)
    except ValueError as exc:
        raise HTTPException(
            status_code=416,
            detail=str(exc),
            headers={"Content-Range": f"bytes */{meta.file_size}"},
        ) from exc

    if parsed_range is None:
        start, end = 0, meta.file_size - 1
        status_code = 200
        headers = {
            "Accept-Ranges": "bytes",
            "Content-Length": str(meta.file_size),
            "Content-Type": meta.mime_type,
            "Cache-Control": "private, max-age=300",
        }
    else:
        start, end = parsed_range
        status_code = 206
        content_length = end - start + 1
        headers = {
            "Accept-Ranges": "bytes",
            "Content-Range": f"bytes {start}-{end}/{meta.file_size}",
            "Content-Length": str(content_length),
            "Content-Type": meta.mime_type,
            "Cache-Control": "private, max-age=300",
        }

    iterator = pool.stream_range(claims["c"], int(claims["m"]), meta, start, end)
    return StreamingResponse(
        iterator,
        status_code=status_code,
        headers=headers,
        media_type=meta.mime_type,
    )
