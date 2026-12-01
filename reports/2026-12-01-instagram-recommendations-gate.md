# Slice Report: 2026-12-01-instagram-recommendations-gate

## What was done
1. Updated `sanitize_caption_for_platform` in `scraper/smm_policy_gate.py` to strip engagement-bait comment prompts (e.g., `"Izohga '+' qoldiring"`) for Instagram, Facebook, TikTok, and YouTube while keeping them on Telegram.
2. Extended Gemini Vision frame inspection (`check_frames_for_ads_or_nsfw`, `parse_scene_vision_response`, `select_best_scene_start`) and rubric frame verification (`create_rubric_smm_clip`) with `ig_recommendable` covering suicide/self-harm, physical fights/shootings, provocative/revealing clothing, and alcohol/tobacco/vape/drugs/weapons.
3. Enforced Instagram Recommendation filtering inside `check_publish_gate`, `MultiPlatformDispatcher.publish_all`, and `smm_worker.py` (`scene` clips and `ig_recommendable=False` items are recorded as `skipped` on Instagram without triggering admin failure alerts, allowing voiced Rubrics through).

## Changed files
- `scraper/smm_policy_gate.py` - Stripped engagement bait for external platforms; gated Instagram against `clip_mode="scene"` and `ig_recommendable=False`.
- `scraper/smm_scene_scorer.py` - Added `ig_recommendable` prompt criteria and JSON parsing/propagation.
- `scraper/smm_pipeline.py` - Returned `ig_recommendable` in `create_smart_smm_clip` metadata.
- `scraper/smm_rubric_engine.py` - Returned `ig_recommendable` from `_verify_rubric_frame_safe` / `create_rubric_smm_clip`.
- `scraper/smm_publishers/dispatcher.py` - Passed `clip_mode` and `ig_recommendable` to `check_publish_gate`.
- `scraper/smm_worker.py` - Recorded `status="skipped"` (without admin alert flood) for Instagram policy skips and passed `clip_mode` to `publish_all`.
- `backend/tests/test_smm_policy_gate.py` - Added 4 TDD tests covering engagement bait stripping, Vision prompt/parser, publish gate, and dispatcher routing.

## check output
```text
ruff check & --select F821 (modified files) -> All checks passed!
alembic heads -> i9d0e1f2a3b4 (head)
pytest backend/tests/test_smm_api.py -q -> 10 passed, 2 warnings in 5.09s
python -m pytest bot/tests/ -q -> 116 passed in 13.03s
pytest (6 SMM worker/policy/scorer/rubric/pipeline/publisher suites) -> 105 passed, 1 warning in 37.26s
```

## Risks and unknowns
- Existing Instagram profile flag (`"This content may not be original to you"`) will remain active on Instagram until past raw clips age out or `"Request review"` succeeds after a period of posting voiced Rubrics only.
- When Gemini Vision is unavailable/rate-limited (`429`), `ig_recommendable` defaults to `True`, though `clip_mode="scene"` is still deterministically skipped for Instagram.

## Concept to explain to the user
- **Two-Tier Compliance (`Community Standards` vs `Recommendation Eligibility`):** Umumiy platforma qoidasidan o'tgan oddiy jang/sigaretli sahna yoki ovozsiz `scene` klipi Instagram'ning tavsiyalar bo'limi (`Explore/Reels`) qoidasini buzmasligi uchun aynan Instagram darvozasida `skipped` qilinadi, Telegram va boshqa kanallarda esa chiqaveradi.

## Next step
- Commit & push to `origin/feat/smm-autopilot` and `origin/main`, let Render deploy, and post voiced Rubrics cleanly on Instagram before requesting a profile review in ~1–2 weeks.
