# Slice Report: Mini-K8s Resource Limits (Memory Watermark, Worker Lock & Poster LRU/Semaphore)

- **Date:** 2026-12-13
- **Goal:** Prevent 512 MB OOM crashes on Render B and concurrent Telegram poster stampedes on Render A.
- **Changes (`+130/-13` across 4 source files):**
  - `backend/app/core/quota_budget.py`: Added `trim_process_memory()`, `get_available_memory_mb()` (reading both `/proc/meminfo` and cgroup v2 `memory.max`/`memory.current`), and `ensure_render_memory_headroom(min_free_mb=110)`.
  - `scraper/catalog_worker.py`: Added pre-Telethon memory headroom admission guard (defers item back to `queued` on low RAM) and wrapped `pipeline.run_item(item)` in `get_render_media_lock()` + `finally: trim_process_memory()`.
  - `scraper/smm_worker.py`: Checked `ensure_render_memory_headroom()` inside `get_render_media_lock()` before FFmpeg generation and replaced plain `gc.collect()` with `trim_process_memory()`.
  - `backend/app/infrastructure/telegram/telegram_client.py`: Added `TG_POSTER_MAX_CONCURRENT=6` per-loop `asyncio.Semaphore` and a `24 MB` byte-capped `OrderedDict` LRU cache for Telegram poster downloads.
  - `backend/tests/test_k8s_resource_limits.py`: Added 4 unit tests.
- **Verification:**
  - RED: `4 failed`; GREEN: `53 passed in 11.68s` (`test_k8s_resource_limits`, `test_telegram_poster_retry`, `test_active_render_url`, `test_run_service_roles`, `test_quota_budget_and_vision_hardening`, `test_smm_worker`).
  - Bot tests: `bot/tests/` -> `122 passed in 6.09s`.
  - Lint & Alembic: `ruff check` -> `All checks passed!`; `alembic heads` -> `l2a3b4c5d6e7 (head)`.
- **Risks:**
  - Render B (`Auto-Deploy: Off`) requires one manual `Deploy latest commit` to activate the cgroup RAM guard and shared `get_render_media_lock()` in Catalog worker.
