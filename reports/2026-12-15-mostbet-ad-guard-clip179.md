# Slice Report: 2026-12-15-mostbet-ad-guard-clip179

## What was done
1. Diagnosed clip `#179` (`job #305`, `MMFUXD Yalang'och to'pponcha`): frames `0s..5.5s` were clean movie dialogue followed by `5.5s..27.4s` full-screen Mostbet casino/betting ad; `gemini-3.1-flash-lite` mislabeled it as a corner watermark, `parse_scene_vision_response` inspected only `data[0]` on multi-frame JSON arrays and ignored gambling/promo keywords in `reason`, and `create_smart_smm_clip` kept and returned the rendered MP4 when the `evaluate_rendered_clip_quality` retry failed/rejected.
2. Reordered `check_frames_for_ads_or_nsfw` models (`gemini-flash-lite-latest` -> `gemini-3-flash-preview` -> ...), sent all `5` frames (`[:5]`), updated `parse_scene_vision_response` to aggregate multi-frame JSON arrays and detect non-negated gambling/betting terms in `reason`, expanded `evaluate_rendered_clip_quality` to `4` frames (`0.15, 0.40, 0.65, 0.88`) with an explicit `unsafe` flag, and forced `smm_pipeline.py` to delete `output_path` and raise `RuntimeError` if post-render safety fails without a clean replacement (`+160/-22` diff <= 200).
3. Cancelled live DB job `#305` (`clip_number=179`) to `status='failed'` (`clip_storage_message_id=None`) and updated `STATE.md` and `docs/learned.md`.

## Changed files
- `scraper/smm_scene_scorer.py` - Aggregate multi-frame Vision lists, prioritize `gemini-flash-lite-latest`, send 5/4 frames, flag non-negated gambling/promo reasons, expose `unsafe` from `evaluate_rendered_clip_quality`.
- `scraper/smm_pipeline.py` - Delete `output_path` and raise `RuntimeError` fail-closed when Self-Critic flags `unsafe` and retry fails or re-render remains unsafe.
- `backend/tests/test_smm_ad_banner_and_subtitle_sync.py` - Added RED->GREEN regression tests for 5-frame transfer, gambling reason detection, multi-frame JSON list aggregation, and fail-closed Self-Critic abort.
- `STATE.md`, `docs/learned.md`, `reports/2026-12-15-mostbet-ad-guard-clip179.md` - Session tracking and documentation updates.

## check output
```text
backend\.venv\Scripts\python.exe -m pytest backend\tests\test_smm_ad_banner_and_subtitle_sync.py backend\tests\test_smm_self_critic_and_audio.py backend\tests\test_smm_fast_scene_pipeline.py backend\tests\test_smm_pipeline_and_telegram_pub.py backend\tests\test_smm_worker.py -v
-> 65 passed, 1 warning in 14.58s

backend\.venv\Scripts\python.exe -m pytest bot\tests\ -q
-> 122 passed in 7.19s

backend\.venv\Scripts\python.exe -m ruff check scraper/smm_scene_scorer.py scraper/smm_pipeline.py backend/tests/test_smm_ad_banner_and_subtitle_sync.py
-> All checks passed!

Push-Location backend; .\.venv\Scripts\alembic.exe heads (via python -m alembic heads)
-> l2a3b4c5d6e7 (head)
```

## Risks and unknowns
- Render B (`kinochi-project-alpha-b0eu.onrender.com`) requires Manual Deploy -> Deploy latest commit once pushed so worker picks up these changes.
- Other already-rendered `scheduled` `scene` clips generated earlier (`#22..#304`) were checked with old Vision ordering; Render B will still publish those unless re-cut or re-checked.

## Concept to explain to the user
- Fail-Closed Self-Critic va Multi-Frame Ro'yxat Agregatsiyasi: agar AI ko'p kadrlik ro'yxatning `[0]` kadrini toza deb, `[1..4]` kadrlardagi Mostbet reklamasini ajratgan bo'lsa yoki yakuniy tekshiruv xavf topsa-yu qayta kesish o'xshamasa, tizim videoni saqlamasdan o'chirib to'xtatishi shart (huddi laboratoriyada zahar aniqlangan taom o'rniga toza taom topilmasa tarqatishni butunlay to'xtatishga o'xshaydi).

## Next step
- Slice 9: Fix `smm_worker.py` rubric priority starvation so Instagram receives daily voiced rubrics (`tavsiya`, `bilasizmi`, `yangiliklar`, `kadr_ortida`) even when `generating`/`scheduled` `scene` jobs are queued, and confirm/reset YouTube retry jobs after Render B `YOUTUBE_REFRESH_TOKEN` update.
