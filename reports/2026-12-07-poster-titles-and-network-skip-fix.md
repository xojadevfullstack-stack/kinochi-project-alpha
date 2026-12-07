# Slice Report: 2026-12-07-poster-titles-and-network-skip-fix

## What was done
1. Fixed `_uzbek_vs_english_score` in `backend/app/infrastructure/external/poster_localizer.py` so English possessive/contraction apostrophes (`'s`, `'t`, `'re`, `'ll`, `'ve`, `'d`, `'m`) penalize English scores instead of adding `+1` Uzbek apostrophe points (preventing `"Dunyo oxiridagi haram (World's End Harem)"` from picking `"World's End Harem"`).
2. Added `record_network_error` / `get_network_error_seq` in `backend/app/core/gemini_keys.py`, wired into `tmdb_client.py` (skip empty `[]` textless caching when `data is None`), `poster_localizer.py`, and `posters.py` so transient TMDb/image network outages never mark candidates as 7-day `skip`.
3. Stopped local `PID 49332` (`run_paced_poster_backfill.py`), updated `8` legacy series titles in live PostgreSQL (`S#1092` -> `86: Sakson olti` with `poster_url=NULL` reset for Render re-localization, plus `S#1096`, `S#1095`, `S#1087`, `S#1081`, `S#1058`, `S#1039`, `S#1012`), and updated `STATE.md` and `docs/learned.md`.

## Changed files
- `backend/app/core/gemini_keys.py` - Monotonic transient network error sequence helper
- `backend/app/infrastructure/external/poster_localizer.py` - English apostrophe guard in `_uzbek_vs_english_score` and download network failure tracking
- `backend/app/infrastructure/external/tmdb_client.py` - Transient network error recording and `data is not None` cache guard
- `backend/app/api/v1/posters.py` - Avoid 7-day backfill skip on transient network errors
- `backend/tests/test_poster_backfill_pacing_and_uzbek_titles.py` - 2 TDD regression tests (`RED -> GREEN`)

## check output
```text
.\backend\.venv\Scripts\python.exe -m pytest backend\tests\test_poster_backfill_pacing_and_uzbek_titles.py backend\tests\test_poster_localizer.py backend\tests\test_posters_storage.py backend\tests\test_smm_worker.py backend\tests\test_quota_budget_and_vision_hardening.py -v
-> 104 passed, 1 warning in 18.92s

.\backend\.venv\Scripts\python.exe -m ruff check backend\app\core\gemini_keys.py backend\app\infrastructure\external\poster_localizer.py backend\app\infrastructure\external\tmdb_client.py backend\app\api\v1\posters.py backend\tests\test_poster_backfill_pacing_and_uzbek_titles.py
-> All checks passed!

$env:PYTHONPATH=".;bot"; .\backend\.venv\Scripts\python.exe -m pytest bot\tests\ -q
-> 121 passed in 6.92s

cd backend; .\.venv\Scripts\alembic.exe heads
-> l2a3b4c5d6e7 (head)
```

## Risks and unknowns
- Render env settings (`POSTER_BACKFILL_DAILY_LIMIT` and `POSTER_BACKFILL_MIN_INTERVAL_SEC`) cannot be directly read locally (`UNKNOWN`); Render's background `smm_worker` will re-localize `S#1092` (`tmdb_id=100565`, `poster_url=NULL`) according to its live backfill schedule/limit once deployed.
- Locally cached/in-process `skip` entries from `PID 49332` stopped when `PID 49332` was terminated, and Render's Redis skip keys only exist if Render itself hit failures.

## Concept to explain to the user
- **English Contraction Guard & Monotonic Network Error Sequence:** Qavsli ikki tilli nomlarda `'s` (`World's`) inglizcha qo'shimchasini o'zbekcha `o'/g'` apostrofi bilan adashtirmaslik hamda tarmoq uzilishi paytida poster nomzodini bir haftalik `skip` ro'yxatiga tiqib qo'ymaslik uchun monotonik xato hisoblagichidan foydalanildi.

## Next step
- Render deploy tugagach `S#1092` (*86: Sakson olti*) posterining o'zbekcha qayta yuklanishini va avvaldan tasdiq kutayotgan `#1054`/`#1065` topiklarini tartiblash hamda `SubscriptionMiddleware` + bot username moslash ishlarini tekshirish.
