# Slice Report: 2026-12-22-movie-runtime-default-and-gate-fix

## What was done
1. Diagnosed why manually added movies (`#1056`, `#1059`, `#1060`, and pending `#1063`) were rejected with `runtime_mismatch`: `admin-panel` defaulted new/edited movie forms to `duration_minutes = 120`, and `/api/v1/movies/{id}/link-video` passed `movie_model.runtime` to `final_check` even when `tmdb_id` was `None` (no authoritative TMDb duration).
2. Removed the dummy `120` default in `admin-panel/app/movies/page.tsx` and `admin-panel/components/MovieFormModal.tsx` via `normalizeOptionalDuration` (`admin-panel/lib/tmdbFormHelpers.mjs`), popped `duration_minutes` in `update_movie`, and restricted `runtime_mismatch` enforcement in `link_movie_video` (`backend/app/api/v1/movies.py`) to movies with a real `tmdb_id` (`c1df4e2`).
3. Diagnosed and fixed `bot/handlers/auto_index.py` (`2ae7ff2`): `_resolve_bot_username` and `message.reply` were inside the `/link-video` `try/except`, causing a transient Telegram TLS reset after successful DB linking (`#1056` at `18:27:45Z`) to emit a false `"videoni ulashda xatolik yuz berdi"` message. Isolated confirmation replies into `_send_indexed_reply` with 1 retry in both `process_movie_message` and `process_series_batch`.
4. Reconciled and enriched pending/missing `Downloads` movies (`#1056 Wardriver` merged from orphan `#1049`, `#1059 Agent va Irbis`, `#1062 King of Painting`, `#1063 Mutiny`, created `#1065 To'ydagi ov` `TMDB 1688177` & `#1066 Tuzoqda` `TMDB 1472940`, cleared dummy `runtime=120` on `#1057/#1058/#1060`) and auto-indexed completed files in `Manba Yangi`.

## Changed files
- `backend/app/api/v1/movies.py` - Pop `duration_minutes` in `update_movie`; enforce `runtime` in `link_movie_video` only when `tmdb_id` is set.
- `backend/tests/test_gate_auto_index_item5.py` - Added RED->GREEN `test_link_movie_video_skips_runtime_check_without_tmdb_id`.
- `admin-panel/lib/tmdbFormHelpers.mjs`, `admin-panel/app/movies/page.tsx`, `admin-panel/components/MovieFormModal.tsx`, `admin-panel/tests/tmdbFormHelpers.test.mjs` - Replaced dummy `120` runtime default with `normalizeOptionalDuration` (`null` when empty) and added unit tests.
- `bot/handlers/auto_index.py`, `bot/tests/test_auto_index_fixes.py` - Added `_send_indexed_reply` and isolated confirmation replies from `/link-video` error alerts (`test_process_movie_message_reply_failure_does_not_emit_link_error`).
- `STATE.md`, `docs/learned.md`, `reports/2026-12-22-movie-runtime-default-and-gate-fix.md` - Session tracking and slice documentation.

## check output
```text
pytest backend/tests/test_gate_auto_index_item5.py backend/tests/test_admin_replace_video.py backend/tests/test_no_overwrites_item4.py: 22 passed in 3.88s
node --test admin-panel/tests/tmdbFormHelpers.test.mjs (all 6 files): pass (6/6 in tmdbFormHelpers.test.mjs)
npx --prefix admin-panel tsc --noEmit: 0
pytest bot/tests/: 144 passed in 13.79s
ruff check backend/app/api/v1/movies.py backend/tests/test_gate_auto_index_item5.py bot/handlers/auto_index.py bot/tests/test_auto_index_fixes.py --select F821,E9,F823: All checks passed!
```

## Risks and unknowns
- Pre-existing unrelated test failures observed when running `test_admission_gate_quality_guards.py` (`1 failed`: `test_final_check_runtime_tolerance_10_percent`) and `test_movie_service.py` (`2 failed` mock signature assertions) were left untouched.
- `#1051 Tuzoq` (`tmdb_id=1083968` *Locked* 2025, `95m`) remains `pending` because `Tuzoqda_720.mp4` (`80.6m`) belongs to French *Prisonnière* (`#1066`, `TMDB 1472940`); Chrome `.crdownload` files (`#1057 Yo'qolgan vaqtni izlab`, `#1058 Soxta pullar ustasi`) remain paused at ~1.2–1.4 GB.

## Concept to explain to the user
- **Sentinel Default Elimination & Post-Commit Reply Isolation**: Formada noma'lum maydon uchun soxta `120` qiymat yuborish o'rniga `null` saqlash hamda bazaga muvaffaqiyatli yozilgandan keyingi Telegram tasdiq xatini DB xato tutqichidan ajratib qo'yish.
- **Analogy:** Shifokor bo'yi noma'lum odamning varaqasiga sukut bo'yicha `175 sm` yozib qo'ymaydi (aks holda darvoza uni boshqa odam deb qaytarib yuboradi), kassa cheki berilgandan keyin esa printer qog'ozi tiqilib qolsa "to'lov o'tmadi" deb xato yozmaydi.

## Next step
- Wait for `#1065 To'ydagi ov` upload completion & auto-index verification, push session docs, and let user resume the 2 remaining Chrome downloads (`#1057`, `#1058`).
