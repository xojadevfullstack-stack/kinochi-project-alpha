# Slice Report: 2026-12-16-priority-focus-order-and-winter-vibe-fix

## What was done
1. Fixed `_claim_forward_item()` in `scraper/catalog_worker.py` so when `min_priority > 0` (`CATALOG_FOCUS_MIN_PRIORITY=60`), claiming ignores `media_order` deficit buckets and strictly picks highest `priority DESC` (`Dyuna 1 p=97`, `Uyda yolg'iz 1 p=96`, `Dyuna 2 p=96` first instead of `p=70` cartoons jumping ahead).
2. Fixed `KeyError: 'timeline_event_desc'` in `MovieRepositoryImpl.create()` (`backend/app/infrastructure/db/repositories/movie_repo.py:94`) via `canon_item.get("timeline_event_desc")`, and manually linked already-published `#975 Grinch` and `#976 Qutbli ekspress` into `collection_id = 17` (`winter-vibe`).
3. Added `is_canon_explicit_tmdb_match()` in `scraper/smart_enricher.py` so explicit canon `tmdb_id`s (`516729 Paddington Peruda`, `346648 Paddington 2`) are not discarded by low score when AI translation is unavailable, and re-queued `#363336` and `#479798`.

## Changed files
- `scraper/catalog_worker.py` - Claim strictly by `priority DESC` across non-anime sources when `min_priority > 0`.
- `backend/app/infrastructure/db/repositories/movie_repo.py` - Use `.get("timeline_event_desc")` for canon collections (`winter-vibe`).
- `scraper/smart_enricher.py` - Add `is_canon_explicit_tmdb_match` fallback for explicit canon TMDb IDs.
- `backend/tests/test_catalog_turbo_mode.py` - Add 3 RED->GREEN tests (`priority DESC`, `winter-vibe` linking, canon explicit TMDb match).
- `STATE.md` - Update next step and verification results.

## check output
```text
backend/.venv/Scripts/python.exe -m pytest backend/tests/test_catalog_turbo_mode.py backend/tests/test_catalog_worker.py backend/tests/test_smart_enricher_regression.py backend/tests/test_movie_multipart_translations.py -v
backend/.venv/Scripts/ruff.exe check backend/tests/test_catalog_turbo_mode.py scraper/catalog_worker.py backend/app/infrastructure/db/repositories/movie_repo.py
alembic heads -> m3b4c5d6e7f8 (head)
pytest bot/tests -q -> 132 passed
```

## Risks and unknowns
- `@asilmediabot` hit a `301`-minute Telegram flood wait at `18:30:04` Tashkent (`#361794 Muzlik davri 6`) and remains in legal cooldown until `23:31:04` Tashkent (`18:31:04 UTC`).
- `Muzyurak 1/2` (`#479791/#479792`) and `Muzlik davri 1..5` returned `"Bu kino topilmadi."` via `/start <id>` on `@asilmediabot` and `Paddington 1` (`#363337`) was rejected (`runtime_mismatch`).

## Concept to explain to the user
- **Strict Priority Bypass (Qat'iy ustuvorlik tartibi):** Fokus rejimida tizim multfilm/serial toifa muvozanatini emas, to‘g‘ridan-to‘g‘ri eng yuqori ball (`Dyuna 1: 97`, `Uyda yolg'iz 1: 96`) ni birinchi oladi.

## Next step
- Push to `origin/main` so Render B picks up the priority & `winter-vibe` fixes before `23:31:04` Tashkent (`Dyuna 1/2` and `Uyda yolg'iz 1-3` resume).
