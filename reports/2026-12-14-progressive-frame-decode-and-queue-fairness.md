# Slice Report: 2026-12-14-progressive-frame-decode-and-queue-fairness

## What was done
1. Updated `scraper/video_verifier.py` (`_extract_doc_duration`, `_select_candidate_seconds`, `extract_frames_from_message`) so partial prefix decodes keep seeks within estimated downloaded seconds, apply a relaxed dark/smooth 3D-animation fallback (`min_brightness=8.0, min_laplacian_var=10.0`), and progressively extend download from `written_bytes` up to `24 MB` only when the initial prefix yields 0 frames.
2. Updated `backend/app/application/ingest_service.py` (`claim_next`) ordering to `(priority DESC, attempts ASC, id ASC)` so failed retries cannot starve sibling queued items.
3. Boosted live DB queue items `360200` (`Mune: Oy qo'riqchisi`, `priority=26`) and `360199` (`Leo`, `priority=25`) with `status='queued', attempts=0` so both re-enter vision/topic/website publication first.

## Changed files
- `scraper/video_verifier.py` - Bounded seek selection, relaxed animation fallback, progressive extension up to 24 MB
- `backend/app/application/ingest_service.py` - Added `attempts ASC` tie-breaker in `claim_next`
- `backend/tests/test_video_verifier_progressive_and_queue_fairness.py` - 3 TDD tests (RED -> GREEN)
- `STATE.md`, `docs/learned.md`, `reports/2026-12-14-progressive-frame-decode-and-queue-fairness.md` - Session tracking

## check output
```text
ruff check scraper/video_verifier.py backend/tests/test_video_verifier_progressive_and_queue_fairness.py -> All checks passed!
pytest backend\tests\test_video_verifier_progressive_and_queue_fairness.py backend\tests\test_video_verifier.py backend\tests\test_catalog_worker.py backend\tests\test_bot_first_catalog_cascade.py backend\tests\test_year_desc_default_sort.py backend\tests\test_filter_series_sort.py -v -> 29 passed, 1 warning in 4.82s
```

## Risks and unknowns
- If the opening 24 MB of a video still contains only black/corrupted frames, a future follow-up would be midpoint/tail chunk sampling.
- Pre-existing `test_autopilot_rebuild.py::test_pipeline_m1_m2_no_db_write_on_failed_upload_or_missing_s1e1` (`MagicMock` not awaitable) and unused imports in `ingest_service.py` remain untouched.
- Previous partial uploads of `Oy qo'riqchisi` (`1:18`) and `Kaltakesak Leo` (`1:40`) in `manba yangi (private)` from interrupted Render B deploys may remain as extra copies unless manually deleted in Telegram.

## Concept to explain to the user
- **Bounded Prefix Frame Extraction & `attempts ASC` Queue Fairness** — Partial MP4 da faqat yuklab olingan sekundlar ichidan kadr izlash, kerak bo‘lsa davomidan `24 MB` ga kengaytirish va navbatda kamroq urinilgan elementlarni oldinga chiqarish.

## Next step
- Push `feat/smm-autopilot` and fast-forward `main` to GitHub (`Render A`, `Vercel` auto-deploy + trigger `Render B` manual deploy for the updated `video_verifier` and `ingest_service`).
