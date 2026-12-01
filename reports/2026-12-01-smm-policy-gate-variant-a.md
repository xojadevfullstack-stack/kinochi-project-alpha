# Slice Report: 2026-12-01-smm-policy-gate-variant-a

## What was done
1. Implemented **Variant A — SMM Compliance & Policy Gate** in `scraper/smm_policy_gate.py` (`is_media_smm_eligible`, `sanitize_caption_for_platform`, `check_publish_gate`) and wired it into catalog/rubric auto-pickers (`smm_worker.py`, `smm_rubric_planner.py`) and `MultiPlatformDispatcher.publish_all` (`dispatcher.py`).
2. Converted scene/rubric Vision safety from fail-open fallback to fail-closed rejection (`scene_rejected` + midpoint `0.50` retry in `smm_scene_scorer.py` & `smm_pipeline.py`; NSFW backdrop/frame guard & `<=52s` script rule in `smm_rubric_engine.py`).
3. Added 8 TDD tests in `backend/tests/test_smm_policy_gate.py` and updated `STATE.md` and `docs/learned.md`.

## Changed files
- `scraper/smm_policy_gate.py` - Created 18+/adult eligibility check, per-platform caption/URL/spam sanitizer, and technical/policy publish gate (including YouTube Shorts `<=59.5s` threshold).
- `scraper/smm_publishers/dispatcher.py` - Routed all platform dispatches through `sanitize_caption_for_platform` and `check_publish_gate`.
- `scraper/smm_worker.py` - Added `is_18_plus` SQL filter in `auto_pick_catalog_movie`, shared `_check_job_media_eligibility` in generate/publish jobs, and passed `duration_sec` to `publish_all`.
- `scraper/smm_rubric_planner.py` - Added `is_18_plus` SQL filter and `is_media_smm_eligible` check in `pick_rubric_media`.
- `scraper/smm_scene_scorer.py` - Added `is_nsfw_or_gore` tracking, anime blood/gore Vision prompt guard, `scene_rejected` fail-closed flag, and OpenCV corner watermark fallback whenever Vision returns no blur boxes.
- `scraper/smm_clipper.py` - Enhanced `copyright_shield=True` with continuous (zero jump-cut) `0.98*(PTS-STARTPTS)`, `crop=iw*0.94:ih*0.94`, and `eq` visual transform alongside `atempo=1.02`.
- `scraper/smm_pipeline.py` - Added midpoint retry on `scene_rejected` and `RuntimeError("SMM Policy Gate: ...")` when no clean window is found.
- `scraper/smm_rubric_engine.py` - Added `_verify_rubric_frame_safe` Vision check and script safety/length rule (`<=52s`).
- `backend/tests/test_smm_policy_gate.py` - Added 11 unit and async integration tests for Variant A + Slice 3.

## check output
```text
ruff check scraper/smm_policy_gate.py scraper/smm_worker.py scraper/smm_rubric_planner.py scraper/smm_rubric_engine.py scraper/smm_pipeline.py scraper/smm_scene_scorer.py scraper/smm_publishers/dispatcher.py backend/tests/test_smm_policy_gate.py
-> All checks passed!
ruff check --select F821 (...) -> All checks passed!
alembic heads -> i9d0e1f2a3b4 (head)
pytest (8 SMM test suites including test_smm_policy_gate.py) -> 102 passed, 1 warning in 44.69s
pytest backend/tests/test_smm_api.py -q -> 10 passed, 2 warnings in 5.10s
python -m pytest bot/tests/ -q -> 116 passed in 16.49s
```

## Risks and unknowns
- YouTube Content ID can still match raw studio movie scenes (`<=59.5s` avoids the automatic global block rule applied to 1-3 minute Shorts, but does not grant Fair Use immunity without substantial commentary/visual edits).
- When Gemini Vision API is rate-limited (`429`), `_verify_rubric_frame_safe` and `check_frames_for_ads_or_nsfw` still degrade gracefully (`vision_used=False`) to avoid halting the queue completely.

## Concept to explain to the user
- **Defense-in-Depth Policy Gate:** Har bir post 3 ta nazoratdan o'tadi: tanlov (`18+` kirmaydi), kadr (`Vision` NSFW/qimorni ushlaydi) va chiqish darvozasi (`YT <= 59.5s`, tarmoqqa xos matn/havola tozalash).

## Next step
- Agar foydalanuvchi tasdiqlasa, ushbu slice'ni commit va `origin` ga push qilish (hamda xohlasa `copyright_shield` ni vizual kuchaytiruvchi Variant B ga o'tish).
