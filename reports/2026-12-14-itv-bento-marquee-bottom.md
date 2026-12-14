# Slice Report: 2026-12-14-itv-bento-marquee-bottom

## What was done
1. Removed the `body.pure-minimal section:has(.animate-marquee-left) { display: none !important; }` rule in `website/app/globals.css` that suppressed the bottom homepage marquee on the live site.
2. Upgraded `website/components/home/MediaMarqueeSection.tsx` to an ITV-style 3-row Bento Mosaic infinite marquee (`buildBentoGroups` alternating `top-large` / `bottom-large` `col-span-2 row-span-2` blocks with two 3-tile vertical columns inside seamless duplicated `.animate-marquee-left` half-tracks) while preserving `18+` AdultPoster blur, `backdrop-blur-md` titles, `w-28` base sizing, and zero mock badges.
3. Moved `<MediaMarqueeSection items={allRecentItems} />` in `website/app/page.tsx` below all horizontal section carousels (`Kinolar`, `Seriallar`, `Anime`, `Doramalar`, `Multfilm`) directly above `OnboardingSpotlight`/Footer.
4. Added RED -> GREEN tests in `backend/tests/test_media_marquee_section.py` and verified all suites + production Next.js build.

## Changed files
- `website/app/globals.css` - Removed `pure-minimal` CSS rule hiding `.animate-marquee-left` sections
- `website/app/page.tsx` - Positioned `<MediaMarqueeSection />` at bottom of homepage before footer
- `website/components/home/MediaMarqueeSection.tsx` - Implemented 3-row ITV-style bento mosaic marquee layout
- `backend/tests/test_media_marquee_section.py` - Added placement, visibility, and bento grid contract tests
- `STATE.md`, `docs/learned.md`, `reports/2026-12-14-itv-bento-marquee-bottom.md` - Session protocol updates

## check output
```text
.\backend\.venv\Scripts\python.exe -m pytest backend\tests\test_media_marquee_section.py backend\tests\test_home_cards_and_marquee_boundaries.py backend\tests\test_marquee_card_text_and_badge_cleanup.py backend\tests\test_mobile_ux_optimizations.py backend\tests\test_continue_watching_section.py backend\tests\test_continue_watching_v2_and_hero_mobile.py backend\tests\test_fix_continue_watching_zero_id.py backend\tests\test_unified_card_template.py -v
# 21 passed, 1 warning in 0.92s

node --test website/tests/catalogIsolationHelpers.test.mjs website/tests/breadcrumbHelpers.test.mjs
# tests 14, pass 14, fail 0

.\website\node_modules\.bin\tsc.cmd -p website\tsconfig.json --noEmit
# Exit 0

npm --prefix website run lint
# Exit 0 (pre-existing warnings only, zero errors)

npm --prefix website run build
# Compiled successfully, 31/31 routes, Exit 0
```

## Risks and unknowns
- Low-end device or `prefers-reduced-motion` clients retain static marquee rendering via `globals.css` accessibility guards (`html.low-end-device` / `prefers-reduced-motion`).

## Concept to explain to the user
- **CSS Grid Bento Modules + Half-Track `-50%` Loop:** Ketma-ket 3 qatorli katta (`2x2`) va kichik (`1x1`) kartochkali bloklarni teng ikkita yarim-trekda takrorlab `-50%` siljitish ulanish chokisiz uzluksiz iTV mozaika oqimini beradi.
- **Analogy:** Konveyer lentasiga bir xil bezakli ikki poyezd vagonini ulab aylantirishga o'xshaydi — birinchi vagon chiqib ketayotganda ikkinchisi sezdirmasdan uning o'rnini egallaydi.

## Next step
- Merge `feat/smm-autopilot` (`030afbb`, `7ef82e4`, Slice 7) fast-forward into `main`, push to `origin/main` & `origin/feat/smm-autopilot`, and verify Render A/B & Vercel deployments.
