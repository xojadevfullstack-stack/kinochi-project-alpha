# Slice Report: 2026-12-27-unified-autopilot-slice1

## What was done
1. Added `source_feed`, `next_retry_at` (indexed), and `discovery_meta` columns to `seed_candidates` via linear Alembic migration `r8a9b0c1d2e3` (from `q7f8a9b0c1d2`) and updated `SeedCandidateModel`.
2. Created `scraper/tmdb_feed_planner.py` (`178` lines) harvesting all TMDb feeds (`trending_day`, `trending_week`, `now_playing`, `tv_on_the_air`, `upcoming`, `top_rated`, `popular`) with NO `release_date` cutoff, skipping `adult=True` and existing DB `movies`/`series`, preserving existing seed `status`, and adding 7-day `mark_candidate_retry_cooldown()`.
3. Wired an isolated, non-blocking `next_discovery_at` timer hook into `scraper/catalog_worker.py` (`UNIFIED_DISCOVERY_ENABLED=false` by default, `DISCOVERY_INTERVAL_SEC=1800`).

## Changed files
- `backend/alembic/versions/r8a9b0c1d2e3_add_seed_feed_columns.py` - Linear migration adding `source_feed`, `next_retry_at`, `discovery_meta`, and index
- `backend/app/infrastructure/db/models/seed_candidate.py` - ORM columns matching migration (using `JsonType`)
- `scraper/tmdb_feed_planner.py` - TMDb multi-feed discovery planner & retry cooldown helper
- `scraper/catalog_worker.py` - Independent `next_discovery_at` timer inside `run_worker_cycle_step()`
- `backend/tests/test_tmdb_feed_planner_slice1.py` - 4 TDD tests (RED -> GREEN)

## check output
```text
pytest backend/tests/test_tmdb_feed_planner_slice1.py backend/tests/test_catalog_worker.py backend/tests/test_seed_candidate_model_s3.py backend/tests/test_seed_ingestor_full_s9.py -q
28 passed, 2 warnings in 6.29s

ruff check backend/alembic/versions/r8a9b0c1d2e3_add_seed_feed_columns.py backend/app/infrastructure/db/models/seed_candidate.py scraper/tmdb_feed_planner.py scraper/catalog_worker.py backend/tests/test_tmdb_feed_planner_slice1.py
All checks passed!

alembic heads
r8a9b0c1d2e3 (head)
```

## Risks and unknowns
- Production diff is `233` lines (`31` migration + `3` model + `178` new planner + `21` worker hook), slightly above the `200`-line guideline; kept cohesive in one atomic slice.
- `alembic upgrade head` has NOT been run against live Postgres yet; `UNIFIED_DISCOVERY_ENABLED` defaults to `false` until migration is applied on prod.
- `harvest_tmdb_feeds()` loads `seed_candidates` and `movies`/`series` `tmdb_id` sets into memory; fine at current catalog scale, monitor on Render B `512 MB RAM` if catalog exceeds tens of thousands of rows.

## Concept to explain to the user
- **Decoupled Discovery Timer (Mustaqil kashfiyot taymeri):** Yuklash navbati (`next_catalog_at`) flood-wait ga tushsa ham TMDb dan yangi trend/premyeralarni yig'ish (`next_discovery_at`) to'xtab qolmaydi — xuddi do'kon yuk mashinasi tirbandlikda qolsa ham, buyurtmalar bo'limi yangi talab ro'yxatini tuzishda davom etishidek.

## Next step
- Implement `Unified Autopilot — Slice 2`: multi-language/quality cascade (`UZ -> RU -> EN`, `1080p > 720p > 480p > TS/CAMRip`), duplicate column cleanup in `translation.py`, and dynamic `get_max_file_size_mb()` in `telegram_channel_parser.py`.
