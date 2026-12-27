"""HTTP Byte-Range parsing and 1 MiB MTProto chunk-slicing utilities."""

from collections.abc import AsyncIterator

CHUNK_SIZE = 1024 * 1024  # Pyrogram stream_media fixed chunk size (1 MiB)


def parse_range_header(range_header: str | None, file_size: int) -> tuple[int, int] | None:
    """Parse HTTP Range header ('bytes=start-end') into inclusive (start, end) bounds."""
    if not range_header:
        return None
    if file_size <= 0:
        raise ValueError("Empty media file")
    value = range_header.strip()
    if not value.lower().startswith("bytes="):
        raise ValueError("Unsupported range unit")
    spec = value[6:].split(",")[0].strip()
    if "-" not in spec:
        raise ValueError("Malformed range spec")
    raw_start, raw_end = spec.split("-", 1)
    if raw_start == "":
        if not raw_end.isdigit():
            raise ValueError("Malformed suffix range")
        suffix = int(raw_end)
        if suffix <= 0:
            raise ValueError("Zero suffix range")
        start = max(0, file_size - suffix)
        end = file_size - 1
    else:
        if not raw_start.isdigit():
            raise ValueError("Malformed range start")
        start = int(raw_start)
        if raw_end == "":
            end = file_size - 1
        elif raw_end.isdigit():
            end = min(int(raw_end), file_size - 1)
        else:
            raise ValueError("Malformed range end")
    if start >= file_size or start > end or start < 0:
        raise ValueError("Range not satisfiable")
    return start, end


def compute_chunk_plan(start: int, end: int, chunk_size: int = CHUNK_SIZE) -> tuple[int, int, int]:
    """Return (first_chunk_index, chunk_limit, skip_bytes_in_first_chunk)."""
    first_chunk = start // chunk_size
    last_chunk = end // chunk_size
    chunk_limit = last_chunk - first_chunk + 1
    skip_in_first = start % chunk_size
    return first_chunk, chunk_limit, skip_in_first


async def slice_chunk_stream(
    chunks: AsyncIterator[bytes],
    start: int,
    end: int,
    chunk_size: int = CHUNK_SIZE,
) -> AsyncIterator[bytes]:
    """Yield exact byte slices covering inclusive [start, end] from 1 MiB MTProto chunks."""
    total_needed = end - start + 1
    skip = start % chunk_size
    sent = 0
    idx = 0
    async for chunk in chunks:
        if idx == 0 and skip:
            chunk = chunk[skip:]
        idx += 1
        if not chunk:
            continue
        remaining = total_needed - sent
        if remaining <= 0:
            break
        if len(chunk) > remaining:
            chunk = chunk[:remaining]
        sent += len(chunk)
        yield chunk
        if sent >= total_needed:
            break
