# Slice Report: 2026-12-16-bot-website-speed-variant-a

## What was done
1. Added `_SelectiveGZipMiddleware` (`backend/app/main.py`) to compress JSON/text API responses >= 500 bytes while skipping binary image/video routes (`/api/v1/posters/tg/`, `/uploads/`, `/api/v1/stream/`, `*/video`), and added `CDN-Cache-Control` headers to Telegram poster proxy responses.
2. Sped up Telegram bot hot paths: parallelized user registration + channel fetch and multi-channel `get_chat_member` checks via `asyncio.gather` (`bot/middlewares/subscription_check.py`), skipped duplicate `POST /users/register` inside `cmd_start` (`bot/handlers/start.py`) when already cached by middleware, and added explicit `httpx.Limits` keep-alive pooling (`bot/services/api_client.py`).
3. Eliminated 20–30+ SSR fan-out calls on the website Home page by adding cached `GET /api/v1/pages/home-bundle` + cached `list_pages` (`backend/app/api/v1/pages.py`), sharing `fetch_active_collections` (`backend/app/api/v1/collections.py`), invalidating `cache:pages:*` inside `invalidate_media_cache` (`backend/app/core/cache.py`), removing the `/pages/` trailing-slash redirect in `website/app/layout.tsx`, and switching `website/app/page.tsx` + `website/lib/api.ts` to `/pages/home-bundle`.

## Changed files
- `backend/app/main.py` - Added `_SelectiveGZipMiddleware`.
- `backend/app/core/cache.py` - Added `cache:pages:*` invalidation in `invalidate_media_cache`.
- `backend/app/api/v1/collections.py` - Extracted shared `fetch_active_collections`.
- `backend/app/api/v1/pages.py` - Added caching to `list_pages` and created `GET /api/v1/pages/home-bundle`.
- `backend/app/api/v1/posters.py` - Added `CDN-Cache-Control` header on `/tg/{file_id}`.
- `bot/middlewares/subscription_check.py` - Added `is_user_registered_cached` and `asyncio.gather` parallel checks.
- `bot/handlers/start.py` - Skipped duplicate `register_user` when middleware already cached registration.
- `bot/services/api_client.py` - Configured `httpx.Limits(max_keepalive_connections=20, max_connections=50, keepalive_expiry=30.0)`.
- `website/app/layout.tsx` - Changed `fetchApi("/pages/")` to `fetchApi("/pages")`.
- `website/lib/api.ts` - Included `pages/home-bundle` in `appendIncludeAdultParam`.
- `website/app/page.tsx` - Replaced fan-out fetches with single `fetchApi("/pages/home-bundle")`.
- `website/tests/catalogIsolationHelpers.test.mjs` - Updated Top10 `sort=latest` contract check for `home-bundle`.
- `backend/tests/test_performance_slice1_gzip.py` - Added GZip & binary skip tests.
- `backend/tests/test_performance_slice2_home_bundle.py` - Added `/pages/home-bundle` cache, invalidation, and SSR contract tests.
- `bot/tests/test_bot_speed_slice1.py` - Added bot concurrency, deduplication, and pooling tests.

## check output
```text
- `make` is not installed on Windows; ran all equivalent gate commands directly:
- Backend pytest (performance + website/catalog suites): 24 passed, 3 warnings in 12.42s
- Bot pytest (`bot/tests/`): 125 passed in 8.78s
- Alembic (`alembic heads`): l2a3b4c5d6e7 (head)
- Ruff (`backend/app/api/v1/posters.py`, `cache.py`, new tests, `subscription_check.py`): All checks passed! (pre-existing E402/F401/E712 remain in `main.py`, `pages.py`, `collections.py`, `start.py`, `api_client.py`)
- Website unit tests (`node --test`): 26/26 passed
- Website typecheck (`tsc --noEmit`): 0 errors
- Website lint (`npm run lint`): 0 errors (pre-existing warnings only)
- Website build (`npm run build`): 31/31 routes built, exit 0
```

## Risks and unknowns
- Cold start delays on Render Free tier (`0.1 vCPU` / `512 MB RAM`) and Supabase/Redis network latency in production are not removed by code-level caching alone.
- `home-bundle` caches for 120s in memory/Redis; mutations outside `invalidate_media_cache` / `pages` write endpoints could stay cached up to 120s.

## Concept to explain to the user
- BFF Home Bundle + Selective Compression + Async Fan-Out Parallelization: sahifa SSR dagi 20–30 ta so'rovni bitta keshlangan `/pages/home-bundle` ga jamlash, JSON ni `GZip` bilan siqib uzatish va bot kanallarini `asyncio.gather` bilan parallel tekshirish orqali tarmoq kutishini keskin kamaytirish.

## Next step
- Deploy changes to Render & Vercel (or test locally) and measure real response times on `/` and bot `/start`.
