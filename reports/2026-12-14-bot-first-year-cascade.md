# Slice Report: Bot-First Year Cascade, Asilmedia Deep Scan & Soft-Cooldown

- **Date:** 2026-12-14
- **Goal:** Eliminate idle failure loops on `uzmovi.net`, unlock `asilmedia.org` pages `6..25`, enable `2026->2025->2024->2023` bot-first year cascade, and allow `anitoob` fallback when non-anime queues are empty/cooled down.
- **Changes (`+125/-43` across 2 source files):**
  - `scraper/catalog_worker.py`: Disabled `uzmovi.net` site scan by default (`UZMOVI_SITE_SCAN_ENABLED=0`), added rolling `_SCAN_PAGE_CURSOR` (`1..25`) and per-category `15`-item slices, upgraded `_sync_inline_year_step` to rotate `2026->2023` with `DuplicateChecker.refresh_cache()` and `_detect_inline_media_type()`, added `record_source_outcome()` (`4` failures -> `900s` soft-cooldown), and restored `anitoob` generic fallback after non-anime sources.
  - `scraper/telethon_moderator_pipeline.py`: Allowed `tg_inline://` items in `_fetch_uzmovie_video` to proceed directly to inline search without failing on `no_exact_code`, and switched `elif` keyword retry to sequential 2-word + longest-word inline fallbacks.
  - `backend/tests/test_bot_first_catalog_cascade.py` & `backend/tests/test_catalog_worker.py`: Added 4 new tests and aligned site-scan test flag.
- **Verification:**
  - RED: `4 failed`; GREEN: `26 passed in 3.46s` (`test_bot_first_catalog_cascade`, `test_catalog_worker`, `test_slice7_year_and_uzmovi_diag`, `test_k8s_resource_limits`).
  - Bot tests: `bot/tests/` -> `122 passed in 5.09s`.
  - Lint & Alembic: `ruff check` & `F821` -> `All checks passed!`; `alembic heads` -> `l2a3b4c5d6e7 (head)`.
- **Risks:**
  - Render B (`Auto-Deploy: Off`) requires 1 manual `Deploy latest commit` to pick up these changes.
