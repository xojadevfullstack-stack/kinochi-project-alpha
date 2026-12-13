# Slice Report: Legacy Poster Bot Migration (`B` Variant) & `getFile` Retry

- **Date:** 2026-12-13
- **Goal:** Eliminate all `404` website poster failures after removing `LEGACY_BOT_TOKEN` and prevent transient single-request Telegram `404`s during concurrent browser loads.
- **Data & Storage Migration:**
  - Migrated `127` legacy Telegram poster `file_id`s from `@kinochi_mvp_bot` (`8865618534`) to `@MediaPlusOfficialBot` (`8982586767`) in `STORAGE_CHANNEL_ID` (`-1003762157591`), updating DB `movies.poster_url` and `series.poster_url` (`86` already valid, `127` migrated, `0` failed; `213/213` unique TG posters now owned by `@MediaPlusOfficialBot`).
  - Live Render A spot checks (`#925` and `#1057`) returned `200 OK` after cache/retry diagnosis.
- **Code Changes (`telegram_client.py` `+27/-14`):**
  - Added 1-retry guard in `_download_bytes_with_token` for transient `429`/`5xx` `getFile` responses and stale cached `file_path` eviction (`force_refresh=True` when `dl_url` fails).
  - Added `backend/tests/test_telegram_poster_retry.py`.
- **Verification:**
  - RED: `1 failed`; GREEN: `pytest backend/tests/test_telegram_poster_retry.py backend/tests/test_active_render_url.py backend/tests/test_run_service_roles.py` -> `13 passed in 2.83s`.
  - Bot tests: `bot/tests/` -> `122 passed in 7.48s`.
  - Lint & Alembic: `ruff check` -> `All checks passed!`; `alembic heads` -> `l2a3b4c5d6e7 (head)`.
- **Risks:**
  - Render A will automatically deploy this retry fix on `main` push; Render B (`Auto-Deploy: Off`) does not need rebuild for this HTTP proxy improvement.
