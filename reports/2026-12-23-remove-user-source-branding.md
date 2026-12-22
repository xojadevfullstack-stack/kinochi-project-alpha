# Slice Report: 2026-12-23-remove-user-source-branding

## What was done
1. Removed user-facing `"Manba"` lines (`UzMovi`, `AsilMedia`, `AniToob`, `Animeelar`, `custom_source_name`) from Telegram bot movie/series info cards while keeping internal DB/admin/scraper source metadata intact.
2. Removed `SourceBadge` component and its usages across website cards (`MovieCard.tsx`), detail pages (`movie/[code]/page.tsx`, `series/[id]/page.tsx`), and home slim-card mapper (`app/page.tsx`).
3. Added RED/GREEN regression tests (`bot/tests/test_no_user_source_branding.py`, `website/tests/noSourceBadge.test.mjs`), verified all checks, and updated `STATE.md` and `docs/learned.md`.

## Changed files
- `bot/utils/info_sender.py` - Removed `# Manba brendingi` blocks from `send_movie_info` and `send_series_info`
- `website/components/SourceBadge.tsx` - Deleted unused user-facing source badge component
- `website/components/catalog/MovieCard.tsx` - Removed `SourceBadge` import and poster overlay badge
- `website/app/movie/[code]/page.tsx` - Removed `SourceBadge` import and badge rendering
- `website/app/series/[id]/page.tsx` - Removed `SourceBadge` import and badge rendering
- `website/app/page.tsx` - Removed `source_type`, `custom_source_name`, `custom_source_logo` from `toSlimCardItem`
- `bot/tests/test_no_user_source_branding.py` - Regression tests ensuring bot captions omit source branding
- `website/tests/noSourceBadge.test.mjs` - Regression tests ensuring website cards/pages omit `SourceBadge`

## check output
```text
bot/tests/: 154 passed, 2 warnings in 16.76s
website/tests/*.test.mjs: 48 passed, 0 failed
backend/tests/test_code_and_source_branding_fixes.py: 3 passed, 1 warning in 0.59s
website tsc --noEmit: exit 0
npm --prefix website run lint: All checks passed! (warnings only, 0 errors)
npm --prefix website run build: 32/32 routes built, exit 0
ruff check --select F821,E9,F823 bot: All checks passed!
alembic heads: p6e7f8a9b0c1 (head)
```

## Risks and unknowns
- Public API endpoints (`/api/v1/movies`, `/api/v1/series`) still include `source_type` JSON fields for admin/internal consumers; users do not see them in the UI, though technical users inspecting raw API responses could still see `source_type`.
- `website/app/legal/[doc]/page.tsx` DMCA text still mentions `"ochiq axborot manbalaridan (TMDb, YouTube)"` (kept intentionally as legal attribution, not pirate-site branding).

## Concept to explain to the user
- **Presentation-Layer Decoupling (Taqdimot qatlamini ajratish):** DB va admin/scraper ichida texnik metadata (`source_type`) saqlanib, faqat foydalanuvchi ko'radigan bot va vebsayt UI qatlamidan olib tashlanadi. Analogy: Restoran oshxonasida mahsulot qutisida yetkazib beruvchi nomi qoladi, lekin mijoz stoliga qo'yiladigan taomdan begona ombor yorlig'i olib tashlanadi.

## Next step
- Push va Render/Vercel deploy dan so'ng `channel_digest_entries` dagi pending elementlar kanalga ketganini tasdiqlash.
