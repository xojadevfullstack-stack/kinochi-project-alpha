# Slice Report: 2026-12-28-curation-expansion-premieres-popular-quickpin

## What was done
1. Expanded `featured_slots` curation (`0` DB migrations) with `premieres` and `popular_search` sections plus `POST /api/v1/featured/quick-pin`, and integrated `popular_search` pins into `GET /api/v1/search/popular`.
2. Wired `bundle.featured.premieres.all` into the website Home `Premyeralar va yangiliklar` slider and wired section-specific `top10.<category>` (`hideTabs={true}`) onto `/movies`, `/series`, `/anime`, `/doramas`, and `/cartoons`.
3. Added `PREMYERALAR` and `OMMABOP QIDIRUV` live drag-and-drop blocks to Admin `/featured`, and added `Nashr qilish` / `Qoralama` bulk status buttons plus 1-click `Hero` / `TOP` quick-pin actions on Admin `/movies`.

## Changed files
- `backend/app/core/curation.py` - Added `premieres` and `popular_search` sections + `search_count`
- `backend/app/api/v1/featured.py` - Added `POST /featured/quick-pin` + `cache:search:popular:*` invalidation
- `backend/app/api/v1/search.py` - Smart-merged pinned `popular_search/all` slots into `/search/popular`
- `backend/tests/test_featured_extended.py` - End-to-end tests for premieres, popular_search, and quick-pin
- `website/components/home/Top10PodiumSection.tsx` - Added optional `title`, `subtitle`, `hideTabs`
- `website/app/page.tsx` - Wired `bundle.featured.premieres.all`
- `website/app/movies/page.tsx`, `series/page.tsx`, `anime/page.tsx`, `doramas/page.tsx`, `cartoons/page.tsx` - Wired section `top10.<category>`
- `admin-panel/app/movies/page.tsx` - Added Bulk `Nashr qilish` / `Qoralama` + 1-click `Hero` / `TOP` quick-pin
- `admin-panel/components/featured/types.ts`, `MediaPickerDrawer.tsx`, `LiveTop10Constructor.tsx`, `admin-panel/app/featured/page.tsx` - Added `PREMYERALAR` and `OMMABOP QIDIRUV` live blocks

## check output
```text
backend pytest (4 suites): 10 passed, 1 warning in 7.59s
ruff check: All checks passed!
admin-panel unit tests: 39 pass, 0 fail
admin-panel tsc --noEmit: exit 0
admin-panel next build: 26/26 (/featured 11.7 kB, /movies 11.1 kB), exit 0
website unit tests: 56 pass, 0 fail
website tsc --noEmit: exit 0
website next build: 32/32, exit 0
Cinematic Red scan: 0 amber-/yellow- matches
```

## Risks and unknowns
- `POST /api/v1/featured/quick-pin` currently replaces `position=1` in `/movies` row actions; if admins want to pin directly to `/series` rows too, the same 1-line button can be added to `admin-panel/app/series/page.tsx`.
- Bot `Bugungi TOP` sync, `To'plamlar` home row ordering, `Bosh sahifa bloklari tartibi`, and `Promo banner` remain clean follow-up slices requiring separate approval where DB schema changes are needed.

## Concept to explain to the user
- **Quick-Pin (Tezkor qadash):** Katta konstruktor sahifasiga o'tmasdan turib, ro'yxatdagi istalgan kinoning yonidagi bitta tugma bilan uni to'g'ridan-to'g'ri vitrina `#1` o'rniga chiqarish — dublikat bo'lsa o'zi eski joyidan ko'chiradi.

## Next step
- Verify `/featured` (4 blocks), `/movies` (`Hero` / `TOP` + Bulk `Nashr qilish`), and website section pages live after deploy.
