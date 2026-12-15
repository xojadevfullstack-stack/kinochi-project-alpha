# Slice Report: 2026-12-15-smm-rubric-pool-tier2-and-yt-retry

## What was done
1. Diagnosed why `pick_rubric_media` returned `None` across all 4 rubric modes at `19:15`/`01:05` Tashkent time: all `100` SFW published movies already had `scene` rows in `smm_clip_jobs` (leaving only `17` `is_18_plus=True` unused movies), completely starving Instagram voiced rubrics.
2. Added a Tier 2 fallback in `pick_rubric_media` (`scraper/smm_rubric_planner.py`) that selects high-rated SFW published movies which have never had a non-`scene` rubric (`clip_mode != 'scene'`) and have no active job (`generating`, `waiting_approval`, `scheduled`, `publishing`), unlocking `48` eligible SFW movies (`+30/-6` diff <= 200).
3. Verified `#22 Chernobil` (`Tn8i6gozbmo`) succeeded on YouTube at `21:00`, then reset `youtube.retries=0` and `updated_at=NOW()` on all `8` previously failed YouTube clips (`#169, #168, #165, #164, #21, #19, #11, #9`) plus `#168` Instagram retry (`#168` was missing on IG from Dec 13).

## Changed files
- `scraper/smm_rubric_planner.py` - Added Tier 2 fallback (`clip_mode != 'scene'` and non-active exclusion) in `pick_rubric_media`.
- `backend/tests/test_smm_rubric_planner.py` - Added `test_pick_rubric_media_falls_back_to_scene_only_movie_without_rubric`.
- `STATE.md`, `docs/learned.md`, `reports/2026-12-15-smm-rubric-pool-tier2-and-yt-retry.md` - Documentation and tracking updates.

## check output
```text
backend\.venv\Scripts\python.exe -m pytest backend\tests\test_smm_rubric_planner.py backend\tests\test_smm_rubric_sync_and_picker.py backend\tests\test_smm_rubric_engine.py -v
-> 22 passed, 1 warning in 10.96s

backend\.venv\Scripts\python.exe -m pytest bot\tests\ -q
-> 129 passed in 9.06s

backend\.venv\Scripts\python.exe -m ruff check scraper/smm_rubric_planner.py backend/tests/test_smm_rubric_planner.py
-> All checks passed!

Push-Location backend; .\.venv\Scripts\alembic.exe heads; Pop-Location
-> l2a3b4c5d6e7 (head)
```

## Risks and unknowns
- Render B (`kinochi-project-alpha-b0eu.onrender.com`) must be manually redeployed (`Manual Deploy -> Deploy latest commit`) so `pick_rubric_media` Tier 2 activates for daily Instagram rubrics (`11:00` and `21:00`). The 8 YouTube retries (`#169..#9`) run automatically even before Render B redeploy (~3 min per clip).

## Concept to explain to the user
- Ikki bosqichli rubrika tanlash (Tier 1 yangi filmlar -> Tier 2 faqat `scene` chiqqan, lekin hali ovozli rubrikasi qilinmagan `48` ta yuqori reytingli film) tufayli Instagram har kuni rubrikali kontent bilan ta'minlanadi.

## Next step
- Manual Deploy Render B so Slice 10 (`pick_rubric_media` Tier 2) goes live, and confirm in ~25 minutes that all 8 failed YouTube clips (`#169..#9`) turned `published`.
