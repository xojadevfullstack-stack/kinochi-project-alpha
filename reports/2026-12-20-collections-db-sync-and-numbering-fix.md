# Slice Report: 2026-12-20-collections-db-sync-and-numbering-fix

## What was done
1. Fixed `resolveCollectionMode` (`admin-panel/lib/collectionHelpers.mjs`) and backend `normalize_collection_category` usage in `collections.py` so `franchise` with `is_franchise=True` stays in `Franshizalar` instead of leaking into `Xronologiyalar`.
2. Fixed collision/gap numbering bugs in `update_collection_item` (`backend/app/api/v1/collections.py` now resequences `1..N`), added `🔢 1..N` + internal item search (`filterCollectionItemsByQuery`) in `CollectionItemsModal.tsx`, aligned `Franshiza` labels across `collections/page.tsx` and `CollectionFormModal.tsx`, and set `CollectionTimelineView.tsx` to default `franchise`/`theme` collections to release order.
3. Cleaned live Postgres data (`mcu` -> `chronology` `1..30`, `harry-potter` -> `franchise` `1..8`, `winter-vibe` -> `theme` with 3 duplicate rows removed, zero collisions) and verified all automated checks.

## Changed files
- `admin-panel/lib/collectionHelpers.mjs` & `admin-panel/lib/collectionHelpers.d.ts` - Prioritized `franchise` over legacy `is_franchise` and added `filterCollectionItemsByQuery`.
- `admin-panel/tests/collectionHelpers.test.mjs` - Updated mode mapping test and added item filter tests.
- `admin-panel/components/CollectionFormModal.tsx`, `admin-panel/app/collections/page.tsx`, `admin-panel/components/CollectionItemsModal.tsx` - Aligned `Franshiza` labels, added internal item search and `1..N` renumber action.
- `backend/app/api/v1/collections.py` & `backend/tests/test_collections_admin_builder.py` - Normalized detail `category_type` and added collision-free item resequencing on inline order updates.
- `website/components/CollectionTimelineView.tsx` & `website/app/collections/[slug]/page.tsx` - Passed `categoryType` so franchises default to release order while chronologies default to story order.
- `STATE.md` - Saved the page builder idea to backlog and recorded verification results.

## check output
```text
node --test admin-panel/tests/collectionHelpers.test.mjs admin-panel/tests/tmdbFormHelpers.test.mjs admin-panel/tests/videoUploadHelpers.test.mjs -> 13 passed, 0 failed
npx --prefix admin-panel tsc --noEmit -p admin-panel/tsconfig.json -> exit 0
npm --prefix admin-panel run build -> Compiled successfully, Generating static pages (24/24), /collections 14.6 kB
npx --prefix website tsc --noEmit -p website/tsconfig.json -> exit 0
npm --prefix website run lint -> exit 0 (pre-existing warnings only)
pytest backend/tests/test_collections_admin_builder.py backend/tests/test_franchise_canon_mcu_dune_winter.py -> 6 passed
ruff check backend/app/api/v1/collections.py backend/tests/test_collections_admin_builder.py -> All checks passed!
alembic heads -> n4c5d6e7f8a9 (head)
pytest bot/tests/ -> 134 passed in 15.27s
COLLISIONS: [] | DELETED_WV_DUPLICATES: [176, 179, 180] | MCU_COUNT: 30
```

## Risks and unknowns
- Local code updates across `admin-panel/`, `backend/`, and `website/` are uncommitted in the working tree; Vercel/Render production still serves the older UI until committed, pushed, and deployed.

## Concept to explain to the user
- **Deterministik qayta raqamlash (Collision-free Resequencing):** Ro‘yxatdagi bitta elementning tartib raqami o‘zgartirilganda barcha qo‘shni elementlarni `1..N` ko‘rinishida qayta siljitish — bu javon kitoblaridan birini olib boshqa joyga qo‘yganda qolgan kitoblarni surib, bitta raqamda ikkita kitob turib qolishining oldini oladi.

## Next step
- Test locally or commit & push changes to deploy the new Admin Panel & Website updates to Render/Vercel.
