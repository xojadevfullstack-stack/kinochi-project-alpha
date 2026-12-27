# Slice Report: 2026-12-27-unified-autopilot-slice2

## What was done
1. Removed duplicate `file_size_bytes` and `quality` annotations from `MovieTranslationModel` in `backend/app/infrastructure/db/models/translation.py`.
2. Added `scraper/media_cascade.py` with language/quality ranking (`O'zbekcha -> Ruscha -> Inglizcha`, `4K > 1080p > 720p > 480p > 360p > TS/CAMRip > 240p`), `decide_translation_action()` (`skip_duplicate`, `skip_lower_quality`, `upgrade_quality`, `add_language`), and `get_donor_max_file_bytes()` (`2 GB` standard / `4 GB` Premium, clamped `1..4 GB`).
3. Updated `bot/keyboards/translations.py` `_sort_translations()` to sort non-multipart translations by `UZ -> RU -> EN` then quality descending (self-contained with zero `scraper` import).
4. Updated `scraper/telegram_channel_parser.py` to support `ALLOW_TS_LEAKS` (default `false`, tagging `TS`/`CAMRip` when `true`) and dynamic `max_donor_bytes` from `client.get_me().premium`. (Note: concurrent commit `5bd996b` captured `scraper/telegram_channel_parser.py` on `main`.)

## Changed files
- `backend/app/infrastructure/db/models/translation.py` - Removed duplicate `file_size_bytes`/`quality` annotations
- `scraper/media_cascade.py` - New cascade ranking & dynamic 2GB/4GB helper module
- `bot/keyboards/translations.py` - Language/quality-aware `_sort_translations()`
- `scraper/telegram_channel_parser.py` - `ALLOW_TS_LEAKS` flag + dynamic `get_donor_max_file_bytes()`
- `backend/tests/test_media_cascade_slice2.py` - 5 TDD tests (RED -> GREEN)

## check output
```text
pytest backend/tests/test_media_cascade_slice2.py backend/tests/test_telegram_channel_parser.py backend/tests/test_movie_multipart_translations.py -q
48 passed, 1 warning in 15.92s

pytest bot/tests/test_movie_caption_limit.py bot/tests/test_no_user_source_branding.py -q
13 passed, 2 warnings in 76.80s

ruff check scraper/media_cascade.py bot/keyboards/translations.py scraper/telegram_channel_parser.py backend/tests/test_media_cascade_slice2.py
All checks passed!
```

## Risks and unknowns
- Concurrent commit `5bd996b` (`feat: Variant B 25% manual tolerance and 10-30% scraper Vision fallback`) landed on `main` during Slice 2 and included our `scraper/telegram_channel_parser.py` edits; verify whether `5bd996b` needs review before pushing combined slices.
- `translation.py` has 3 pre-existing `ruff` warnings (`Column` unused, `MovieModel`/`EpisodeModel` string forward refs) untouched here.
- `scraper/media_cascade.py` is ready as a pure helper; wiring `decide_translation_action()` into live movie/series upgrade insertion and UI badges happens in Slices 3–5.

## Concept to explain to the user
- **Language-Priority Cascade & Dynamic Cap (Til ustuvorlik kaskadi):** Eski `Ruscha` film ustiga `O'zbekcha` kelganda uni o'chirmasdan yoniga qo'shish, bir xil tilda esa faqat yuqoriroq sifat (`TS -> 720p`) kelganda yangilash — xuddi javondagi kitobning tarjima nusxalarini saqlab, faqat eskirgan yomon nashrni sifatlisiga almashtirishdek.

## Next step
- Proceed to `Unified Autopilot — Slice 3`: consensus Vision Gate (`retry_later` on `UNKNOWN`/`429` instead of deleting) and low-RAM (`1-conn`) chunked relay helper for non-protected media.
