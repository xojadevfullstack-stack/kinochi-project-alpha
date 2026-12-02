# Slice Report: 2026-12-01-poster-fail-closed-and-edge-inpaint

## What was done
1. Added strict fail-closed guards in [poster_localizer.py](file:///c:/Users/%D0%90%D0%B4%D0%BC%D0%B8%D0%BD%D0%B8%D1%81%D1%82%D1%80%D0%B0%D1%82%D0%BE%D1%80/Desktop/kino%20bot%20project/kinochi%20project/backend/app/infrastructure/external/poster_localizer.py): `analyze_poster_style` now sets `"_vision_ok": False` when Gemini Vision returns `None` (`429`/timeout), causing `localize_poster_and_upload` to abort immediately (`return None`) instead of stamping `_DEFAULT_STYLE` over uncleaned titles; `_verify_rendered_poster_quality` and `_detect_residual_text_boxes` also fail closed (`False`/`None`) when a live Gemini key is configured, and untranslated English titles (`_looks_untranslated_english`) abort upload cleanly.
2. Improved `_inpaint_boxes` horizontal/vertical ROI padding (`max(18, 0.08*bw)`) and `(61,61)` multi-channel LAB morphology with median-border padding (`copyMakeBorder`) to catch overhanging serif tails (`Pan Volodiyovskiy`) and large edge-touching block letters (`Otalik`); lowered `_DEFAULT_BACKFILL_DAILY_LIMIT` in [posters.py](file:///c:/Users/%D0%90%D0%B4%D0%BC%D0%B8%D0%BD%D0%B8%D1%81%D1%82%D1%80%D0%B0%D1%82%D0%BE%D1%80/Desktop/kino%20bot%20project/kinochi%20project/backend/app/api/v1/posters.py) from `15` to `5`.
3. Repaired all `9` broken posters from the recent `AAIV*` batch (`M#817`, `M#845`, `M#849`, `M#864`, `M#875`, `M#879`, `M#887`, `M#895`, `M#897`) and uploaded `9/9` to PostgreSQL + all 3 Telegram destinations (`STORAGE_CHANNEL_ID`, media forum topic, `posterlar` topic `9998`), invalidating movie/search Redis caches.
4. Added 5 TDD regression tests and updated `STATE.md`, `docs/failures.md`, and `docs/learned.md`.

## Changed files
- `backend/app/infrastructure/external/poster_localizer.py` - Added `_vision_ok`, `_has_live_gemini_key`, fail-closed Vision/residual/translation aborts, and expanded median-padded `_inpaint_boxes`.
- `backend/app/api/v1/posters.py` - Lowered `_DEFAULT_BACKFILL_DAILY_LIMIT` from `15` to `5`.
- `backend/tests/test_poster_localizer.py` - Added 4 TDD tests covering fail-closed Vision, untranslated abort, and edge/overhang inpainting.
- `backend/tests/test_posters_storage.py` - Added TDD test asserting `_DEFAULT_BACKFILL_DAILY_LIMIT == 5`.
- `STATE.md`, `docs/failures.md`, `docs/learned.md` - Documented root cause, fix, and test verification.

## check output
```text
All checks passed!
i9d0e1f2a3b4 (head)
67 passed in 5.70s
116 passed in 7.25s
```

## Risks and unknowns
- Gemini Free Tier `500 RPD` (`gemini-3.5-flash-lite`) is currently in `429 RESOURCE_EXHAUSTED` (`retryDelay: ~17h45m`); while quota is exhausted, `localize_poster_and_upload` will safely return `None` and leave existing TMDb posters intact rather than producing double-text posters.
- `Movie #817` (*Garri Potter 7: Ajal tuhfasi 1*) in PostgreSQL still references `tmdb_id=12445` (*Deathly Hallows: Part 2*); its poster artwork was kept on that clean textless base rather than mutating DB metadata without explicit confirmation.

## Concept to explain to the user
- **Fail-Closed Vision Gate & Median-Border Inpainting** — Vision API (`429` kvota) ishlamay qolganda tizim eski matnni ko'rmay turib ustidan standart shrift bosmasdan darhol to'xtashi, va rasm chetiga taqalgan katta harflarni o'chirishda chekka piksellarni o'rta fon rangi bilan o'rab tozalash.

## Next step
- Commit and push changes to `origin feat/smm-autopilot` & `origin main`, and confirm whether `M#817`'s `tmdb_id` should be corrected from `12445` (*Part 2*) to `12444` (*Part 1*).
