# Slice Report: 2026-12-02-free-tier-quota-and-universal-vision-guard

## What was done
1. Implemented `backend/app/core/gemini_keys.py` and `backend/app/core/quota_budget.py` to support optional role-separated Gemini/TTS keys (`vision`, `tts`, `smm`, `poster`, `enrich`), single-key compatibility, `(key, model)` 429/503/404 cooldowns, Redis-backed free-tier daily quota budgets (Cloudflare `8000` neurons/day, Gemini Catalog `150`/day), and a shared `asyncio.Lock` (`get_render_media_lock`) preventing Render `512MB / 0.1 vCPU` FFmpeg/OpenCV contention.
2. Hardened `scraper/video_verifier.py` and `scraper/autopilot_vision_gate.py` with existing `gemma-4` / `gemini-3-flash-preview` fallbacks, episode/season mismatch rejection, and fail-closed `vision_unavailable` handling (`queued` instead of silent pass or false permanent rejection).
3. Unified filename/caption season+episode guards (`verify_season_episode_consistency` + `detect_filename_episode_anomaly`) across `run_single_series`, `run_anitoob_anime`, `run_animeelar_anime`, and movie Vision Gate in `scraper/telethon_moderator_pipeline.py`.

## Changed files
- `backend/app/core/gemini_keys.py` - Role-based Gemini/TTS key resolution, rotation, and `(key, model)` cooldowns
- `backend/app/core/quota_budget.py` - Daily free-tier quota budgeter and Render shared media `asyncio.Lock`
- `scraper/video_verifier.py` - Existing Gemma 4 / Flash fallback, non-thought JSON extraction, and episode/season prompt check
- `scraper/autopilot_vision_gate.py` - Episode/season mismatch gate, fail-closed `vision_unavailable`, and media lock
- `scraper/telethon_moderator_pipeline.py` - Universal episode/filename checks and `vision_unavailable -> queued` across all sources
- `scraper/smm_worker.py` - Shared `get_render_media_lock()` around FFmpeg render
- `backend/app/infrastructure/external/poster_localizer.py` - Poster key rotation and `cloudflare_neurons` daily budget check
- `backend/app/infrastructure/external/translator.py` - Enrich key rotation and cooldowns
- `scraper/smart_enricher.py`, `scraper/smm_scene_finder.py`, `scraper/smm_rubric_engine.py`, `scraper/smm_facts_clipper.py`, `scraper/smm_pipeline.py` - Key rotation and cooldowns
- `backend/tests/test_gemini_key_separation.py`, `backend/tests/test_quota_budget_and_vision_hardening.py` - TDD unit tests

## check output
```text
ruff check (modified files + F821 on telethon_moderator_pipeline.py): All checks passed!
alembic heads: j0e1f2a3b4c5 (head)
pytest (12 backend suites incl. new tests): 147 passed, 2 warnings in 27.48s
pytest (bot/tests/): 116 passed in 10.45s
```

## Risks and unknowns
- Existing `Bleach #1011` (`1..149`) rows already stored in DB before this patch still need a separate audit/cleanup.
- When all Gemini models hit daily RPD exhaustion on the single free key, new autopilot items will pause in `queued` instead of bypassing Vision.

## Concept to explain to the user
- **Kvota Byudjetori va Mutual Lock (Svetofor va Konveyer):** Render (`512 MB / 0.1 CPU`) va bepul API limitlari xuddi bitta tor ko'prik va kunlik suv bakiga o'xshaydi — svetofor (`get_render_media_lock`) og'ir FFmpeg va OpenCV ni navbat bilan o'tkazadi, hisoblagich (`quota_budget`) esa kunlik suvni (kvotani) oxirigacha yetadigan qilib taqsimlaydi.

## Next step
- Get user confirmation to deploy/push, and audit/clean `Bleach #1011` (`1..149`) in a dedicated slice.
