# Slice Report: 2026-12-07-admin-dashboard-media-breakdown

## What was done
1. Extracted `CATALOG_MEDIA_TARGETS`, `count_published_media_breakdown`, and `build_media_breakdown` into shared [query_filters.py](backend/app/infrastructure/db/query_filters.py), fixing an `AttributeError` on `SeriesModel` (which has no `.genres` column) and excluding plain `"drama"` from `DORAMA_KEYWORDS` (`("dorama", "korey", "xitoy")`) so regular drama series aren't miscounted as doramas. Reused this helper in `scraper/catalog_worker.py`.
2. Extended `GET /api/v1/statistics/dashboard` (`DashboardStatsResponse`) in `backend/app/api/v1/statistics.py` with `total_catalog` and 5-way `media_breakdown` (`key`, `label`, `count`, `share_pct`, `target_pct`).
3. Added a 5-card **"Katalog balansi (5 ta media turi)"** section to `admin-panel/app/page.tsx` displaying exact published count, live catalog `%`, target `%`, `#E50914` progress bar, and `Kamomad` / `Yetarli` status.

## Changed files
- `backend/app/infrastructure/db/query_filters.py` - Shared 5-type catalog breakdown SQL counter and percentage formatter.
- `scraper/catalog_worker.py` - Replaced local SQL count helper with `count_published_media_breakdown`.
- `backend/app/api/v1/statistics.py` - Added `MediaBreakdownItem`, `total_catalog`, and `media_breakdown` to `/statistics/dashboard`.
- `admin-panel/app/page.tsx` - Added 5-card catalog balance grid above the recent items table.
- `backend/tests/test_dashboard_media_breakdown.py` - Added SQLite ORM + FastAPI `/statistics/dashboard` TDD tests.
- `STATE.md` - Logged slice completion and verification gate status.

## check output
```text
backend\.venv\Scripts\python.exe -m pytest backend/tests/test_dashboard_media_breakdown.py backend/tests/test_catalog_worker.py backend/tests/test_slice2_series_autopilot_guards.py backend/tests/test_catalog_anime_isolation.py -q -p no:cacheprovider -> 23 passed, 1 warning in 23.02s
ruff check backend/app/infrastructure/db/query_filters.py backend/app/api/v1/statistics.py backend/tests/test_dashboard_media_breakdown.py scraper/catalog_worker.py -> All checks passed!
alembic heads -> l2a3b4c5d6e7 (head)
PYTHONPATH="$PWD;$PWD\bot" pytest bot/tests/ -q -p no:cacheprovider -> 122 passed in 23.81s
npm --prefix admin-panel run build -> Compiled successfully, 23/23 static pages generated (Exit 0)
```

## Risks and unknowns
- Local Windows -> Supabase PgBouncer connection issue (`WinError 64`) means live Render DB counts weren't verified locally; Render dashboard will show real live numbers after deploy.

## Concept to explain to the user
- **Yagona Haqiqat Manbai (Single Source of Truth in SQL Filtering)** — ham avtopilot balanseri, ham admin dashboard statistikasi bitta umumiy `count_published_media_breakdown` funksiyasidan foydalanadi, shuning uchun dashboarddagi foizlar va avtopilotning navbat qarorlari 100% mos keladi.

## Next step
- Open Admin Panel dashboard after Render deploy to monitor live 5-category counts and percentages.
