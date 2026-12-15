# Slice Report: 2026-12-16-bot-website-speed-slices-7-8

## What was done
1. Replaced heavy `/users/by-telegram/{id}/summary` calls inside `BanCheckMiddleware` (`APIClient.check_user_banned`) with a dedicated lightweight, cached `GET /api/v1/users/by-telegram/{id}/ban-status` endpoint (1 scalar query, 300s TTL, invalidated on `ban_user`/`unban_user`).
2. Updated `handle_watch_movie` and `handle_watch_episode` (`bot/handlers/browsing.py`) to acknowledge `callback.answer()` immediately before slow network/Telegram operations, and offloaded watch-history DB logging in `send_video_translation` (`bot/utils/movie_sender.py`) to a background `asyncio` task.
3. Added 600s caching to `GET /movies/{id_or_code}/credits` and `GET /series/{id_or_code}/credits`, and parallelized `movie/[code]/page.tsx` and `series/[id]/page.tsx` server data fetches via `Promise.all` while preserving `initialCredits` SSR contract assertions.

## Changed files
- `backend/app/api/v1/users.py` - Added `GET /users/by-telegram/{id}/ban-status` and cache invalidation on ban/unban.
- `bot/services/api_client.py` - Switched `check_user_banned` to `/ban-status` with 300s TTL.
- `bot/handlers/browsing.py` - Answered watch callbacks immediately to dismiss Telegram spinner.
- `bot/utils/movie_sender.py` - Moved post-send watch-history logging to background task.
- `backend/app/api/v1/movies.py` - Cached `get_movie_credits`.
- `backend/app/api/v1/series.py` - Cached `get_series_credits`.
- `website/app/movie/[code]/page.tsx` - Parallelized movie, franchise context, config, and credits fetch.
- `website/app/series/[id]/page.tsx` - Parallelized series, config, and credits fetch.
- `backend/tests/test_performance_slice7_ban_status.py` - Test for `/ban-status` scalar query & caching.
- `backend/tests/test_performance_slice8_media_detail.py` - Test for `/credits` caching.
- `bot/tests/test_bot_speed_slice7.py` - Tests for `/ban-status`, immediate callback answer, and non-blocking watch history.
- `website/tests/performanceSlice8.test.mjs` - Test for `Promise.all` parallelization on detail pages.

## check output
```text
- Backend pytest (performance slices 1-8 + contract suites): 25 passed (+ 3 passed in test_hero_trailer_backdrop.py from repo root; 4 pre-existing unrelated UI failures in Navbar/relative-cwd)
- Bot pytest (`bot/tests/`): 129 passed in 9.32s
- Alembic (`alembic heads`): l2a3b4c5d6e7 (head)
- Ruff on new tests + movie_sender.py: All checks passed!
- Website unit tests (`node --test`): 29/29 passed
- Website typecheck (`tsc --noEmit`): 0 errors
- Website lint (`npm run lint`): 0 errors
- Website build (`npm run build`): 31/31 routes built, exit 0
```

## Risks and unknowns
- Watch history logging in `send_video_translation` runs asynchronously after video send; if the process terminates immediately after sending a video, that background DB write could be cancelled.
- First-time cold visits to `/movies/code/{code}` or `/series/{id}` still incur Render <-> Supabase RTT (~1s per DB query) when not yet cached.

## Concept to explain to the user
- Query Projection (`/ban-status`) + Immediate Callback Ack + Async Side-Effect Offload: middleware da og'ir profil yig'ish o'rniga bitta boolean so'rash va video ketgach tarix yozishni fonga chiqarish botni darhol yengillashtiradi.

## Next step
- Commit and push to `origin/main` so Render & Vercel deploy Slices 7 & 8.
