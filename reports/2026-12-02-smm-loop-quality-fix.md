# Slice Report: 2026-12-02-smm-loop-quality-fix

## What was done
1. Fixed the runaway `need_prime_rubric` infinite generation loop (`#83..#119` created overnight): capped `select_daily_slot_mode` to max `1` morning rubric (`hour < 14`), and strictly gated `run_smm_worker_tick` with `buffered < daily_limit and day_created_cnt < daily_limit`.
2. Tightened editorial & catalog quality gates: `pick_rubric_media` (`yangiliklar` included) now requires `imdb_rating >= 6.8` (or unrated `>= 2024`), and `auto_pick_catalog_movie` requires `imdb_rating >= 6.4`, blocking `1969–2000` low-IMDb filler (`4.7–6.3`).
3. Added working `gemini-3-flash-preview` model fallback across `smm_scene_finder.py`, `smm_scene_scorer.py`, `smm_pipeline.py`, and `smm_rubric_engine.py`, removed deprecated `404` models (`gemini-2.5-*`, `gemini-3.8-flash`, `gemini-3.5-flash`), and added zero-LLM heuristic SRT peak scoring (`find_heuristic_srt_peak`) so rate-limit spikes never degrade to blind `35%` random cuts when `.srt` subtitles exist.

## Changed files
- `scraper/smm_worker.py` - Enforced `buffered < daily_limit` and `day_created_cnt < daily_limit` in `run_smm_worker_tick`; tightened `quality_gate` to `imdb_rating >= 6.4`.
- `scraper/smm_rubric_planner.py` - Capped morning slot (`hour < 14`) to 1 rubric in `select_daily_slot_mode`; enforced `imdb_rating >= 6.8` across all rubrics in `pick_rubric_media`.
- `scraper/smm_scene_finder.py` - Added `iter_gemini_api_keys`, `find_heuristic_srt_peak`, and `gemini-3-flash-preview` to `_GEMINI_SCENE_MODELS`.
- `scraper/smm_scene_scorer.py`, `scraper/smm_pipeline.py`, `scraper/smm_rubric_engine.py` - Added `gemini-3-flash-preview` fallback and dropped deprecated `404` model names.
- `backend/tests/test_smm_worker.py`, `backend/tests/test_smm_rubric_planner.py`, `backend/tests/test_smm_pipeline_and_telegram_pub.py` - Added TDD tests covering loop cap, IMDb quality floor, heuristic SRT peak, and `gemini-3-flash-preview` audio fallback.
- `STATE.md`, `docs/learned.md` - Recorded fixes and verified results.

## check output
```text
ruff check -> All checks passed!
alembic heads -> i9d0e1f2a3b4 (head)
pytest tests/test_smm_worker.py tests/test_smm_policy_gate.py -q -> 45 passed in 7.50s
pytest tests/test_smm_rubric_planner.py tests/test_smm_pipeline_and_telegram_pub.py tests/test_smm_external_publishers.py tests/test_smm_clipper.py tests/test_smm_facts_clipper.py tests/test_smm_rubric_engine.py -q -> 76 passed in 13.01s
pytest tests/test_smm_scene_scorer.py -q -> 19 passed in 4.57s
pytest tests/test_smm_api.py -q -> 10 passed, 1 warning in 3.14s
```

## Risks and unknowns
- `gemini-flash-lite-*` free-tier RPD was exhausted (`429`) before this fix until PT midnight reset; `gemini-3-flash-preview` and TTS (`gemini-3.1-flash-tts-preview`, `gemini-3.8-flash-tts`) returned `200 OK` live.
- Render rollout (`origin/main`) must be active before re-enabling `auto_pick_from_catalog` after clearing `#83+` from `smm_clip_jobs`.

## Concept to explain to the user
- **Daily Created Cap + Heuristic SRT Peak:** Rubrika fallback bo'lganda cheksiz qayta urinishni kunlik yaratilgan joblar soni (`day_created_cnt < daily_limit`) bilan to'xtatish va Gemini `429` berganida `.srt` dagi emotsional/zich dialog cho'qqisidan foydalanish.

## Next step
- Clear overnight loop jobs `id >= 83` once Render finishes deploying `main`, re-enable `auto_pick_from_catalog=true`, and verify the next generated rubric + TOP series (`Mashaqqatlar sari` / `Taxtlar o'yini`) V2 clip.
