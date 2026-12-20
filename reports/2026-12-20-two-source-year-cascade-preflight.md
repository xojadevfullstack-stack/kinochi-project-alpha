# Slice Report: 2026-12-20-two-source-year-cascade-preflight

## What was done
1. Narrowed Render Forward-Only Autopilot to the 2 forward-capable sources (`asilmedia`, `anitoob`), removing `uzmovi` from `FORWARD_ONLY_SOURCES`, `NON_ANIME_SOURCES`, and `_sync_inline_year_step`.
2. Implemented strict reverse-year countdown (`2026 -> 2025 -> ...`) via `IngestService.get_highest_queued_year`, `claim_next(year=..., prefer_newest_year=...)`, `QueueManager.get_highest_queued_year_async`, and `resolve_active_cascade_year`, draining single-file `movie`/`multfilm` items before multi-episode `dorama`/`series` within the active year so `@asilmediabot`'s 30-video daily quota is maximized.
3. Added a zero-waste pre-flight guard before donor video clicks: static trash/CAMRip/trailer rejection before messaging `@asilmediabot`, plus TMDb + duplicate preflight inside `_fetch_asilmedia_video` (`copy_only=True`) before pressing any quality button (`720p`/`480p`/`360p`), and updated `STATE.md` + `docs/learned.md`.

## Changed files
- `backend/app/application/ingest_service.py` - Added `year` filter, optional `prefer_newest_year` ordering (`is_focus_prio DESC, year DESC`), and `get_highest_queued_year`.
- `scraper/queue_manager.py` - Forwarded `year` in `claim_next_async` and added `get_highest_queued_year_async`.
- `scraper/catalog_worker.py` - Restricted `FORWARD_ONLY_SOURCES` to `("asilmedia", "anitoob")`, added `is_trash_ingest_title` and `resolve_active_cascade_year`, enforced active-year claiming with single-video (`movie`/`multfilm`) priority.
- `scraper/telethon_moderator_pipeline.py` - Added preflight trash filter in `run_single_movie`, `_current_fetch_item` wiring in `_fetch_video`, and zero-waste TMDb/duplicate preflight before quality button click in `_fetch_asilmedia_video`.
- `backend/tests/test_forward_two_sources_year_cascade.py` - Added 6 TDD regression tests (RED -> GREEN).
- `backend/tests/test_catalog_worker.py` & `backend/tests/test_catalog_turbo_mode.py` - Updated 3 source fixtures to match the 2-source setup.

## check output
```text
pytest (9 autopilot/catalog/ingest/smm suites): 89 passed, 1 skipped, 2 warnings in 22.07s
pytest bot/tests: 134 passed in 14.57s
ruff check ... --select F821,E9: All checks passed!
alembic heads: o5d6e7f8a9b0 (head)
git diff --stat (4 prod files): +167/-16 lines
```

## Risks and unknowns
- Real production `ingest_items` (`2026` `asilmedia` = `199` queued) has `has_tmdb=0` prior to `enrich_movie_smart`; if a brand-new 2026 movie lacks a localized TMDb match by text/card caption alone, the preflight sends it to `needs_review` (`missing_tmdb_id_preflight`) rather than spending `@asilmediabot` quota on an unverified video.
- Inline query on `@asilmediabot` for `"2026"` returns a single page of top matches; once `2026` queued items drain, `resolve_active_cascade_year` automatically drops to `2025`.

## Concept to explain to the user
- **Pre-Flight Quota Gate + Reverse Year Drain (`2026 -> 2025`):** Cheklangan kunlik `30` talik kvotani tejash uchun videoni yuklab olish tugmasini bosishdan *oldin* yaroqsizlik (CAMRip/Treyler) hamda TMDb/dublikat tekshiruvini o‘tkazish, navbatni esa yil bo‘yicha yuqoridan pastga bo‘shatish.
- **Analogy:** Taksi kuniga faqat `30` ta buyurtma ololsa, haydovchi avval manzili aniq, soxta emas va eng yangi (`2026`) yo‘lovchilarnigina saralab olib chiqadi — manzilsiz (`missing_tmdb_id`) yoki qayta buyurtma (`already_exists`) uchun benzin va kunlik limit yo‘qotmaydi.

## Next step
- Deploy `main` to Render B and verify live `ingest_items` claiming `2026` `asilmedia` movies (`movie`/`multfilm`) and `anitoob` cleanly with zero wasted donor clicks.
