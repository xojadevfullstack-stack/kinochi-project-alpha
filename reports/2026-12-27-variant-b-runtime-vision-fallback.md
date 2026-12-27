# Slice Report: 2026-12-27-variant-b-runtime-vision-fallback

## What was done
1. Implemented Variant B runtime gate: manual `POST /movies/{id}/link-video` uses `25%` tolerance (keeping `10%` trailer block for `<45m` videos on `>=70m` features), while donor/scraper flows classify `10%..30%` (`>=50m` and `>=65%` runtime) as `vision_fallback` requiring `strict_identity=True` Vision confirmation.
2. Added `monkeypatch` isolation for `settings.MOVIE_RUNTIME_TOLERANCE_PERCENT` in `test_gate_auto_index_item5.py` and verified RED->GREEN tests across backend and bot suites.
3. Re-queued `asilmedia` `runtime_mismatch` items in DB for retry under `f994f9b` TMDb scoring + Variant B, and updated `STATE.md` and `docs/learned.md`.

## Changed files
- `backend/app/api/v1/movies.py` - Allow 25% tolerance on manual `link-video` while guarding `<45m` trailers.
- `scraper/telegram_channel_parser.py` - Add `classify_movie_runtime_fit` and Vision fallback (`runtime_tolerance_percent=30`, `strict_identity=True`).
- `scraper/telethon_moderator_pipeline.py` - Reuse `classify_movie_runtime_fit` for single-movie `10%..30%` Vision fallback.
- `backend/tests/test_no_overwrites_item4.py`, `backend/tests/test_telegram_channel_parser.py`, `backend/tests/test_autopilot_rebuild.py`, `backend/tests/test_gate_auto_index_item5.py` - RED->GREEN tests and settings isolation.

## check output
```text
ruff check ... --select F821,E9,F823 -> All checks passed!
backend pytest (5 suites) -> 75 passed, 1 warning in 21.97s
bot pytest (test_auto_index_fixes, test_auto_index_kill_switch) -> 14 passed in 8.08s
```

## Risks and unknowns
- Render A & B must finish deploying before `#1051 Tuzoq` and the re-queued `asilmedia` items process under Variant B.
- If a 10%–30% cut file lacks a front `moov` atom, `vision_unavailable` will fail closed safely rather than admitting mismatched media.

## Concept to explain to the user
- Context-Aware Runtime Tolerance + Strict Vision Fallback explained with delivery-belt scanner analogy in `docs/learned.md`.

## Next step
- Re-link `#1051 Tuzoq` via live Render A `/movies/1051/link-video`, and monitor `s_1259` 4-fasl and re-queued `asilmedia` progress.
