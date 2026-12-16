# Slice Report: 2026-12-16-smart-catalog-turbo-mode

## What was done
1. Added `CATALOG_TURBO_MODE` (`auto` default, `on`/`off`) and `is_catalog_turbo_active()` in `scraper/catalog_worker.py` along with `DEFAULT_CATALOG_TURBO_INTERVAL_SEC = 60` (`next_tick_sleep_seconds` respects flood waits and tightens post-publish wait from `300s` to `60s` while ready non-anime queues remain uncooled and under `daily_limit`).
2. Updated `localize_media_poster_safe()` in `scraper/telethon_moderator_pipeline.py` to defer inline AI poster localization during active turbo mode (retaining verified TMDb poster URLs so `posters.py` backfill localizes them automatically when turbo reverts).
3. Updated `run_smm_worker_tick()` in `scraper/smm_worker.py` to pause heavy `FFmpeg` generation (`process_generating_job`), `auto_pick_catalog_movie`, and idle poster backfill during active turbo mode while continuing scheduled clip publishing (`process_publish_job`) and Telegram channel announcements (`flush_due_channel_announcements`).

## Changed files
- `scraper/catalog_worker.py` - Add `get_catalog_turbo_mode_setting`, `is_catalog_turbo_active`, shared cooldown session hydration, and `60s` turbo tick interval.
- `scraper/telethon_moderator_pipeline.py` - Skip inline poster AI localization while `is_catalog_turbo_active()` is true.
- `scraper/smm_worker.py` - Pause `FFmpeg` clip generation and idle poster backfill during active turbo while keeping `scheduled` publishing and announcements active.
- `backend/tests/test_catalog_turbo_mode.py` - Add 4 unit/regression tests covering auto-activation, auto-revert on cooldown/cap, `60s` sleep vs flood precedence, deferred poster AI, and SMM pause behavior.
- `STATE.md`, `docs/learned.md` - Update state and learning notes.

## check output
```text
backend/.venv/Scripts/python.exe -m pytest backend/tests/test_catalog_turbo_mode.py backend/tests/test_catalog_worker.py backend/tests/test_smm_worker.py backend/tests/test_movie_multipart_translations.py -v
-> 52 passed, 3 warnings in 37.15s
backend/.venv/Scripts/ruff.exe check backend/tests/test_catalog_turbo_mode.py scraper/catalog_worker.py scraper/smm_worker.py
-> All checks passed!
alembic heads (from backend/) -> m3b4c5d6e7f8 (head)
```

## Risks and unknowns
- Render B container deploys `CATALOG_TURBO_MODE=auto` automatically on commit push; if `CATALOG_TURBO_MODE=off` is desired manually later, set that env var on Render.
- `uzmovi` still lacks `25` older/curated MCU films and `Uyda yolg'iz 1-5` on `@UzmovieTV_Bot`, and `asilmedia` stays in legitimate flood cooldown until `19:20:42` Tashkent, after which Smart Turbo will accelerate `Dyuna 1/2` and `Uyda yolg'iz 1-3` automatically.

## Concept to explain to the user
- **Self-Reverting Smart Turbo (Avtomatik qaytuvchi tezkor rejim):** Katalogda tayyor kino bor paytda og'ir FFmpeg/AI poster ishlari avtomatik pauza olib yuklashni tezlatadi, navbat tugashi yoki flood kutishga o'tishi bilan hech qanday qo'lda sozlashsiz o'zi yana SMM va poster chizishni davom ettiradi.

## Next step
- Push changes to `origin/main`, confirm Render A/B stay healthy, and monitor rapid `uzmovi` + post-`19:20` `asilmedia` ingestion (`Dyuna`, `Uyda yolg'iz`, `Muzyurak`).
