# Slice Report: 2026-12-16-fix-episode-translation-schema-drift

## What was done
1. Removed the accidentally added `part_number` column from `EpisodeTranslationModel` in `backend/app/infrastructure/db/models/translation.py` so live Postgres queries no longer fail with `column episode_translations.part_number does not exist`.
2. Added a column-presence regression test to `backend/tests/test_movie_multipart_translations.py` (`part_number` in `MovieTranslationModel.__table__.columns` and absent from `EpisodeTranslationModel.__table__.columns`) and verified RED -> GREEN.
3. Rescued and re-queued the 15 `uzmovi` `ingest_items` (including MCU `#479831 Shang-Chi` and `#479832 Abadiylar`) that failed solely with `db_transaction_failed:%part_number%` without touching the legitimate `asilmedia` Telegram flood wait (`1201 min` until `14:20:42 UTC`).

## Changed files
- `backend/app/infrastructure/db/models/translation.py` - Remove unintended `part_number` mapped column from `EpisodeTranslationModel`.
- `backend/tests/test_movie_multipart_translations.py` - Assert `part_number` exists only on `MovieTranslationModel`, not `EpisodeTranslationModel`.
- `STATE.md`, `docs/failures.md`, `docs/learned.md` - Record incident, next step, and check results.

## check output
```text
backend/.venv/Scripts/python.exe -m pytest backend/tests/test_movie_multipart_translations.py backend/tests/test_multipart_movie_pipeline.py backend/tests/test_admin_replace_video.py backend/tests/test_catalog_worker.py -v
-> 31 passed, 2 warnings in 8.06s
backend/.venv/Scripts/ruff.exe check backend/tests/test_movie_multipart_translations.py
-> All checks passed!
alembic heads (from backend/) -> m3b4c5d6e7f8 (head)
pytest bot/tests -q -> 132 passed in 9.61s
```

## Risks and unknowns
- Render A (`/api/v1/health` vs `/health` returning `404`) needs direct endpoint confirmation after auto-deploy; `#360297 Haqiqiy ta'lim` also has a pre-existing `Season with ID 1475 not found` issue (`updated_at 2026-12-16 05:03:06Z`), separate from `part_number`.
- `@asilmediabot` remains in cooldown until `2026-12-16 14:20:42 UTC` (`19:20:42` Tashkent) due to its `1201 min` flood wait, so `Dyuna 1/2`, `Muzyurak 1`, and `Uyda yolg'iz 1–3` wait until then.

## Concept to explain to the user
- **Schema Drift (ORM va Baza nomutanosibligi):** Kodagi ORM model (`EpisodeTranslationModel`) bazada yo'q ustunni so'rasa, mahalliy SQLite testlari o'tgani bilan jonli PostgreSQL transaksiya paytida qulab, barcha tayyorlangan (download + Vision + TMDb) mehnatni bekor qiladi.

## Next step
- Verify Render A & B health and confirm the rescued `15` `uzmovi` movies begin publishing after push without `ProgrammingError`.
