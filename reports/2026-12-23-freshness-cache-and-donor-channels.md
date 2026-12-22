# Slice Report: 2026-12-23-freshness-cache-and-donor-channels

## What was done
1. Saytdagi "1 marta update qilish" (SWR eskirgan kesh) muammosi `website/lib/api.ts`, `pages.py` (`_HOME_BUNDLE_FRESH_TTL=30` + `/internal/invalidate-cache`) va mutatsiya endpointlarida `cache:pages:*` tozalash orqali bartaraf etildi.
2. `Sidebar.tsx` da `/channels` nomi `"Majburiy Obuna"` ga tuzatildi va `/donor-channels` (`"Donor Kanallar"`) qo‘shildi; `admin-panel/app/donor-channels/page.tsx` sahifasi yozildi.
3. Universal `DonorChannelModel` (`p6e7f8a9b0c1`), `/api/v1/donor-channels` CRUD+probe+scan API, `scraper/telegram_channel_parser.py` va `catalog_worker.py` integratsiyasi TDD (`RED -> GREEN`) bilan qurildi.

## Changed files
- `website/lib/api.ts` - Default `cache: "no-store"` in `fetchApi`
- `backend/app/api/v1/pages.py`, `movies.py`, `series.py`, `audit.py`, `collections.py` - `cache:pages:*` invalidation & `30s` fresh TTL
- `backend/app/infrastructure/db/models/donor_channel.py`, `models/__init__.py`, `backend/alembic/versions/p6e7f8a9b0c1_add_donor_channels.py` - Donor channel schema & migration
- `backend/app/api/v1/donor_channels.py`, `backend/app/main.py` - CRUD, probe & scan endpoints
- `scraper/telegram_channel_parser.py`, `scraper/catalog_worker.py` - Universal forward-only parser & worker polling
- `admin-panel/components/Sidebar.tsx`, `admin-panel/app/donor-channels/page.tsx` - Navigation rename & Donor Kanallar UI
- `website/tests/freshnessCache.test.mjs`, `admin-panel/tests/sidebarLabels.test.mjs`, `backend/tests/test_home_freshness_cache.py`, `backend/tests/test_donor_channels_api.py`, `backend/tests/test_telegram_channel_parser.py` - Regression tests

## check output
```text
website/tests/*.test.mjs: 45 passed, 0 failed
admin-panel/tests/*.test.mjs: 27 passed, 0 failed
admin-panel tsc --noEmit: exit 0
website tsc --noEmit: exit 0
npm --prefix admin-panel run build: exit 0
npm --prefix website run lint: exit 0 (warnings only)
pytest (8 suites, 46 tests): 46 passed in 18.02s
pytest bot/tests/: 144 passed in 10.79s
ruff check --select F821,E9,F823: All checks passed!
alembic heads: p6e7f8a9b0c1 (head)
```

## Risks and unknowns
- Kanallar caption strukturasiz bo'lganda TMDb topilmasligi yoki `episode_number` ajralmasligi mumkin (bunday postlar xavfsiz `skipped` bo'ladi).
- Yangi invite link (`t.me/+...`) larni ketma-ket tekshirishda Telegram userbot akkauntiga `FloodWait` tushmasligi uchun limit saqlanishi kerak.

## Concept to explain to the user
- **Ikki qatlamli SWR keshini uzish (`no-store` + invalidatsiya) va Kursorli Forward-Only Parser:** Ham Vercel/Next.js (`revalidate: 60`), ham backend (`SWR`) eski nusxani berib turganda foydalanuvchi 1 marta refresh qilishga majbur bo'ladi; yangi `cache: "no-store"` + mutatsiyada `cache:pages:*` ni tozalash esa birinchi kirishdayoq yangi kontentni ko'rsatadi.

## Next step
- Foydalanuvchi lokal yoki Render/Vercel da sinovdan o'tkazgach, o'zgarishlarni `origin/main` ga push qilish.
