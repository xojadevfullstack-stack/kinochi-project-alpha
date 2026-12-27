"""Multi-bot Pyrogram MTProto pool with Redis metadata caching and FloodWait failover."""

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass
from typing import Any

from streamer.range_utils import CHUNK_SIZE, compute_chunk_plan, slice_chunk_stream

logger = logging.getLogger(__name__)


@dataclass
class MediaMeta:
    file_id: str
    file_size: int
    mime_type: str = "video/mp4"
    file_name: str = "video.mp4"


def _normalize_chat_id(chat_id: int | str) -> int | str:
    if isinstance(chat_id, str) and chat_id.lstrip("-").isdigit():
        return int(chat_id)
    return chat_id


def _extract_media_meta(msg: Any) -> MediaMeta:
    media = getattr(msg, "video", None) or getattr(msg, "document", None) or getattr(msg, "animation", None)
    if media is None or not getattr(media, "file_id", None):
        raise ValueError("Telegram message has no streamable video or document")
    return MediaMeta(
        file_id=media.file_id,
        file_size=int(getattr(media, "file_size", 0) or 0),
        mime_type=getattr(media, "mime_type", None) or "video/mp4",
        file_name=getattr(media, "file_name", None) or "video.mp4",
    )


class BotPool:
    """Round-robin pool of Pyrogram bot clients for resilient MTProto range streaming."""

    def __init__(
        self,
        bot_tokens: list[str],
        api_id: int | None,
        api_hash: str,
        redis_client: Any = None,
        meta_ttl_seconds: int = 3600,
        flood_wait_exc_types: tuple[type[BaseException], ...] = (),
        chunk_size: int = CHUNK_SIZE,
    ):
        self.bot_tokens = [t.strip() for t in bot_tokens if t.strip()]
        self.api_id = api_id
        self.api_hash = api_hash
        self.redis = redis_client
        self.meta_ttl_seconds = meta_ttl_seconds
        self.chunk_size = chunk_size
        self._flood_wait_types = flood_wait_exc_types
        self._clients: list[Any] = []
        self._cooldown_until: dict[int, float] = {}
        self._rr_index = 0
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        if not self.bot_tokens or not self.api_id or not self.api_hash:
            logger.warning("BotPool started without bot tokens or Telegram API credentials")
            return
        from pyrogram import Client
        from pyrogram.errors import FloodWait

        if not self._flood_wait_types:
            self._flood_wait_types = (FloodWait,)
        for idx, token in enumerate(self.bot_tokens):
            client = Client(
                f"mediaplus_streamer_{idx}",
                api_id=self.api_id,
                api_hash=self.api_hash,
                bot_token=token,
                in_memory=True,
                no_updates=True,
            )
            await client.start()
            self._clients.append(client)
        logger.info("BotPool started with %d Pyrogram clients", len(self._clients))

    async def stop(self) -> None:
        for client in self._clients:
            try:
                await client.stop()
            except Exception as exc:
                logger.debug("BotPool stop error ignored: %s", exc)
        self._clients.clear()

    async def _pick_ordered_indices(self) -> list[int]:
        async with self._lock:
            total = len(self._clients)
            if total == 0:
                return []
            start_idx = self._rr_index % total
            self._rr_index = (self._rr_index + 1) % total
        now = time.monotonic()
        ordered = [(start_idx + offset) % total for offset in range(total)]
        healthy = [i for i in ordered if self._cooldown_until.get(i, 0.0) <= now]
        cooling = [i for i in ordered if i not in healthy]
        return healthy + cooling

    def _mark_flood_wait(self, idx: int, exc: BaseException) -> None:
        wait_sec = int(getattr(exc, "value", 30) or 30)
        self._cooldown_until[idx] = time.monotonic() + wait_sec
        logger.warning("Bot #%d hit FloodWait (%ss), failing over", idx, wait_sec)

    async def get_media_meta(
        self,
        chat_id: int | str,
        message_id: int,
        force_refresh: bool = False,
    ) -> MediaMeta:
        cache_key = f"stream:meta:{chat_id}:{message_id}"
        if self.redis is not None and not force_refresh:
            try:
                cached = await self.redis.get(cache_key)
                if cached:
                    raw = json.loads(cached.decode("utf-8") if isinstance(cached, bytes) else cached)
                    return MediaMeta(**raw)
            except Exception as exc:
                logger.debug("Redis meta cache read error: %s", exc)

        indices = await self._pick_ordered_indices()
        if not indices:
            raise RuntimeError("No stream bot clients available")

        norm_chat = _normalize_chat_id(chat_id)
        last_err: BaseException | None = None
        for idx in indices:
            client = self._clients[idx]
            try:
                msg = await client.get_messages(norm_chat, int(message_id))
                meta = _extract_media_meta(msg)
                if self.redis is not None:
                    try:
                        await self.redis.set(cache_key, json.dumps(asdict(meta)), ex=self.meta_ttl_seconds)
                    except Exception as exc:
                        logger.debug("Redis meta cache write error: %s", exc)
                return meta
            except self._flood_wait_types as fw:
                self._mark_flood_wait(idx, fw)
                last_err = fw
            except Exception as exc:
                last_err = exc
        raise RuntimeError(f"Failed to resolve Telegram media metadata: {last_err}")

    async def stream_range(
        self,
        chat_id: int | str,
        message_id: int,
        meta: MediaMeta,
        start: int,
        end: int,
    ) -> AsyncIterator[bytes]:
        indices = await self._pick_ordered_indices()
        if not indices:
            raise RuntimeError("No stream bot clients available")

        first_chunk, chunk_limit, _ = compute_chunk_plan(start, end, chunk_size=self.chunk_size)
        current_meta = meta
        refreshed = False
        last_err: BaseException | None = None

        for idx in indices:
            client = self._clients[idx]
            sent_any = False
            try:
                raw_chunks = client.stream_media(
                    current_meta.file_id,
                    limit=chunk_limit,
                    offset=first_chunk,
                )
                async for piece in slice_chunk_stream(raw_chunks, start, end, chunk_size=self.chunk_size):
                    sent_any = True
                    yield piece
                return
            except self._flood_wait_types as fw:
                self._mark_flood_wait(idx, fw)
                last_err = fw
                if sent_any:
                    return
            except Exception as exc:
                last_err = exc
                if "FILE_REFERENCE" in str(exc).upper() and not refreshed:
                    refreshed = True
                    current_meta = await self.get_media_meta(chat_id, message_id, force_refresh=True)
                    continue
                if sent_any:
                    return
        raise RuntimeError(f"All stream bots failed: {last_err}")
