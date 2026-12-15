# Slice Report: 2026-12-16-bot-website-speed-slices-3-4

## What was done
1. Added 180s caching for `/movies/code/{movie_code}`, `/movies/{movie_id}`, `/series/code/{code}`, and negative 404 caching for `/collections/movie-context/{movie_code}` (`backend/app/api/v1/movies.py`, `series.py`, `collections.py`), and parallelized `get_series_watch_status` + `check_series_subscription` in `bot/utils/info_sender.py`.
2. Added `asyncio.Lock` single-flight coalescing, Stale-While-Revalidate (`180s` fresh / `1800s` stale + background refresh), and `_slim_home_item` payload slimming to `/api/v1/pages/home-bundle` (`backend/app/api/v1/pages.py`).
3. Deferred `telegram-web-app.js` from `beforeInteractive` to `afterInteractive` in `website/app/layout.tsx` so standard web browsers do not block initial hydration.

## Changed files
- `backend/app/api/v1/movies.py` - Cached `get_movie_by_code` and `get_movie` (180s).
- `backend/app/api/v1/series.py` - Cached `get_series_by_code` (180s).
- `backend/app/api/v1/collections.py` - Added 180s negative 404 caching to `get_movie_franchise_context`.
- `backend/app/api/v1/pages.py` - Added single-flight lock, SWR background refresh, and `_slim_home_item` to `home-bundle`.
- `bot/utils/info_sender.py` - Ran `get_series_watch_status` and `check_series_subscription` concurrently via `asyncio.gather`.
- `website/app/layout.tsx` - Changed Telegram WebApp script strategy to `afterInteractive`.
- `backend/tests/test_performance_slice3_bot_caching.py` - Tests for bot API lookup and negative 404 caching.
- `backend/tests/test_performance_slice4_home_swr.py` - Tests for single-flight, SWR, slim payload, and deferred script.
- `bot/tests/test_bot_speed_slice3.py` - Test for concurrent `send_series_info` checks.

## check output
```text
- Backend pytest (performance slices 1-4 + website/catalog suites): 31 passed, 3 warnings
- Bot pytest (`bot/tests/`): 126 passed in 10.62s
- Alembic (`alembic heads`): l2a3b4c5d6e7 (head)
- Ruff on new test files: All checks passed! (pre-existing lints untouched in legacy files)
- Website unit tests (`node --test`): 26/26 passed
- Website typecheck (`tsc --noEmit`): 0 errors
- Website lint (`npm run lint`): 0 errors
- Website build (`npm run build`): 31/31 routes built, exit 0
```

## Risks and unknowns
- Cold start after a full Render container restart (when both Redis and memory cache are empty) still runs the first `home-bundle` build synchronously once per restart, though subsequent concurrent visitors coalesce via the single-flight lock.
- External CDN caching of `/posters/tg/{file_id}` depends on Cloudflare/CDN routing in front of Render.

## Concept to explain to the user
- Single-Flight Coalescing + Stale-While-Revalidate (SWR) + Negative Caching: kesh eskirganda foydalanuvchini 23s kutdirmasdan eski nusxani berib fonda 1 marta yangilash, hamda 404 topilmagan franshizalarni ham keshlab DB so'rovlarini kamaytirish.

## Next step
- Commit and push to `origin/main`, wait for Render/Vercel deploy, and re-measure live response times.
