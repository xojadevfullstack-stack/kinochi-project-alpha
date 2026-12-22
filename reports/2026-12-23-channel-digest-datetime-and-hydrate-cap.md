# Slice Report: 2026-12-23-channel-digest-datetime-and-hydrate-cap

## What was done
1. Diagnosed why batched daily/4-hour Telegram channel digests (`channel_digest_entries`, 43 rows pending since 2026-12-20, 0 sent) never flushed while `channel_announcements` (`#38` at `2026-12-22 19:04:11 UTC`) continued working: `_sync_today_published_for_digest` compared naive `TIMESTAMP WITHOUT TIME ZONE` columns (`movies.updated_at`, `series.updated_at`) against tz-aware UTC `day_start`, triggering `asyncpg` client-side `DataError` (`can't subtract offset-naive and offset-aware datetimes`) before pending entries were queried or sent.
2. Fixed `_sync_today_published_for_digest` in `backend/app/core/channel_digest.py` to pass `day_start.replace(tzinfo=None)` for `MovieModel.updated_at` and `SeriesModel.updated_at` (keeping tz-aware `day_start` for `ChannelDigestEntryModel.created_at`), and added a per-flush `CHANNEL_DIGEST_HYDRATE_LIMIT` (`default=10`) budget on `_inspect_storage_video_meta` inside `flush_due_channel_digest` / `_hydrate_translation_meta` so large backlogs (21 movies + 278 episodes) do not flood Telegram Bot API (`429`).
3. Added RED->GREEN regression tests in `backend/tests/test_channel_digest.py`, verified against live PostgreSQL via rolled-back dry-run (`41` valid media formatted into `2` Telegram digest messages with `10` capped Storage inspections), and updated `STATE.md` and `docs/learned.md`.

## Changed files
- `backend/app/core/channel_digest.py` - Pass naive UTC boundary to `updated_at` queries and bound per-flush Storage metadata probing with `CHANNEL_DIGEST_HYDRATE_LIMIT`.
- `backend/tests/test_channel_digest.py` - Added `test_sync_today_published_for_digest_uses_naive_utc_for_movie_and_series_updated_at` and `test_flush_due_channel_digest_caps_storage_hydration_calls`.
- `STATE.md` - Recorded slice outcome, test evidence, and next deployment/backlog step.
- `docs/learned.md` - Documented `Asyncpg Naive/Aware Datetime Parity & Bounded Hydration Budget`.
- `reports/2026-12-23-channel-digest-datetime-and-hydrate-cap.md` - Slice report.

## check output
```text
$ backend\.venv\Scripts\python.exe -m pytest backend/tests/test_channel_digest.py backend/tests/test_channel_digest_schema.py backend/tests/test_channel_digest_wiring.py backend/tests/test_smm_worker.py backend/tests/test_topic_alerts_and_smm_routing.py -v
======================= 50 passed, 1 warning in 13.61s ========================

$ backend\.venv\Scripts\python.exe -m pytest bot/tests/
============================= 144 passed in 8.98s =============================

$ backend\.venv\Scripts\python.exe -m ruff check --select F821,E9,F823 backend/app/core/channel_digest.py backend/tests/test_channel_digest.py
All checks passed!

$ cd backend && .venv\Scripts\python.exe -m alembic heads
o5d6e7f8a9b0 (head)

Live Postgres Dry-Run (rollback, Telegram send mocked):
LIVE_PG_DRY_RUN_RES: 1 INSPECT_CALLS: 10 MSG_PARTS: 2 (PART_1: chars=2301, buttons=24; PART_2: chars=1308, buttons=17)
```

## Risks and unknowns
- Render B (`catalog` / `smm_worker`) must deploy the pushed commit before its periodic `run_channel_announcer_cycle` stops hitting the old `DataError` and flushes the `43` pending rows.
- Flushing `41` items splits into 2 Telegram messages; if Telegram `429` blocks the second part, chunk `1` (`24` entries) is recorded `sent` while chunk `2` (`17` entries) retries on the next cycle.

## Concept to explain to the user
- **Column-Matched UTC Naive Bound & Flush-Scoped Probe Budget:** PostgreSQL'da `TIMESTAMP WITHOUT TIME ZONE` ustunlariga `tzinfo=timezone.utc` li `datetime` berilganda `asyncpg` mijozda xato tashlaydi, shuning uchun ustun turiga mos `replace(tzinfo=None)` uzatiladi va bir flushdagi Storage API tekshiruvi `10` ta byudjet bilan cheklanadi — xuddi devor soatini GMT soatidan ayirmaslik va omborni ko'zdan kechirganda bir yurishda `300` ta qutining hammasini emas, faqat `10` tasini ochib ko'rish kabi.

## Next step
- Push changes to `origin/main`, confirm Render B/A deploy picks up the fix and delivers the `43` pending digest entries to `-1004330292996`, and then proceed with `#1057` / `#1058` uploads or `TMDb auto-collections` (Variant A).
