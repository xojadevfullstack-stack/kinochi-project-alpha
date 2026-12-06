# Slice Report: 2026-12-06-slice7-year-and-uzmovi-diag

## What was done
1. Fixed `run_animeelar_anime` and `run_anitoob_anime` losing `meta["release_year"]` and ignoring `meta["tmdb_content_type"]` by using `meta.get("release_year") or meta.get("year") or year` and extracting `_infer_anime_is_single_movie`.
2. Hardened `_fetch_uzmovie_video` for Render's forward-only policy: added `_is_forwardable_video_msg` (prevents poster photos/link cards from being mistaken for video), `Kodi: <num>` fallback dispatch with sponsor-lock handling, explicit `inline` failure diagnostics, and clean `needs_review` (`not_in_donor_bot`) classification when `@UzmovieTV_Bot` has neither code nor inline match.
3. Added 4 unit/regression tests in `backend/tests/test_slice7_year_and_uzmovi_diag.py` and updated `STATE.md`.

## Changed files
- `scraper/telethon_moderator_pipeline.py` - Added `_infer_anime_is_single_movie`, `_is_forwardable_video_msg`, `release_year` extraction, and forward-only `@UzmovieTV_Bot` inline/needs_review handling (+62/-33 lines)
- `backend/tests/test_slice7_year_and_uzmovi_diag.py` - Added 4 TDD tests covering TMDb anime type inference, `release_year` preservation, photo click rejection -> `Kodi:` fetch, and empty inline `needs_review` transition
- `STATE.md` - Recorded live `d5c1332` verification findings, Slice 7 status, and blockers

## check output
```text
ruff check backend/tests/test_slice7_year_and_uzmovi_diag.py -> All checks passed!
alembic heads -> j0e1f2a3b4c5 (head)
pytest (8 targeted suites: test_slice1..4,6,7 + test_catalog_worker + test_bot_flood_wait_guard) -> 41 passed, 1 warning in 8.90s
pytest bot/tests/ -q -> 116 passed in 10.37s
```

## Risks and unknowns
- Full `ruff check backend bot` reports pre-existing `F401`/`E402` warnings in untouched files (exit 1); `backend/tests/test_uzmovi_code_verified_guard.py` was not re-run in this slice (previously had 1 env-sensitive test locally due to `.env` `UZMOVI_BOT_CODE_VERIFIED=True`).
- Live `SER #1146` and `SER #1147` in Supabase still have `release_year=None` from pre-Slice-7 runs until backfilled or edited.
- Render SMM YouTube uploads (`YOUTUBE_REFRESH_TOKEN`) and Upstash `redis: unavailable` remain external infra blockers until updated by the user.

## Concept to explain to the user
- **Forward-only Zero-Download Gate:** Avtopilot serverini pochta saralash punkti deb tasavvur qiling — u og'ir posilkani (saytdagi MP4 faylni) ochib ko'tarmasdan faqat tayyor manzildan (`@UzmovieTV_Bot`) manzilga uzatadi (`forward`). Agar posilka omborda (`@UzmovieTV_Bot`) umuman bo'lmasa, uni qayta-qayta qidirib navbatni tiqmasdan alohida `needs_review` javoniga qo'yish server xotirasini asraydi.

## Next step
- Get user confirmation to commit & push Slice 7, and verify YouTube SMM publishing after `YOUTUBE_REFRESH_TOKEN` is refreshed.
