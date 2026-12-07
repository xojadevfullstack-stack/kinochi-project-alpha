# Slice Report: 2026-12-07-vision-gate-deep-seek

## What was done
1. Streamed `extract_frames_from_message` chunks directly to disk (`tmp_path`) with chunk-boundary-safe `moov` detection (eliminating `22 MB` RAM `bytearray` buffering) and pushed `candidate_seconds` to `[175, 145, 120, 95, 75, 65, ...]` so anime openings (`0..110s`) are bypassed cleanly; added explicit Uzbek/Russian/English printed episode-number OCR instructions (`'6 qism'`, `'Episode 6'`, etc.) and a `35s` total deadline (`20s` HTTP timeout) in `verify_content` to prevent `503` cascade hangs.
2. Added fail-open `_extract_optional_thumb_b64` (`<300 KB`, `6s` timeout) in `scraper/autopilot_vision_gate.py` so cover thumbnails showing explicit episode overlays (`"6 qism"`) are inspected in the same Gemini Vision call, and updated all `6` legacy `chunk_size_mb=15` call sites in `scraper/telethon_moderator_pipeline.py` to `chunk_size_mb=22`.
3. Added TDD regression test `test_video_verifier_seeks_past_opening_enforces_episode_ocr_and_caps_503_cascade` in `backend/tests/test_video_verifier.py` (verified RED -> GREEN).

## Changed files
- `scraper/video_verifier.py` - Disk-streamed chunk download, `[175, 145, 120, ...]` seek list, episode-label OCR prompt, `35s` deadline (`20s` timeout)
- `scraper/autopilot_vision_gate.py` - Fail-open `_extract_optional_thumb_b64` cover inspection alongside decoded video frames
- `scraper/telethon_moderator_pipeline.py` - Updated `6` call sites from `chunk_size_mb=15` to `chunk_size_mb=22`
- `backend/tests/test_video_verifier.py` - Regression test for `chunk_size_mb >= 20`, deep seek timestamps, thumbnail helper, episode OCR prompt, and `503` handling
- `STATE.md`, `docs/learned.md` - Updated state and learned concept

## check output
```text
pytest backend\tests\test_video_verifier.py backend\tests\test_autopilot_vision_gate.py backend\tests\test_quota_budget_and_vision_hardening.py backend\tests\test_slice8_vision_promo_guard.py backend\tests\test_slice10_universal_topic_guard.py backend\tests\test_anime_duplicate_topic_upload_guard.py backend\tests\test_series_duplicate_upload_guard.py -v
-> 41 passed, 4 warnings in 16.32s

ruff check & ruff check --select F821 -> All checks passed!
alembic heads -> l2a3b4c5d6e7 (head)
bot/tests/ -> 122 passed in 8.09s
```

## Risks and unknowns
- Higher bitrate `1080p` episodes (`>350 MB`) still cap `22 MB` around `~90–100s`; in those cases `extract_frames_from_message` safely skips unavailable deep timestamps and falls back to `[95, 75, 65, ...]` plus cover thumbnail without raising.
- Existing `2026-11-12` `1`-episode series in DB remain untouched until verified/re-queued separately.

## Concept to explain to the user
- **Disk-Streamed Deep Seek + Cover Thumbnail OCR + 35s Deadline**: Video qismini RAMga yig'masdan to'g'ridan-to'g'ri diskka yozib `2–3` daqiqadan kadr olish va Telegram cover thumbnail'idagi `"6 qism"` yozuvini birga o'qish xotirani (`512 MB`) portlatmaydi va `503` xatolarida osilib qolmaydi.

## Next step
- Commit & push Vision Gate slice (`scraper/*` + `test_video_verifier.py`), and inspect final `task-865` poster backfill summary.
