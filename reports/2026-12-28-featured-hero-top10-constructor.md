# Slice Report: 2026-12-28-featured-hero-top10-constructor

## What was done
1. Built unified `featured_slots` table (`v2e3f4a5b6c7`), smart 3-mode merge engine (`backend/app/core/curation.py`), and REST API (`GET /featured/resolved`, `GET /featured/media-search`, `PUT/DELETE /featured/{section}/{category}`), integrated directly into `/pages/home-bundle`.
2. Updated website `HeroCarousel` (up to 10 slides), `Top10PodiumSection` (respects server-resolved `itemsByCategory` order with client fallback), and `website/app/page.tsx`.
3. Built Admin Panel live WYSIWYG Constructor at `/featured` (`Vitrina & TOP 10`) mirroring the real website Hero Banner and Top 10 sections with drag-and-drop reordering, DB media picker drawer, touch `← / →` controls, `Ko'rish / Tahrirlash` preview mode, dirty tracking, and explicit `Saqlash` (`#E50914`, zero `amber-*`/`yellow-*`).

## Changed files
- `backend/app/infrastructure/db/models/featured_slot.py` - New `FeaturedSlotModel`
- `backend/alembic/versions/v2e3f4a5b6c7_add_featured_slots_table.py` - Migration branching from `u1d2e3f4a5b6`
- `backend/app/infrastructure/db/models/__init__.py` - Registered `FeaturedSlotModel`
- `backend/app/core/curation.py` - Smart auto/hybrid/manual merge engine + category isolation
- `backend/app/api/v1/featured.py` - Resolved view, DB media search, atomic batch PUT/DELETE
- `backend/app/api/v1/pages.py` - Included `featured` bundle inside `home-bundle`
- `backend/app/main.py` - Mounted `featured.router`
- `backend/tests/test_featured_curation.py` - Unit + API end-to-end tests
- `backend/tests/test_performance_slice5_prewarm_parallel.py` - Patched `resolve_featured_bundle` mock
- `website/components/home/HeroCarousel.tsx` - Increased max slide cap from 6 to 10
- `website/components/home/Top10PodiumSection.tsx` - Added `itemsByCategory` prop keeping exact curated order
- `website/app/page.tsx` - Wired `bundle.featured.hero.all` and `bundle.featured.top10`
- `admin-panel/lib/featuredHelpers.mjs` - Pure preview/drag/merge/dirty helpers mirroring backend 1:1
- `admin-panel/tests/featuredHelpers.test.mjs` - Unit tests for constructor helpers
- `admin-panel/components/featured/types.ts` - Shared TS interfaces
- `admin-panel/components/featured/LiveHeroConstructor.tsx` - Live Hero WYSIWYG constructor
- `admin-panel/components/featured/LiveTop10Constructor.tsx` - Live Top 10 WYSIWYG constructor
- `admin-panel/components/featured/MediaPickerDrawer.tsx` - Debounced DB search & drag picker
- `admin-panel/app/featured/page.tsx` - Main constructor page with sticky save bar
- `admin-panel/components/Sidebar.tsx` - Added `Vitrina & TOP 10` link
- `admin-panel/lib/operatorHelpers.mjs` - Added `/featured` to `SIMPLE_NAV_HREFS`

## check output
```text
backend pytest (test_featured_curation + test_performance_slice5_prewarm_parallel): 7 passed, 1 warning in 4.47s
ruff check (new backend files): All checks passed!
ruff check --select F821,E9,F823 (main.py, pages.py): All checks passed!
alembic heads: v2e3f4a5b6c7 (head)
admin-panel unit tests: 38 pass, 0 fail
admin-panel tsc --noEmit: exit 0
admin-panel next build: 26/26 (/featured 10.4 kB), exit 0
website unit tests: 56 pass, 0 fail
website tsc --noEmit: exit 0
website next build: 32/32, exit 0
```

## Risks and unknowns
- Production Postgres has not yet run `alembic upgrade head` -> `v2e3f4a5b6c7`. Note that `main.py` also runs `Base.metadata.create_all` on startup, which creates `featured_slots` automatically if Alembic isn't run first, though running Alembic keeps version history aligned.
- Three unrelated pre-existing backend string-assertion tests failed during `-k "home or page or featured"` (`test_actors_page_mobile_3_col_compact_grid`, `test_details_pages_pass_initial_credits_for_zero_skeleton_ssr`, `test_bottom_nav_and_navbar_route_to_subscriptions`). Not touched (out of scope).

## Concept to explain to the user
- **Hybrid Merge (Gibrid birlashtirish):** Kutubxonadagi javonni tasavvur qiling — 1, 2 va 3-joyga o'zingiz xohlagan kitoblarni qadab qo'yasiz, qolgan bo'sh 4–10-joylarni esa kutubxonachi takrorlanmas qilib eng mashhur kitoblar bilan avtomatik to'ldiradi.

## Next step
- Apply `alembic upgrade head` (`v2e3f4a5b6c7`) on production Postgres and verify `/featured` live after deploy.
