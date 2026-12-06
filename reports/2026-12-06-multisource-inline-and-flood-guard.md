# Slice Report: 2026-12-06-multisource-inline-and-flood-guard

## What was done
1. **`@UzmovieTV_Bot` safe inline fallback:** Kept `UZMOVI_BOT_CODE_VERIFIED` check intact; when a site URL ID (e.g. `9219`) replies `Topilmadi.`, `_fetch_uzmovie_video` now falls back to `client.inline_query("UzmovieTV_Bot", title)` with strict word-overlap matching (`>= 0.5`), either retrieving the direct video or extracting the bot's internal `Kodi: <num>`, followed by Vision Gate verification.
2. **`@asilmediabot` 17-hour FloodWait cooldown + runtime mismatch guard:** Added `soat`/`hour` parsing (up to `64800s` = `18h`) to both `get_flood_wait_seconds` and `catalog_worker._parse_flood_sleep_seconds` so a 17-hour `@asilmediabot` flood cools down only `asilmedia` while `uzmovi` and `anitoob` continue running; wired `target_duration_sec=extract_message_duration(video_msg)` into `_process_pipeline` -> `enrich_movie_smart` to block short-film TMDb matches.
3. **`@ANITOOBUZ_BOT` pagination, resume guard & title mapping:** Guarded `run_anitoob_anime` (`current_ep == 1`) against blindly accepting a resumed `20-qism` message as Episode 1; added `⚡ Tez yuklash` fallback, full `◀️`/`▶️`/`Oldingi`/`Ortga`/`Keyingi` button matching, response logging on `Kod #... topilmadi`, and added `Yugurening abadiyligi` (`tmdb_id: 294867`) + `Fate` mappings to `ANIME_TITLE_MAP`.

## Changed files
- `scraper/telethon_moderator_pipeline.py` - Inline fallback for `@UzmovieTV_Bot`, hour-level FloodWait parsing, `target_duration_sec` pass-through, `run_anitoob_anime` resume-episode guard + `Tez yuklash`/pagination fixes
- `scraper/catalog_worker.py` - Parse `soat`/`hour` flood cooldowns up to `18h` (`64800s`) without 1h cap
- `scraper/smart_enricher.py` - Added `yugurening abadiyligi`, `dunyo chetidagi shom`, `fate` entries to `ANIME_TITLE_MAP`
- `backend/tests/test_slice6_multisource_fixes.py` - 5 TDD tests covering all three sources and 17h flood parsing
- `STATE.md` - Recorded Slice 6 changes and verification evidence

## check output
```text
---RUFF=0---
All checks passed!

---ALEMBIC=0---
j0e1f2a3b4c5 (head)

---PYTEST Slice 6 + Core Guards---
26 passed, 2 warnings in 14.93s
(Suites: test_slice6_multisource_fixes.py, test_slice2_series_autopilot_guards.py,
 test_slice3_vision_and_translation.py, test_run_scraper_flood_wait.py,
 test_anime_duplicate_topic_upload_guard.py, test_series_duplicate_upload_guard.py)

---PYTEST Catalog Worker & Flood Guard---
15 passed, 1 warning in 1.53s

---BOT=0---
116 passed in 6.68s
```

## Risks and unknowns
- `@asilmediabot` session currently has an active 17-hour FloodWait on the user's account; `_SOURCE_COOLDOWN_UNTIL["asilmedia"]` is in-memory per Render process, so a fresh restart tries 1 item -> parses `17 soat` -> pauses `asilmedia` for up to 18h.
- Live test of `uzmovi` inline search + `anitoob` (`#22087`, `#21860`) requires deploying this commit to Render first.

## Concept to explain to the user
- **Per-Source Cooldown Isolation + Safe Inline Fallback:** Bitta donor bot (`asilmedia`) 17 soatlik flood limitiga tushganda faqat o'sha manbani vaqtincha uxlatib qolgan manbalarni (`uzmovi`, `anitoob`) to'xtatmaslik; sayt URL ID si mos kelmagan `@UzmovieTV_Bot` da esa nom + `Vision Gate` bilan himoyalangan inline qidiruvdan foydalanish.

## Next step
- Push Slice 6 to GitHub/Render and re-queue 1 `uzmovi` item + `#22087 Yugurening abadiyligi` to observe live ingestion once deployed.
