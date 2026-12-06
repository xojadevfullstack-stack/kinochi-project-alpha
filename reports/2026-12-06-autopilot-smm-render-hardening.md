# Slice Report: 2026-12-06-autopilot-smm-render-hardening

## What was done
1. **Render 512MB RAM & SMM Stability (Slice 1):** Added `[1/2]`/`[2/2]` generation attempt stamping and automatic crash fail-out (`_fail_crashed_generating_jobs`), missed-slot same-day catch-up (`is_schedule_due`), Bot-API Telegram Storage MP4 restore when `tg_client` is `None`, partial-failed platform retries, local MP4 cleanup, single-thread FFmpeg (`-threads 1`) in rubric probing, low-RAM OpenCV frame caps + `gc.collect()`, and `get_render_media_lock()` serialization for poster localization and Vision frame extraction.
2. **Series/Anime Autopilot Guards (Slice 2):** Removed Pass-2 queue duplication in `run_single_series` (`ep_pass_queue`), enforced strict `S1:E1` & sequential episode gap fail-fast across `run_single_series`, `run_animeelar_anime`, and `run_anitoob_anime` (preventing Episode 2/3 from running when Episode 1 fails), strengthened `matches_episode` (`_has_episode_token`) + multi-season/space caption extraction (`_extract_anitoob_cap_ep`), added HTML year/genre fallback in `run_anitoob_anime`, and wired `localize_media_poster_safe("series", ...)` when new series upload Ep 1.
3. **Vision Gate, Synopsis & Translation Hardening (Slice 3):** Added spacing/alias/ANIME_TITLE_MAP reconciliation and `generic anime` labels in `autopilot_vision_gate.py`, fixed `clean_synopsis_text` so stray Cyrillic tokens are stripped without truncating trailing Uzbek prose, added `gemini-3-flash-preview`/`gemma-4` + sentence-chunked MyMemory fallback (`_chunk_text_for_mymemory`), enforced `trans_ok` + non-Cyrillic checks in `enrich_movie_smart`, and added runtime mismatch penalty (`target_duration_sec`) in `score_tmdb_candidate`.
4. **Preventive Guardrails & Documentation (Slice 4):** Added `scripts/audit_catalog_and_smm_health.py` (read-only diagnostic CLI with `--json`), 17 new TDD tests across Slices 1–4, updated `docs/failures.md`, `docs/learned.md`, and `STATE.md`, and generated the live Slice 5 cleanup confirmation list.

## Changed files
- `scraper/smm_worker.py` - Bounded retry stamping, stale crash fail-out, same-day catch-up, Telegram MP4 restore fallback, partial-failed retry
- `backend/app/api/v1/posters.py` - Serialize poster localization & backfill with `get_render_media_lock()`
- `scraper/smm_rubric_engine.py` - Single-thread `-threads 1` FFmpeg flag in `probe_jpg`
- `scraper/smm_scene_scorer.py` - Explicit `gc.collect()` and low-RAM candidate cap
- `scraper/telethon_moderator_pipeline.py` - `get_render_media_lock()` Vision lock, Pass-2 removal, `S1:E1`/gap sequential aborts, `_has_episode_token`, `_extract_anitoob_cap_ep`, `fetch_anitoob_metadata_async` fallback, series poster localization
- `scraper/autopilot_vision_gate.py` - Compact/alias/`ANIME_TITLE_MAP` title reconciliation and `generic anime` handling
- `scraper/smart_enricher.py` - Anime map aliases, non-truncating `clean_synopsis_text`, `trans_ok` Russian leak guard, `target_duration_sec` runtime penalty
- `backend/app/infrastructure/external/translator.py` - Added `gemini-3-flash-preview` / `gemma-4` fallbacks and sentence-chunked MyMemory translation
- `scripts/audit_catalog_and_smm_health.py` - Read-only catalog & SMM health audit tool
- `backend/tests/test_slice1_render_smm_stability.py` - 6 TDD tests for Slice 1
- `backend/tests/test_slice2_series_autopilot_guards.py` - 5 TDD tests for Slice 2
- `backend/tests/test_slice3_vision_and_translation.py` - 5 TDD tests for Slice 3
- `backend/tests/test_slice4_preventive_health_audit.py` - TDD test for Slice 4 health audit
- `docs/failures.md`, `docs/learned.md`, `STATE.md` - Updated failure rules, concepts, and slice status

## check output
```text
---AUDIT=0---
Kinochi Katalog & SMM Sog'liq Auditi (Read-Only):
- 1-qismsiz seriallar: 16
- Qism uzilishi bor mavsumlar: 37
- Kirillcha tavsiflar (serial/film): 5/1
- Lokalizatsiya qilinmagan posterlar (serial/film): 99/2
- Qotib qolgan SMM generating/scheduled: 0/0
- Qisman muvaffaqiyatsiz SMM postlar: 3

---RUFF=0---
All checks passed!

---ALEMBIC=0---
j0e1f2a3b4c5 (head)

---PYTEST_BE=0---
80 passed, 2 warnings in 18.54s
(Suites: test_slice1_render_smm_stability.py, test_slice2_series_autopilot_guards.py,
 test_slice3_vision_and_translation.py, test_slice4_preventive_health_audit.py,
 test_smm_worker.py, test_posters_storage.py, test_quota_budget_and_vision_hardening.py,
 test_anime_duplicate_topic_upload_guard.py, test_series_duplicate_upload_guard.py,
 test_anime_matching_fixes.py, test_video_verifier.py)

---BOT=0---
116 passed in 6.72s
```

## Risks and unknowns
- Pre-existing global lint debt remains in `backend/app` and `bot/` outside this slice's files (`ruff check` on our touched backend/scripts/test files passed `0` errors); `test_smm_api.py` passes standalone (`10/10`) but can see shared `test_shared.sqlite3` state if executed after `test_smm_worker.py:1022` in the same session.
- `test_uzmovi_bot_code_verified_defaults_false` fails when local environment sets `UZMOVI_BOT_CODE_VERIFIED=true`.
- Live PostgreSQL cleanup (Slice 5) and pushing fixes to Render remain pending explicit user confirmation.

## Concept to explain to the user
- **Bounded Poison-Pill Retry (`[1/2]` -> `failed`) + Ketma-ket S1:E1 Himoyasi:** Render konteyneri OOM sababli o'chsa, bitta muammoli SMM klip qayta-qayta boshlanib jadvalni bo'g'masligi uchun 2-urinishdan keyin `failed` ga o'tadi; serial yuklashda esa 1-qism yoki ketma-ket navbatdagi qism o'tmasa keyingi qismlarga sakramasdan jarayon to'xtatiladi.

## Next step
- Present the verified Slice 5 live DB cleanup candidates to the user and execute transactional cleanup + `git push` only after confirmation.
