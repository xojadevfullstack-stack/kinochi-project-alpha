# Slice Report: 2026-12-16-orol-category-and-enricher-guard

## What was done
1. Audited all `112` movies, `111` series, TMDb genres/languages, and `147` rendered SMM clips (`spotcheck_smm_clips.py` via Bot API + Vision): confirmed `S#1128` (*Orol* live-action Korean dorama matched to 2018 Japanese anime `tmdb=80535`), `S#1165` (*Qat'iyat* Chinese dorama matched to French *Possessions*), `M#855` (*Monster* anime matched to US documentary *Know Your Mushrooms*), and `M#834` (*Monstrum* matched to Czech documentary `tmdb=459945`, `SMM#181` mismatch), plus `4` Western cartoons inside `Anime`, `50+` Anime carrying `22:Animatsiya`, `10` Korean/Turkish/Indian records missing regional tags, and `1` orphan `SMM#133`.
2. Implemented bidirectional isolation via RED -> GREEN TDD in `scraper/smart_enricher.py` and `scraper/telethon_moderator_pipeline.py` (`+68/-19` code diff, `+118` test lines): `score_tmdb_candidate` now rejects `Animation (16)` for `media_type="dorama"`; `enrich_movie_smart` populates `tmdb_genre_ids` and `original_language`, strictly separates `Anime (2)` from `Animatsiya (22)`, routes non-Asian animations not in `ANIME_TITLE_MAP` to `Animatsiya/Multfilm`, and auto-tags `ko/tr/hi` regional categories; `resolve_page_ids` mirrors the same `Page 1 / 5 / 8` boundaries.
3. Executed atomic DB + Bot API Telegram cleanup (`S#1128, S#1165, M#855, M#834`, `SMM#133`, `4/4` topics, `2/32` `<48h` Storage messages), re-queued/bumped `ING#253758, 361352, 360822, 363812` (`priority=25`), moved `M#868` (*Koralina*), `S#1031`, `S#1039`, `S#1115` to `Multfilm` (preserving `S#1146 Avatar` and `S#1053 Uzumaki` in `Anime`), stripped `22:Animatsiya` from all `63` (`9` movies + `54` series including `S#1116`) Anime items (`POST_MIXED: 0 0`), added regional categories to the `10` Korean/Turkish/Indian titles, and updated `STATE.md` + `docs/learned.md`.

## Changed files
- `scraper/smart_enricher.py` - Added `dorama` Animation (`16`) rejection, `tmdb_genre_ids`/`original_language` propagation, strict `Anime` vs `Animatsiya` exclusion, and regional category rules.
- `scraper/telethon_moderator_pipeline.py` - Updated `resolve_page_ids` to exclude `dorama` and non-Asian cartoons from `Page 1 (Anime)`.
- `backend/tests/test_smart_enricher_regression.py` - Added regression tests `test_score_tmdb_candidate_rejects_animation_for_dorama` and `test_enrich_and_page_routing_isolates_anime_cartoon_and_dorama`.
- `STATE.md` - Recorded cleanup, category reconciliation, and test verification results.
- `docs/learned.md` - Documented symmetric `dorama` vs `Animation (16)` guard and `tmdb_genre_ids` wiring.

## check output
```text
TELEGRAM: topics=4/4 (warn=0), storage_msgs=2/32 (warn=30)
DB_DONE: smm_del=5, ann_del=0, series_del=2, src_del=2, movies_del=2, rej_del=0, requeued=1, bumped=3, anime_22_stripped=(9m,53s + S#1116)
POST_MOVIES: 110, POST_SERIES: 109, POST_SEASONS: 152, POST_EPISODES: 3045, POST_SMM_CLIP_JOBS: 201
POST_MIXED: 0 0
CATEGORY / REALITY ANOMALIES FOUND: 3 (only M#822 TMDB 404, S#1053 Uzumaki, S#1146 Avatar kept in Anime per user)

$ git diff --stat scraper/smart_enricher.py scraper/telethon_moderator_pipeline.py backend/tests/test_smart_enricher_regression.py
 3 files changed, 186 insertions(+), 19 deletions(-)

$ cd backend && ..\backend\.venv\Scripts\alembic.exe heads
l2a3b4c5d6e7 (head)

$ .\backend\.venv\Scripts\ruff.exe check backend/tests/test_smart_enricher_regression.py
All checks passed!

$ .\backend\.venv\Scripts\ruff.exe check --select F821 scraper/smart_enricher.py scraper/telethon_moderator_pipeline.py backend/tests/test_smart_enricher_regression.py
All checks passed!

$ .\backend\.venv\Scripts\pytest.exe backend/tests/test_smart_enricher_regression.py backend/tests/test_catalog_worker.py backend/tests/test_autopilot_vision_gate.py backend/tests/test_slice10_universal_topic_guard.py -q
41 passed, 4 warnings in 9.84s

$ $env:PYTHONPATH="."; .\backend\.venv\Scripts\pytest.exe bot/tests/ -q
129 passed in 10.55s

LIVE Render API:
/health -> 200
/api/v1/movies/834 -> 404
/api/v1/movies/855 -> 404
/api/v1/movies/868 -> 200 {"id":868,"title":"Koralina","original_title":"Coraline",...}
```

## Risks and unknowns
- `30` legacy (`>48h`) Storage channel (`-1003762157591`) messages from `S#1128`, `S#1165`, `M#855`, `M#834`, and `SMM#133` remain in channel history due to Bot API 48h `deleteMessage` restriction (same maintenance-window Telethon Userbot cleanup bucket as the earlier `218` legacy messages).
- `scraper/smart_enricher.py` and `scraper/telethon_moderator_pipeline.py` were modified locally and verified with unit tests; Render A/B workers will enforce the new `dorama != Animation` guard in production once pushed and deployed.

## Concept to explain to the user
- **Ikki tomonlama janr qulfi (`dorama != Animation`) va `tmdb_genre_ids` ulanishi**: Faqat anime uchun jonli kinoni rad etib, dorama uchun `Animation (16)` ni bloklamaslik *Orol* kabi doramani yapon animesiga ulab qo'yadi — huddi dorixonada ikki javonni bir tarafdan emas, ikkala tarafdan qulflab qo'yishga o'xshaydi.

## Next step
- Push local changes (`smart_enricher.py`, `telethon_moderator_pipeline.py`, `test_smart_enricher_regression.py`, plus pending hotfixes) and monitor Render Autopilot re-ingesting `Orol`, `Qat'iyat`, `Monster`, and `Monstrum`.
