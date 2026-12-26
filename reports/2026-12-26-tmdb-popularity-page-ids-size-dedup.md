# Slice Report: 2026-12-26-tmdb-popularity-page-ids-size-dedup

## What was done
1. Propagated TMDb `vote_count` and `popularity` through `TMDbClient.search()` (with `v2` cache key) and updated `score_tmdb_candidate` + `enrich_movie_smart` (`early break >= 130.0`, logarithmic vote bonus, and `< 15` vote penalty when yearless) so obscure homonyms no longer beat canonical films.
2. Wired `resolve_page_ids` into donor movie/series publishing, added `240p` rejection (`low_quality_240p`), added cross-source `(file_size_bytes, duration)` duplicate detection (`_find_duplicate_movie_by_size_and_duration`), and enabled `strict_identity` on yearless `< 50`-vote donor matches.
3. Added 3 RED->GREEN tests and proved live behavior against real TMDb (`Hancock` 2008, `Divergent` 2014, `Super oila` `page_ids=[8]`) and live DB duplicate detection (`488,860,306` bytes -> `movie_id=1180`).

## Changed files
- `backend/app/infrastructure/external/tmdb_client.py` - Expose `vote_count` and `popularity` in `search()` (`v2` cache).
- `scraper/smart_enricher.py` - Factor `vote_count`/`popularity` in `score_tmdb_candidate()` and export `tmdb_vote_count`.
- `scraper/telegram_channel_parser.py` - Add `240p` filter, size+duration dedup, `resolve_page_ids`, and low-vote `strict_identity`.
- `backend/tests/test_telegram_channel_parser.py` - Added 3 RED->GREEN tests for Slice 1.
- `STATE.md` - Recorded verification evidence.

## check output
```text
47 passed, 1 warning in 7.16s
All checks passed!
q7f8a9b0c1d2 (head)
```

## Risks and unknowns
- Existing 32 cartoons (`#1127..#1161`), broken TMDb matches (`#1238`, `#1100`, `#1122`, `#1126`), and pre-existing `pending` rows (`#1183, #1178, #1173, #1085`) still need a separate DB backfill/cleanup slice and Pre-DB `final_check` for `uzmovi`/`auto_index`.

## Concept to explain to the user
- Popularity-weighted TMDb ranking & size+duration fingerprinting: xuddi mashhur kitob qidirganda 1 ta baho olgan nomdosh risolani emas, minglab o'quvchi baholagan asl asarni tanlash va bir xil o'lcham/davomiylikdagi faylni ikki marta kiritmaslik kabi.

## Next step
- Push to `origin/main`, let Render B verify real donor processing (`Kinolar Time` / `KinoZone | Multfilm`), then clean/backfill existing `page_ids` and mismatched rows upon approval.
