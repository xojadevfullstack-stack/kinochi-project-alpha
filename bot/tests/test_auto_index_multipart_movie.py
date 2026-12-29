"""TDD tests for multi-part movie forwarding/upload in auto_index (with and without captions)."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from handlers import auto_index


@pytest.mark.parametrize(
    "caption,filename,expected",
    [
        ("Oppenheimer 1-qism", None, 1),
        ("Oppenheimer 2-qism", None, 2),
        ("Dune Part 1 (2024)", None, 1),
        ("Dune Part II", None, 2),
        ("Film part_3 1080p", None, 3),
        ("Фильм часть 2", None, 2),
        ("ч.1", None, 1),
        (None, "Avatar_p2_1080p.mp4", 2),
        (None, "KillBill.CD1.mkv", 1),
        (None, "LOTR_Disc_2.mp4", 2),
        # Should NOT false-positive on sequel titles, resolutions, codecs, or years
        ("O'yinchoqlar tarixi 5", "toy_story_5_1080p.mp4", None),
        (None, "movie_2025_1080p.mp4", None),
        (None, "film_720p_mp4.mp4", None),
        ("", "", None),
    ],
)
def test_extract_movie_part_number(caption, filename, expected):
    assert auto_index.extract_movie_part_number(caption, filename) == expected


def _fake_msg(msg_id: int, caption: str | None = None, file_name: str | None = None, fid: str = "fid"):
    return SimpleNamespace(
        message_id=msg_id,
        chat=SimpleNamespace(id=-100123),
        message_thread_id=777,
        caption=caption,
        text=None,
        video=SimpleNamespace(file_id=f"{fid}_{msg_id}", duration=3600, file_name=file_name),
        document=None,
        reply=AsyncMock(),
    )


def test_assign_movie_batch_parts_with_and_without_captions():
    # Single normal movie without caption -> part_number=None (unchanged behavior)
    m1 = _fake_msg(10)
    assert auto_index.assign_movie_batch_parts([m1], []) == [(m1, None)]

    # Single movie with explicit part caption
    m_p2 = _fake_msg(11, caption="2-qism")
    assert auto_index.assign_movie_batch_parts([m_p2], []) == [(m_p2, 2)]

    # Two videos forwarded together WITHOUT captions -> 1, 2 by message_id order
    a, b = _fake_msg(20), _fake_msg(21)
    assert auto_index.assign_movie_batch_parts([a, b], []) == [(a, 1), (b, 2)]

    # Two videos forwarded out of order WITH captions -> preserve explicit part numbers
    p2, p1 = _fake_msg(30, caption="Part 2"), _fake_msg(31, caption="Part 1")
    assert auto_index.assign_movie_batch_parts([p2, p1], []) == [(p2, 2), (p1, 1)]

    # Continuation: Part 1 already in DB, new video forwarded WITHOUT caption -> Part 2
    existing = [{"language": "O'zbekcha", "part_number": 1, "telegram_file_id": "old1"}]
    m_next = _fake_msg(40)
    assert auto_index.assign_movie_batch_parts([m_next], existing) == [(m_next, 2)]

    # Normal movie already in DB (part_number=None), duplicate forwarded WITHOUT caption -> None (skip duplicate)
    existing_plain = [{"language": "O'zbekcha", "part_number": None, "telegram_file_id": "old_plain"}]
    m_dup = _fake_msg(50)
    assert auto_index.assign_movie_batch_parts([m_dup], existing_plain) == [(m_dup, None)]


@pytest.mark.asyncio
async def test_process_movie_message_links_part_2_without_skipping_existing_part_1(monkeypatch):
    monkeypatch.setattr(auto_index.settings, "AUTO_INDEX_DRY_RUN", False)
    movie = {
        "id": 99,
        "title": "Test Multi-Part",
        "code": "TMP99",
        "short_code": "9999",
        "tmdb_id": 12345,
        "runtime": 180,
        "translations": [
            {"id": 1, "language": "O'zbekcha", "part_number": 1, "telegram_file_id": "fid_1", "storage_channel_message_id": 100}
        ],
    }
    msg2 = _fake_msg(202, caption="Part 2")
    bot = AsyncMock()
    captured_payloads: list[dict] = []

    async def fake_req(method, url, **kwargs):
        captured_payloads.append({"url": url, "params": kwargs.get("params"), "json": kwargs.get("json")})
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {**movie, "translations": movie["translations"] + [{"id": 2, "language": "O'zbekcha", "part_number": 2}]}
        resp.raise_for_status = MagicMock()
        return resp

    with patch.object(auto_index, "_api_request_resilient", side_effect=fake_req), \
         patch.object(auto_index, "safe_copy_message_with_retry", new=AsyncMock(return_value=SimpleNamespace(message_id=502))), \
         patch.object(auto_index, "_resolve_bot_username", new=AsyncMock(return_value="MediaPlusOfficialBot")), \
         patch.object(auto_index, "_send_indexed_reply", new=AsyncMock()) as reply_mock, \
         patch.object(auto_index.api_client, "get_movie_franchise_context", new=AsyncMock(return_value=None)):
        await auto_index.process_movie_message(msg2, bot, movie, part_number=2)

    link_calls = [c for c in captured_payloads if not (c["params"] or {}).get("check_only")]
    assert len(link_calls) == 1
    assert link_calls[0]["json"]["part_number"] == 2
    assert "2-qism" in reply_mock.call_args.args[1]


@pytest.mark.asyncio
async def test_flush_source_batch_forwards_two_captionless_movie_videos_as_parts_1_and_2(monkeypatch):
    monkeypatch.setattr(auto_index.settings, "AUTO_CONTENT_ENABLED", True)
    monkeypatch.setattr(auto_index.settings, "AUTO_INDEX_ALLOWED_CHAT_IDS", [-100123])

    source_key = "-100123:777"
    m1, m2 = _fake_msg(301), _fake_msg(302)
    batch = auto_index.SourceBatch(first_arrival=0.0)
    batch.messages = [m1, m2]
    auto_index.source_batches[source_key] = batch

    movie = {"id": 55, "title": "Two Part Film", "translations": []}
    calls: list[tuple[int, int | None]] = []

    async def fake_proc(msg, _bot, _movie, part_number=None):
        calls.append((msg.message_id, part_number))

    with patch.object(auto_index, "decide_topic", new=AsyncMock(return_value=("INDEX_MOVIE", movie, "ok"))), \
         patch.object(auto_index, "process_movie_message", side_effect=fake_proc):
        await auto_index.flush_source_batch(source_key, AsyncMock(), delay=0.0)

    assert calls == [(301, 1), (302, 2)]
