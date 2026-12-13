# Slice Report: 2026-12-14-top10-pre-year-sort-restore

## What was done
1. Extracted `dedupeCatalogItems()` into `website/lib/catalogIsolationHelpers.mjs` (+ `.d.ts`).
2. Updated `website/app/page.tsx` so `Top10PodiumSection` uses its pre-`68b7fc7` `sort=latest` pool (`top10Items`) while `HeroCarousel`, `Premyeralar va yangiliklar`, and `pagesData` keep `release_year DESC`.
3. Added TDD regression test in `website/tests/catalogIsolationHelpers.test.mjs` (RED -> GREEN).

## Changed files
- `website/lib/catalogIsolationHelpers.mjs` & `.d.ts` - Shared `dedupeCatalogItems`
- `website/app/page.tsx` - Separated `top10Items` (`sort=latest`) from `sortedRecentItems` (`release_year DESC`)
- `website/tests/catalogIsolationHelpers.test.mjs` - Verified `Top10PodiumSection` uses `top10Items` / `sort=latest`
- `STATE.md`, `reports/2026-12-14-top10-pre-year-sort-restore.md`

## check output
```text
node --test website\tests\catalogIsolationHelpers.test.mjs -> 9 passed, 0 failed
npm --prefix website run lint -> 0 errors
npm --prefix website run build -> 31/31 routes, exit 0
```

## Risks and unknowns
- Fetching an extra `sort=latest` set alongside `year` calls in `page.tsx` adds parallel API requests during SSR (`Promise.all`), mitigated by FastAPI's in-memory cache and parallel await.

## Concept to explain to the user
- **Isolated Section Query Pools** — Katalog va qahramon slaydlarini yil bo‘yicha qoldirib, reytingga asoslangan `TOP 10` bo‘limiga alohida `sort=latest` hovuzini berish.

## Next step
- Verify Vercel auto-deploy on `main` and check `Mune: Oy qo'riqchisi` (`#360200`) live completion.
