# Slice Report: 2026-12-16-minimal-winter-design

## What was done
1. Built `website/components/NewYearShowcase.tsx` with vector `ChristmasTreeSvg` (archa), `SnowmanSvg` (qorbola), `GiftBoxesSvg` (sovg'alar + `"Bayram muborak!"` burst), `HangingOrnaments` (o'yinchoqlar), and live countdown timer (`Kun : Soat : Daqiqa : Soniya`) on Home (`page.tsx`) and Sidebar (`Navbar.tsx` `compact`).
2. Compacted mobile (`< md` / `< sm`) geometry so desktop stays full-featured while mobile avoids crowding: 2-row compact `NewYearShowcase` (`Yangi yil 2027`, hidden subtitle/badge on `< sm`, `min-w-[38px]` countdown tiles, compact `"To'plamlar"` button, outer-only short hanging ornaments), 50% fewer mobile snowflakes (`hidden sm:block`) in `WinterAtmosphere` & `WinterHeroFrost`, and 6 micro-dots on `BottomNav`.
3. Expanded `website/tests/winterTheme.test.mjs` (`9/9` tests passing; `39/39` total website node tests passing).

## Changed files
- `website/components/NewYearShowcase.tsx` - Full & compact festive countdown banner with mobile-compact 2-row layout.
- `website/components/WinterAtmosphere.tsx` - Shared `SnowflakeGlyph`, `WinterMicroGarland`, `WinterHeroFrost`, and mobile-trimmed snowfall.
- `website/app/page.tsx`, `website/components/Navbar.tsx`, `website/components/BottomNav.tsx`, `website/components/SubheaderTabs.tsx`, `website/components/media/HeroTrailerBackdrop.tsx`, `website/components/home/HeroCarousel.tsx`, `website/components/Footer.tsx`, `website/app/layout.tsx`, `website/app/globals.css`.
- `website/tests/winterTheme.test.mjs` - 9 contract tests including mobile compactness rules.

## check output
```text
- node --test (website/tests/*.test.mjs): 39 passed, 0 failed
- npx tsc --noEmit (website): exit 0
- npm --prefix website run lint: WEB_LINT_EC=0
- npm --prefix website run build: 31/31 routes built, exit 0
- pytest bot/tests/: 129 passed in 14.85s
- alembic heads: l2a3b4c5d6e7 (head), ALEMBIC_EC=0
```

## Risks and unknowns
- Local backend (`127.0.0.1:8000`) is offline, so catalog sections and `/movie/[code]` pages show empty/404 in local preview until paired with the live backend.

## Concept to explain to the user
- **Mobile-First Density Scaling (Progressive Disclosure)**: Desktopda ko'ringan ikkilamchi matn, ortiqcha bezak va keng taymer kataklarini `< sm` ekranda `hidden sm:block` va ixcham grid bilan qisqartirish kichik telefon ekranini bo'g'masdan asosiy kontentga joy ochadi.

## Next step
- Wait for user review on `http://localhost:3099` and GitHub push approval.
