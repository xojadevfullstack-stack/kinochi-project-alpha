"""Unit tests for Kubernetes-style resource limits (memory watermark, poster LRU & semaphore)."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest


def test_get_available_memory_mb_respects_cgroup_and_meminfo(tmp_path, monkeypatch):
    from app.core import quota_budget

    meminfo = tmp_path / "meminfo"
    meminfo.write_text("MemTotal:        2097152 kB\nMemAvailable:    1048576 kB\n", encoding="utf-8")
    cg_max = tmp_path / "memory.max"
    cg_cur = tmp_path / "memory.current"
    cg_max.write_text(str(512 * 1024 * 1024), encoding="utf-8")
    cg_cur.write_text(str(412 * 1024 * 1024), encoding="utf-8")

    monkeypatch.setattr(quota_budget, "_PROC_MEMINFO_PATH", str(meminfo))
    monkeypatch.setattr(quota_budget, "_CGROUP_V2_MAX_PATH", str(cg_max))
    monkeypatch.setattr(quota_budget, "_CGROUP_V2_CUR_PATH", str(cg_cur))

    avail = quota_budget.get_available_memory_mb()
    assert avail is not None
    assert 99.0 <= avail <= 101.0


def test_ensure_render_memory_headroom_trims_and_defers_when_low(monkeypatch):
    from app.core import quota_budget

    readings = iter([80.0, 95.0])
    trim_calls = 0

    def _fake_avail():
        return next(readings)

    def _fake_trim():
        nonlocal trim_calls
        trim_calls += 1

    monkeypatch.setattr(quota_budget, "get_available_memory_mb", _fake_avail)
    monkeypatch.setattr(quota_budget, "trim_process_memory", _fake_trim)

    ok, avail = quota_budget.ensure_render_memory_headroom(min_free_mb=120.0)
    assert ok is False
    assert avail == 95.0
    assert trim_calls == 1

    readings_ok = iter([90.0, 150.0])
    monkeypatch.setattr(quota_budget, "get_available_memory_mb", lambda: next(readings_ok))
    ok2, avail2 = quota_budget.ensure_render_memory_headroom(min_free_mb=120.0)
    assert ok2 is True
    assert avail2 == 150.0


@pytest.mark.asyncio
async def test_catalog_worker_defers_item_on_low_memory_without_crash(monkeypatch):
    from app.core import quota_budget
    from scraper import catalog_worker

    monkeypatch.setenv("RENDER_CATALOG_ENABLED", "true")
    monkeypatch.setenv("CATALOG_TELEGRAM_STRING_SESSION", "sess_cat_1")
    monkeypatch.setenv("SMM_TELEGRAM_STRING_SESSION", "sess_smm_2")
    monkeypatch.setenv("TELEGRAM_API_ID", "12345")
    monkeypatch.setenv("TELEGRAM_API_HASH", "hash_ok")

    fake_item = MagicMock(id="asilmedia_999", source="asilmedia")
    fake_qm = MagicMock(
        recover_stale_in_progress_async=AsyncMock(),
        claim_next_async=AsyncMock(return_value=fake_item),
        update_status_async=AsyncMock(),
    )
    monkeypatch.setattr(catalog_worker, "QueueManager", lambda session_factory=None: fake_qm)
    monkeypatch.setattr(catalog_worker, "_count_today_forward_published", AsyncMock(return_value=0))
    monkeypatch.setattr(catalog_worker, "_count_published_by_media_type", AsyncMock(return_value={"movie": 10, "series": 10, "dorama": 5, "multfilm": 5, "anime": 10}))
    monkeypatch.setattr(quota_budget, "ensure_render_memory_headroom", lambda min_free_mb=None: (False, 72.5))

    pipeline_called = False

    def _fail_if_called(*args, **kwargs):
        nonlocal pipeline_called
        pipeline_called = True
        return MagicMock()

    monkeypatch.setattr(catalog_worker, "_build_telethon_client", _fail_if_called)

    res = await catalog_worker.run_catalog_worker_tick(session_factory=MagicMock())
    assert res["skipped"] == "low_memory"
    assert pipeline_called is False
    fake_qm.update_status_async.assert_awaited_once()
    assert fake_qm.update_status_async.call_args.args[1] == "queued"


@pytest.mark.asyncio
async def test_poster_lru_cache_evicts_by_byte_budget_and_limits_concurrency(monkeypatch):
    from app.infrastructure.telegram.telegram_client import TelegramClient

    tc = TelegramClient()
    tc.bot_token = "tok_test"
    tc.clear_poster_cache()
    monkeypatch.setenv("TG_POSTER_CACHE_MAX_BYTES", "10")
    monkeypatch.setenv("TG_POSTER_MAX_CONCURRENT", "2")

    in_flight = 0
    max_in_flight = 0
    fetch_calls = 0

    async def _slow_fetch(client, tok, fid):
        nonlocal in_flight, max_in_flight, fetch_calls
        in_flight += 1
        fetch_calls += 1
        max_in_flight = max(max_in_flight, in_flight)
        await asyncio.sleep(0.05)
        in_flight -= 1
        return (fid.encode("ascii")[:6].ljust(6, b"x"), "image/jpeg")

    monkeypatch.setattr(tc, "_download_bytes_with_token", _slow_fetch)

    # 1. Concurrency cap <= 2 across 5 parallel distinct requests
    await asyncio.gather(*(tc.download_file_bytes(f"fid_{i}") for i in range(5)))
    assert max_in_flight <= 2
    assert fetch_calls == 5

    # 2. Byte-capped LRU eviction: max 10 bytes with 6-byte entries -> <= 1 entry kept
    # fid_4 is the most recent and fits (6 <= 10); fid_0 was evicted
    before = fetch_calls
    r_recent = await tc.download_file_bytes("fid_4")
    assert r_recent is not None
    assert fetch_calls == before  # served from LRU cache without hitting Telegram

    await tc.download_file_bytes("fid_0")
    assert fetch_calls == before + 1  # evicted earlier -> refetched
