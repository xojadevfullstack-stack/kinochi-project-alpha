# Slice Report: 2026-12-14-poster-and-vision-resilience

## What was done
1. Fixed malformed duplicate-scheme poster URL generation (`https:https://...`) via `_normalize_public_api_base` in `posters.py`, raised `/api/v1/posters/tg/{file_id}` limit (`300/minute` -> `1500/minute`), repaired `series.id = 1074` in PostgreSQL, and added `src`-change error reset + 2x delayed retry in `website/components/AdultPoster.tsx` and `key` in `HeroCarousel.tsx`.
2. Fixed Render B Vision Gate stall (`Suv osti dunyosi` #360134, `Leo` #360199, `Mune` #360200): added bounded timeouts & thread-offloaded `cv2.VideoCapture` in `video_verifier.py`, reused `1-QADAM` frames/verification in `autopilot_vision_gate.py` & `telethon_moderator_pipeline.py` to stop double-downloading 22 MB+8 MB chunks, released `in_progress` on `TimeoutError`, reduced stale recovery to `900s`, and released the 3 stuck DB items back to `queued`.
3. Added TDD regression tests (`backend/tests/test_poster_and_vision_resilience.py`), verified all relevant test/lint/build gates, and updated `STATE.md` and `docs/learned.md`.

## Changed files
- `backend/app/api/v1/posters.py` - `_normalize_public_api_base`, `/tg/{file_id}` limit `1500/minute`
- `website/components/AdultPoster.tsx` - `src` reset, scheme cleanup, and 2x retry with backoff
- `website/components/home/HeroCarousel.tsx` - stable `key` on `AdultPoster`
- `scraper/video_verifier.py` - `_DOWNLOAD_TIMEOUT_SEC=45s`, `_DECODE_TIMEOUT_SEC=25s`, `asyncio.to_thread`, `4 MB` tail moov cap
- `scraper/autopilot_vision_gate.py` - optional `pre_extracted_frames` and `pre_verified_result` reuse
- `scraper/telethon_moderator_pipeline.py` - pass `v_frames`/`vg_movie_res`, release item to `queued` on `TimeoutError`
- `scraper/catalog_worker.py` - `recover_stale_in_progress_async(max_age_seconds=900)`
- `backend/tests/test_poster_and_vision_resilience.py` - 5 unit/async regression tests

## check output
```text
pytest backend\tests\test_poster_and_vision_resilience.py backend\tests\test_posters_storage.py backend\tests\test_autopilot_vision_gate.py backend\tests\test_catalog_worker.py backend\tests\test_k8s_resource_limits.py -v
-> 48 passed, 2 warnings in 8.88s

pytest bot\tests\ -q
-> 122 passed in 4.84s

ruff check backend\app\api\v1\posters.py scraper\video_verifier.py scraper\autopilot_vision_gate.py scraper\catalog_worker.py backend\tests\test_poster_and_vision_resilience.py
-> All checks passed!

npm --prefix website run lint -> 0 errors (0 warnings on edited files)
npm --prefix website run build -> 31/31 routes built, exit 0
alembic heads -> l2a3b4c5d6e7 (head)
```

## Risks and unknowns
- Render A and/or Render B `PUBLIC_API_BASE_URL` env var currently holds `https:https://kinochi-project-alpha.onrender.com` per user's screenshot and must also be cleaned manually in Render Dashboard (`Environment`), although code-level normalization now protects new writes.
- Orphaned `Suv osti dunyosi`, `Leo`, and `Mune: Oy qo'riqchisi` copies remain in Telegram `STORAGE_CHANNEL_ID` until manually pruned or handled on retry.

## Concept to explain to the user
- **Bounded Thread-Pool Media Decode + Result Reuse** — og'ir OpenCV (`cv2`) video kadr ochishni alohida oqimga (`to_thread`) chiqarib, tarmoq va dekodga vaqt chegarasi qo'yish hamda `1-QADAM` natijasini qayta ishlatish event loop qotib qolishini to'xtatadi.

## Next step
- Deploy latest commit on Render B (`Manual Deploy -> Deploy latest commit`) so `_ReentrantAsyncLock` and 8 MB aligned `moov` tail go live, verify `Leo` / `Suv osti dunyosi` reach Topic + DB `published`, and wait for user signal to begin the 4-channel donor feed plan.
