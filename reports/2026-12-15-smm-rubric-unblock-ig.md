# Slice Report: 2026-12-15-smm-rubric-unblock-ig

## What was done
1. Unblocked daily voiced rubrics (`tavsiya`, `bilasizmi`, `yangiliklar`, `kadr_ortida`) in `run_smm_worker_tick` (`scraper/smm_worker.py`) so Instagram receives daily rubric posts even when `generating` or `scheduled` (`107`) `scene` jobs are backed up in the queue (`+7/-5` worker diff <= 200).
2. Added RED -> GREEN regression test `test_run_smm_worker_tick_generates_prime_rubric_even_when_scene_generating_queued` in `backend/tests/test_smm_worker.py` covering both a queued `generating` scene and `>= daily_limit` yesterday buffered scenes while preserving infinite-loop protection when `day_created_cnt >= daily_limit`.
3. Updated `STATE.md`, `docs/learned.md`, and this report.

## Changed files
- `scraper/smm_worker.py` - Allow `auto_pick_catalog_movie(..., rubric_only=True)` during prime rubric hours (`<14` / `>=19`) when `day_created_cnt < daily_limit`, preempting queued `generating` `scene` jobs.
- `backend/tests/test_smm_worker.py` - Added `test_run_smm_worker_tick_generates_prime_rubric_even_when_scene_generating_queued`.
- `STATE.md`, `docs/learned.md`, `reports/2026-12-15-smm-rubric-unblock-ig.md` - State tracking and documentation.

## check output
```text
backend\.venv\Scripts\python.exe -m pytest backend\tests\test_smm_ad_banner_and_subtitle_sync.py backend\tests\test_smm_self_critic_and_audio.py backend\tests\test_smm_fast_scene_pipeline.py backend\tests\test_smm_pipeline_and_telegram_pub.py backend\tests\test_smm_bot_restore.py backend\tests\test_smm_tokens.py backend\tests\test_smm_rubric_engine.py backend\tests\test_smm_worker.py -q
-> 78 passed, 2 warnings in 28.07s (Note: test_smm_worker must run after test_smm_pipeline_and_telegram_pub because pre-existing test_smm_worker_imports_gracefully_when_cv2_missing pops scraper.smm_pipeline from sys.modules)

backend\.venv\Scripts\python.exe -m pytest bot\tests\ -q
-> 122 passed in 5.39s

backend\.venv\Scripts\python.exe -m ruff check scraper/smm_worker.py scraper/smm_scene_scorer.py scraper/smm_pipeline.py backend/tests/test_smm_worker.py backend/tests/test_smm_ad_banner_and_subtitle_sync.py
-> All checks passed!

Push-Location backend; .\.venv\Scripts\alembic.exe heads; Pop-Location
-> l2a3b4c5d6e7 (head)
```

## Risks and unknowns
- Render B (`kinochi-project-alpha-b0eu.onrender.com`) must be manually redeployed (`Manual Deploy -> Deploy latest commit`) and have `YOUTUBE_REFRESH_TOKEN` updated in its Environment Variables before YouTube uploads resume; the 8 already-exhausted YouTube jobs (`#164, #165, #168, #169, #9, #11, #19, #21`) still need `youtube.retries=0` reset once Render B token is confirmed live.

## Concept to explain to the user
- Prime-Slot Priority Preemption: navbatdagi `107` ta oddiy `scene` klip va `generating` dagi katalog filmlari sababli worker ovozli rubrikalarni (`Instagram` talab qiladigan formatni) umuman yaratmay qo'ygan edi; endi `11:00` va `21:00` rubrika oynalarida kunlik rubrika bo'sh bo'lsa, u oddiy `scene` navbatidan oldin yaratiladi.

## Next step
- Push `feat/smm-autopilot` and `main`, deploy Render B (`Manual Deploy`) with updated `YOUTUBE_REFRESH_TOKEN`, then reset `youtube.retries=0` on the 8 failed jobs (`#164..#21`).
