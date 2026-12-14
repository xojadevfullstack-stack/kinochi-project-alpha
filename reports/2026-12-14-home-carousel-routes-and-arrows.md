# Slice Report: 2026-12-14-home-carousel-routes-and-arrows

## What was done
1. Added `resolveDynamicPageHref(slug, title)` in `website/lib/catalogIsolationHelpers.mjs` and wired it across `website/app/page.tsx`, `website/components/catalog/CatalogTypeNav.tsx`, and `website/app/p/[slug]/page.tsx` (with query-preserving `redirect`) so `Anime`, `Doramalar`, `Multfilmlar`, `Kinolar`, and `Seriallar` carousels and legacy `/p/*` links always open the dedicated redesigned pages (`/anime`, `/doramas`, `/cartoons`, `/movies`, `/series`).
2. Created reusable `website/components/home/HomeCarouselRow.tsx` with circular `<` / `>` scroll navigation buttons matching `HomeCollectionsRow` (`To'plamlar`) and wired it into `Premyeralar va yangiliklar`, `Ko'rishni davom ettirish`, `Kinolar`, `Seriallar`, `Anime`, `Doramalar`, and `Multfilm`.
3. Added RED -> GREEN unit tests in `website/tests/catalogIsolationHelpers.test.mjs` and verified TypeScript, pytest contract suite, and `next build`.

## Changed files
- `website/lib/catalogIsolationHelpers.mjs` - Added `resolveDynamicPageHref(slug, title)` route mapper
- `website/components/home/HomeCarouselRow.tsx` - Shared horizontal carousel section with `<` / `>` navigation buttons
- `website/app/page.tsx` - Wired `resolveDynamicPageHref` and `HomeCarouselRow` across `Premyeralar va yangiliklar` and all section carousels
- `website/app/p/[slug]/page.tsx` - Added server-side query-preserving `redirect` for dedicated section slugs
- `website/components/catalog/CatalogTypeNav.tsx` - Replaced `/p/${page.slug}` with `resolveDynamicPageHref`
- `website/components/home/ContinueWatchingSection.tsx` - Wrapped carousel track in `HomeCarouselRow` with `<` / `>` controls
- `website/tests/catalogIsolationHelpers.test.mjs` - Added routing and carousel button tests

## check output
```text
node --test website/tests/catalogIsolationHelpers.test.mjs website/tests/breadcrumbHelpers.test.mjs
# tests 14, pass 14, fail 0

.\website\node_modules\.bin\tsc.cmd -p website\tsconfig.json --noEmit
# Exit 0

.\backend\.venv\Scripts\python.exe -m pytest backend\tests\test_continue_watching_section.py backend\tests\test_continue_watching_v2_and_hero_mobile.py backend\tests\test_fix_continue_watching_zero_id.py backend\tests\test_home_cards_and_marquee_boundaries.py backend\tests\test_mobile_ux_optimizations.py backend\tests\test_unified_card_template.py -v
# 16 passed, 1 warning in 0.83s

npm --prefix website run build
# Compiled successfully, 31/31 routes, Exit 0
```

## Risks and unknowns
- Items that belong only to `page_id=1` (`Anime`) without `category_id=2` appear in `/p/anime` (`98`) but not in `/anime` (`94`); existing `/anime` query scope is unchanged.

## Concept to explain to the user
- **Canonical Route Resolution (`resolveDynamicPageHref`) + Reusable Carousel Wrapper (`HomeCarouselRow`):** Har bir bo'lim uchun bitta canonical URL xaritasidan foydalanish bosh sahifa, menyu va eski `/p/*` havolalarini yagona dizaynga keltiradi.
- **Analogy:** Shaharning barcha ko'rsatkich taxtachalarida muzeyga ikkita har xil ko'cha o'rniga bitta to'g'ri asosiy eshik manzilini ko'rsatishga o'xshaydi.

## Next step
- Slice 7: Restore the bottom ITV-style 3-row bento marquee (`MediaMarqueeSection`) before the homepage footer and push to `main`.
