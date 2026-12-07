# Slice Report: 2026-12-07-poster-backfill-and-titles

## What was done
1. Fixed `_ENGLISH_STOP_RE` and `_looks_untranslated_english` in `backend/app/infrastructure/external/poster_localizer.py` so Uzbek words with apostrophes (`bo'l`, `ko'z`, `to`) are not misflagged as untranslated English, and added `prefer_textless: bool = False` to `localize_poster_and_upload` to prioritize TMDb textless + Pillow (`0` Cloudflare neurons) ahead of Cloudflare Flux in backfill mode.
2. Updated `backfill_one_unlocalized_poster` in `backend/app/api/v1/posters.py` with anime-first priority (keeping `published` ahead of `pending` test defaults), `POSTER_BACKFILL_MIN_INTERVAL_SEC` throttling, `POSTER_BACKFILL_PREFER_TEXTLESS` (`1` by default), and transient-`429` cooldown skip protection (`_COOLDOWNS == before_cd and not _COOLDOWNS`).
3. Audited all 15 user screenshots at `0` AI tokens via SQL/metadata and prepared the exact DB repair list (`ING #126241` Attack on Titan E18 cross-source fix, 8 Uzbek titles, 3+1 corrupted `tmdb_id`s, and 4 broken/English posters) awaiting user confirmation.

## Changed files
- `backend/app/infrastructure/external/poster_localizer.py` - Apostrophe-aware Uzbek vs English OCR ratio & `prefer_textless` option
- `backend/app/api/v1/posters.py` - Anime-first published priority, pacing interval, `prefer_textless`, and cooldown-safe skip guard
- `backend/tests/test_poster_backfill_pacing_and_uzbek_titles.py` - 3 TDD regression tests for apostrophes, textless-first priority, anime ordering, interval, and `429` skip guard
- `STATE.md`, `docs/learned.md` - Session tracking and concept entry updated

## check output
```text
backend\.venv\Scripts\python.exe -m pytest backend\tests\test_poster_backfill_pacing_and_uzbek_titles.py backend\tests\test_poster_localizer.py backend\tests\test_posters_storage.py backend\tests\test_smm_worker.py -v
-> 95 passed, 1 warning in 28.76s

backend\.venv\Scripts\python.exe -m ruff check backend\app\infrastructure\external\poster_localizer.py backend\app\api\v1\posters.py backend\tests\test_poster_backfill_pacing_and_uzbek_titles.py
-> All checks passed!

cd backend ; .venv\Scripts\alembic.exe heads
-> l2a3b4c5d6e7 (head)

$env:PYTHONPATH=".;bot"; backend\.venv\Scripts\python.exe -m pytest bot\tests\ -q
-> 121 passed in 8.71s
```

## Risks and unknowns
- `M#923` (*Askar*, 1993) and a few older series may lack clean textless art on TMDb, meaning only those specific edge cases would fall back to Cloudflare Flux or require manual poster override.
- Running an `8–10h` backfill on Render requires setting `POSTER_BACKFILL_DAILY_LIMIT=120` and `POSTER_BACKFILL_MIN_INTERVAL_SEC=300` (and keeping single Gemini key RPM safe); local execution or Render env update awaits Xoja's confirmation.
- For `S#1061` (corrupted `tmdb_id=136001` *The Charlotte Crosby Experience*, `topic_id=6503`, `1` episode), exact intended Uzbek title/TMDb ID still needs quick check/confirmation before editing.

## Concept to explain to the user
- **Apostrophe-Safe Lexical OCR Guard + Transient-Cooldown Pacing**: `/b` so'z chegarasi o'zbekcha apostrofli bo'g'inlarni chet so'z deb adashtirmasligi uchun `(?<![\w'])` chegarasi qo'yildi va `429` kvota pauzasi tufayli to'xtagan poster 7 kunlik qoraro'yxatga tushmasdan keyingisida davom etadigan qilindi.

## Next step
- Get Xoja's confirmation to commit/push this slice, apply the `0`-token SQL fixes (`ING #126241`, Uzbek titles, `tmdb_id` corrections, poster URL resets), and run the `8–10h` anime-first poster backfill.
