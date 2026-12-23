# Slice Report: 2026-12-23-strict-vision-and-restore-errors

## What was done
1. Tightened `verify_autopilot_media_vision` to reject any explicit non-inconclusive mismatch (`is_match=False` + concrete `detected_title` like `Supernatural`) regardless of `LOW` confidence, and added `strict_identity=True` enabled automatically on yearless short-title `pre_dup` series matches (such as `"Yigitlar"`).
2. Updated `restore_series_from_topic_with_client` and `process_donor_channel_requests` to record exact `last_error`, call `db.rollback()` on failures, trim memory after each episode, and stop after `max_forward` errors instead of hanging across all episodes.
3. Added 4 RED->GREEN unit tests in `backend/tests/test_telegram_channel_parser.py` and verified all parser tests, `ruff check`, and `alembic heads`.

## Changed files
- `scraper/autopilot_vision_gate.py` - Reject low-confidence concrete title mismatches and support `strict_identity=True`.
- `scraper/telegram_channel_parser.py` - Enable `require_strict_vision` on ambiguous yearless `pre_dup` series and surface `last_error` / rollback / error-cap in topic restore.
- `backend/tests/test_telegram_channel_parser.py` - Added 4 targeted unit tests for Vision gate and topic restore error handling.
- `STATE.md` - Recorded verification evidence.

## check output
```text
34 passed, 1 warning in 7.16s
All checks passed!
q7f8a9b0c1d2 (head)
```

## Risks and unknowns
- Render B root cause of why `restore:series:1000` failed episodes `2x4..3x2` is awaiting `last_error` capture after this deploy goes live.
- `strict_identity=True` only activates on single-word yearless `pre_dup` matches, keeping multi-word titles like `Gravity Falls` safe from false positives on dark intro frames.

## Concept to explain to the user
- Fail-closed strict identity & error surfacing: huddi pasport nazoratida "ism o'xshash lekin yili ko'rsatilmagan" yo'lovchini aniq surat tasdiqlamaguncha o'tkazmaslik va har bir rad etish sababini jurnalga yozib borish kabi.

## Next step
- Push commit to `origin/main`, let Render B run 1 tick of `donor_channels.id=3`, inspect exact `last_error` / restored counts on `Series #1000`, and verify clean state.
