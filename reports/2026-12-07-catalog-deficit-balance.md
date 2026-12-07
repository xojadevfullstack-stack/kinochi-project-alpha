# Slice Report: 2026-12-07-catalog-deficit-balance

## What was done
1. Implemented **Deficit-Driven Auto-Balance (`DEFAULT_CATALOG_TARGET_SHARES`: `movie 35%`, `series 25%`, `dorama 15%`, `multfilm 15%`, `anime 10%`)** in `scraper/catalog_worker.py` via `compute_media_type_priority` (relative shortfall `(target - actual) / target`) and `_count_published_by_media_type` (aggregate `COUNT` across published `movies` & `series` with fail-open `{}` fallback).
2. Expanded `_refresh_forward_queues_if_empty` to concurrently fetch non-anime categories on `asilmedia` (`tarjima_kinolar`, `serial`, `multfilmlar_multiklar`) and `uzmovi` (`tarjima-kinolarri`, `serialar`, `drama`, `multfilmlari`) alongside `anitoob`, while keeping queue batching minimal; updated `_claim_forward_item` and `run_catalog_worker_tick` to prioritize underrepresented non-anime media types and refresh non-anime queues once (`allow_generic_fallback=False`) before falling back to `anime`.
3. Added 3 TDD unit tests in `backend/tests/test_catalog_worker.py` and verified pytest, `ruff check`, and `alembic heads`.

## Changed files
- `scraper/catalog_worker.py` - Added target share weights, relative deficit priority ordering, live DB published counts, multi-category feed bundle refresh, and non-anime-first forward claim priority.
- `backend/tests/test_catalog_worker.py` - Added 3 TDD unit tests covering deficit sorting, non-anime claim priority over `anitoob`, and category feed coverage.
- `STATE.md` - Logged slice completion and verification results.
- `docs/learned.md` - Added 2-line Uzbek explanation of Relative Deficit Auto-Balancing.

## check output
```text
backend\.venv\Scripts\python.exe -m pytest backend/tests/test_catalog_worker.py backend/tests/test_slice2_series_autopilot_guards.py backend/tests/test_catalog_anime_isolation.py -q -p no:cacheprovider
21 passed, 1 warning in 5.11s

ruff check scraper/catalog_worker.py backend/tests/test_catalog_worker.py -> All checks passed!
alembic heads -> l2a3b4c5d6e7 (head)
PYTHONPATH="$PWD;$PWD\bot" pytest bot/tests/ -q -p no:cacheprovider -> 122 passed in 6.90s
```

## Risks and unknowns
- Local Windows -> Supabase PgBouncer port (`WinError 64`) prevented querying live `ingest_items` queue counts directly; deficit priority behavior against live Render data will show on Render's next forward catalog tick logs.
- `uzmovi.net/drama` items whose card text lacks `dorama`/`koreys`/`xitoy` may still be tagged `series` by `site_parser.py` and picked up during the `series` deficit slot.

## Concept to explain to the user
- **Nisbiy Yetishmovchilik Muvozanati (Relative Deficit Auto-Balancing)** — har bir janr/tur uchun maqsadli ulush (`35/25/15/15/10%`) belgilab, ayni damda maqsadiga nisbatan eng ko'p orqada qolgan toifaga (`1 - amalda / maqsad`) birinchi navbat berish; bu qisqa tarkibda anime yuklashni butunlay o'chirmasdan bo'sh qolgan dorama/multfilm/serial/kino qatlamlarini to'ldiradi.

## Next step
- Push commit to `feat/smm-autopilot` and `main` for Render deployment and monitor next forward catalog tick logs.
