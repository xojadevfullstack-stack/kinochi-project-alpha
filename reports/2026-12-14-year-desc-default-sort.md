# Slice Report: 2026-12-14-year-desc-default-sort

## What was done
1. Added `build_catalog_order_by()` in `query_filters.py` (`COALESCE(NULLIF(release_year, 0), 0) DESC, updated_at/created_at DESC, id DESC` default & `sort="year"`, while keeping `sort="latest"`, `rating`, `popular`, `az`) and wired it across `movie_repo.py`, `series_repository.py`, `pages.py`, removing `SeriesService`'s 100-row Python re-sort override.
2. Updated website sorting (`sortCombinedCatalogItems`, `UnifiedFilterBar.tsx`, `SearchClientView.tsx`, `website/app/page.tsx`, `website/app/p/[slug]/page.tsx`) to put `"Yili (yangisidan eskisga)"` first by default (Variant B across catalog, dedicated sections, search, Hero, and home rows).
3. Added TDD tests (`test_year_desc_default_sort.py` and `catalogIsolationHelpers.test.mjs`), updated `test_filter_series_sort.py` to test both `sort=year` and `sort=latest`, and verified all gates.

## Changed files
- `backend/app/infrastructure/db/query_filters.py` - Added `build_catalog_order_by()`
- `backend/app/infrastructure/db/repositories/movie_repo.py` - Reused `build_catalog_order_by`
- `backend/app/infrastructure/db/repositories/series_repository.py` - Reused `build_catalog_order_by`
- `backend/app/application/series/series_service.py` - Delegated sorting directly to SQL repository
- `backend/app/api/v1/pages.py` - Ordered attached page movies/series via `build_catalog_order_by`
- `backend/app/api/v1/movies.py` & `series.py` - Updated `sort` Query description
- `website/lib/catalogIsolationHelpers.mjs` - Defaulted `sortCombinedCatalogItems` to `release_year DESC` while keeping `latest`
- `website/components/catalog/UnifiedFilterBar.tsx` - Added `"Yili (yangisidan eskisga)"` (`year`) and renamed `latest` to `"Oxirgi yuklanganlar"`
- `website/components/SearchClientView.tsx` - Added `"Yili (yangisidan eskisga)"` (`year`) option & comparator
- `website/app/page.tsx` & `website/app/p/[slug]/page.tsx` - Replaced duplicate sort blocks with `sortCombinedCatalogItems`
- `backend/tests/test_year_desc_default_sort.py`, `backend/tests/test_filter_series_sort.py`, `website/tests/catalogIsolationHelpers.test.mjs` - Test coverage

## check output
```text
pytest backend\tests\test_year_desc_default_sort.py test_filter_latest_sort.py test_filter_movies_sort_and_genre_slug.py test_filter_series_sort.py test_catalog_anime_isolation.py test_multilingual_titles_and_search.py -v
-> 13 passed, 2 warnings in 4.93s

node --test website\tests\catalogIsolationHelpers.test.mjs
-> tests 8, pass 8, fail 0

pytest bot\tests\ -q
-> 122 passed in 4.71s

npm --prefix website run lint -> 0 errors
npm --prefix website run build -> 31/31 routes built, exit 0
alembic heads -> l2a3b4c5d6e7 (head)
```

## Risks and unknowns
- Existing pre-existing `HTTPException` unused import warning in `series_service.py` and `include_adult` mock mismatch in `test_publish_status.py` / `test_public_routes_publish_status.py` remain untouched.
- Render A in-memory cache (`300s` TTL) will hold pre-deploy `movies`/`series` list responses until redeploy or TTL expiry.

## Concept to explain to the user
- **Null-Safe `release_year DESC` Ordering without Duplicated Sorters** — `COALESCE(NULLIF(release_year, 0), 0) DESC` yili yo'q (`NULL`/`0`) kartalarni tepaga chiqarmasdan hammani yili yangisidan eskisiga tartiblaydi.

## Next step
- Push & deploy to `feat/smm-autopilot` + `main` (`Render A` + `Vercel`) upon user confirmation.
