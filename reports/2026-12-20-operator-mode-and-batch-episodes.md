# Slice Report: 2026-12-20-operator-mode-and-batch-episodes

## What was done
1. Added beginner-friendly Operator Mode (`Oddiy rejim / Pro rejim` in `Sidebar.tsx`, 4-button Mobile Bottom Quick-Nav in `AdminShell.tsx`, Guided Dashboard Quick-Launch strip in `admin-panel/app/page.tsx`, fixed non-rating `#F5C518` -> `primary-container`).
2. Simplified `MovieFormModal.tsx` and `SeriesFormModal.tsx` with `inferAutoTaxonomy` (auto-selecting categories & website page from TMDb language/genres) and a collapsible `Qo'shimcha sozlamalar` drawer; fixed `draft` -> `pending` status filter bug and added `?new=1` / `?status=pending` deep links in `movies/page.tsx` and `series/page.tsx`.
3. Added backend `POST /series/seasons/{season_id}/episodes/batch` (`backend/app/api/v1/series.py`) and upgraded `admin-panel/app/series/[seriesId]/seasons/[seasonId]/page.tsx` with `⚡ 1..N Tezkor qismlar` generator modal, single episode modal, delete confirmation modal, mobile cards, and zero `alert()`/`confirm()`.

## Changed files
- `admin-panel/lib/operatorHelpers.mjs`, `operatorHelpers.d.ts`, `tests/operatorHelpers.test.mjs` - Pure helpers & unit tests for mode filtering, TMDb auto-taxonomy, next-step hints, and batch episode numbering.
- `admin-panel/components/Sidebar.tsx`, `AdminShell.tsx`, `app/page.tsx`, `app/movies/page.tsx`, `app/series/page.tsx` - Operator navigation, mobile quick-nav, dashboard cards, deep links, and clickable missing-video buttons.
- `admin-panel/components/MovieFormModal.tsx`, `SeriesFormModal.tsx` - Collapsible advanced settings + automatic category/page inference.
- `admin-panel/app/series/[seriesId]/seasons/[seasonId]/page.tsx` - Modal-driven episodes UI with 1..N batch creation and mobile cards.
- `backend/app/api/v1/series.py`, `backend/tests/test_series_batch_episodes.py` - Batch episode creation endpoint & regression test.
- `STATE.md` - Updated verification results.

## check output
```text
node --test admin-panel/tests/*.test.mjs -> 17 passed, 0 failed
npx --prefix admin-panel tsc --noEmit -p admin-panel/tsconfig.json -> exit 0
npm --prefix admin-panel run build -> Compiled successfully, Generating static pages (24/24)
pytest backend/tests/test_series_batch_episodes.py backend/tests/test_collections_admin_builder.py backend/tests/test_franchise_canon_mcu_dune_winter.py backend/tests/test_admin_movie_upload_fixes.py backend/tests/test_movies_filter_and_poster_upload.py -> 11 passed
alembic heads -> n4c5d6e7f8a9 (head)
pytest bot/tests/ -> 134 passed in 14.73s
```

## Risks and unknowns
- `Oddiy rejim` is UI-level (stored in `localStorage`); if hard backend deletion protection (`uploader` role blocking `DELETE` & system routes) is desired later, Variant C can be added cleanly.
- All local updates still need to be committed and pushed to deploy to Vercel/Render.

## Concept to explain to the user
- **Progresiv ochish (Progressive Disclosure):** Eng ko‘p ishlatiladigan 3 ta qadamni ko‘z oldida qoldirib, kam ishlatiladigan texnik sozlamalarni alohida tugma ichiga yashirish — yangi haydovchi uchun avtomat mashinada murakkab muhandislik tugmalarini qopqoq ostida tutishga o‘xshaydi.

## Next step
- Run `admin-panel` locally (`http://localhost:3001`) for live testing or commit & push all verified changes to Vercel/Render.
