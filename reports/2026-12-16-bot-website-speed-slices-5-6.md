# Slice Report: 2026-12-16-bot-website-speed-slices-5-6

## What was done
1. Parallelized `_build_home_bundle_payload_parallel(concurrency=4)` across bounded `async_session_factory()` sessions and added `prewarm_home_bundles()` to `backend/app/main.py` lifespan so `home-bundle` warms in the background immediately on container boot.
2. Updated `website/lib/api.ts` so `fetchApi` only invokes `resolveAdultPreference()` (`cookies()`) for endpoints supporting `include_adult`, allowing non-catalog Next.js routes (`/collections`, `/profile`, `/requests`, `/achievements`, `/history`, `/notifications`, `/subscriptions`, `/go`, `/test-auth`, `/_not-found`) to prerender statically (`○ Static`).
3. Added `toSlimCardItem`, `toTop10Item`, and `toMarqueeItem` (`slice(0, 36)`) projections in `website/app/page.tsx` to strip unused heavy props (`description`, `categories`, `pages`) from client components while keeping `heroSlides` intact.

## Changed files
- `backend/app/api/v1/pages.py` - Added `_build_home_bundle_payload_parallel` and `prewarm_home_bundles`.
- `backend/app/main.py` - Scheduled background `prewarm_home_bundles` in `lifespan`.
- `website/lib/api.ts` - Guarded `cookies()` check behind `shouldAppendIncludeAdult(endpoint)`.
- `website/app/page.tsx` - Added `toSlimCardItem`, `toTop10Item`, `toMarqueeItem` RSC projections.
- `backend/tests/test_performance_slice5_prewarm_parallel.py` - Tests for bounded parallel builder, prewarm, and lifespan hook.
- `website/tests/performanceSlice6.test.mjs` - Tests for conditional adult cookie check and RSC prop slimming.

## check output
```text
- Backend pytest (performance slices 1-5 + website/catalog suites): 34 passed, 3 warnings in 28.87s
- Bot pytest (`bot/tests/`): 126 passed in 9.34s
- Alembic (`alembic heads`): l2a3b4c5d6e7 (head)
- Ruff (`test_performance_slice5_prewarm_parallel.py`): All checks passed!
- Website unit tests (`node --test`): 28/28 passed
- Website typecheck (`tsc --noEmit`): 0 errors
- Website lint (`npm run lint`): 0 errors
- Website build (`npm run build`): 31/31 routes built (10 routes newly static), exit 0
```

## Risks and unknowns
- Render <-> Supabase base SQL RTT (~940 ms per `SELECT 1`) remains an infrastructure/region factor outside application code.
- If a user visits `/` within the first ~5 seconds of a cold Render boot before `prewarm_home_bundles()` finishes, they wait on the single-flight lock for the parallel build (~5–8s instead of 23s).

## Concept to explain to the user
- Background Lifespan Pre-Warming + RSC Prop Projection: konteyner uyg'onganida fonda `home-bundle` ni oldindan isitib qo'yish va Next.js client komponentlarga faqat o'sha komponent ishlatadigan maydonlarni uzatish.

## Next step
- Deploy `main` to Render & Vercel and re-run `measure_speed.py` to confirm live cold/warm `/` HTML size and latency drops.
