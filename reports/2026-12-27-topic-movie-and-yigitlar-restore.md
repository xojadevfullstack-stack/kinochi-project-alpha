# Slice Report: 2026-12-27-topic-movie-and-yigitlar-restore

## What was done
1. `verify_autopilot_media_vision` (`scraper/autopilot_vision_gate.py`) now extracts the video's Telegram thumbnail (`_extract_optional_thumb_b64`) before rejecting empty `frames=[]` caused by `moov` atom at EOF.
2. `_restore_one_topic_episode` (`scraper/telegram_channel_parser.py`) logs and continues fail-open on `vision_unavailable:` inside existing series topic restores while still rejecting genuine `Vision Mismatch` and cleaning storage; added `restore_movie_from_topic_with_client` + `restore:movie:<movie_id>` handler with `runtime_tolerance_percent=25` for topic movie recovery.
3. Verified TDD RED -> GREEN tests across backend and bot suites, updated `STATE.md`, and appended concept to `docs/learned.md`.

## Changed files
- `scraper/autopilot_vision_gate.py` - Reorder thumbnail extraction ahead of empty-frame failure so `frames_for_vision` falls back cleanly to `thumb_b64`.
- `scraper/telegram_channel_parser.py` - Fail-open on `vision_unavailable:` in `_restore_one_topic_episode`, add `restore_movie_from_topic_with_client`, and route `restore:movie:<id>` requests.
- `backend/tests/test_autopilot_rebuild.py` - Regression test for `moov`-at-EOF empty-frame thumbnail fallback.
- `backend/tests/test_telegram_channel_parser.py` - Regression tests for `restore_movie_from_topic_with_client` (`25%` cut-dub tolerance) and `_restore_one_topic_episode` (`vision_unavailable` vs `Vision Mismatch`).

## check output
```text
backend\.venv\Scripts\ruff.exe check scraper/autopilot_vision_gate.py scraper/telegram_channel_parser.py backend/tests/test_telegram_channel_parser.py
All checks passed!

backend\.venv\Scripts\python.exe -m pytest ... (5 suites): 87 passed in 52.99s
bot -> ..\backend\.venv\Scripts\python.exe -m pytest ... (2 suites): 14 passed in 7.88s
alembic heads: r8a9b0c1d2e3 (head)
```

## Risks and unknowns
- Render B (`process_donor_channel_requests`) still needs to drain the live queued items (`restore:series:1000`, `restore:series:1259`, and 4 `restore:movie:<id>` rows) after deploy to confirm Telegram-to-DB completion end-to-end.
- `test_autopilot_rebuild.py` has pre-existing top-of-file `E402`/`F401` ruff lint warnings untouched by this slice.

## Concept to explain to the user
- Thumbnail-Assisted Vision Fallback + Trusted-Topic Fail-Open: `moov` oxirda bo'lgan katta MP4 larda muqova rasmi (`thumb_b64`) zaxira kadr vazifasini bajaradi, tasdiqlangan serial topic'ini tiklashda esa faqat texnik kadr yetishmasligi jarayonni to'xtatmaydi.

## Next step
- Push commit to `main`, wait for Render B `/health`, recreate the 4 deleted movie rows (`Hobbit`, `Himoyachilar`, `Thor`, `Taksi 5`), queue `restore:movie:<id>` + reset `restore:series:1000`, and verify live DB restoration.
