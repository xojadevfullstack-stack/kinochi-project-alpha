# Slice Report: 2026-12-16-catalog-cleanup-and-requeue

## What was done
1. Executed a hybrid (DB structural + metadata/TMDb + previous Vision/batch reports) read-only audit across all `117` movies, `136` series, `3,282` episodes, `1,805` `ingest_items`, and `307` `rejected_items`.
2. Purged confirmed corrupted/mismatched media atomically from PostgreSQL, Telegram Forum Topics, and Redis cache (`5` movies: `M#836, 848, 849, 850, 941`; `25` series: `S#1017, 1019, 1029, 1030, 1032, 1036, 1042, 1054, 1058, 1059, 1061, 1071, 1073, 1074, 1076, 1080, 1092, 1094, 1095, 1098, 1101, 1118, 1161, 1168, 1169` + `25` `series_sources`; `6` surgical mismatched episodes in `S#1001, 1003, 1004`; `24` `smm_clip_jobs`; `1` `channel_announcements`; `28/28` Telegram forum topics via Bot API `deleteForumTopic`; `14/232` Storage channel messages `<48h`).
3. Re-queued `222` recoverable items (`14` direct replacements/dangling at `priority=25`, `12` `anitoob` `failed`, `152` `asilmedia` flood/transient `failed`, `44` `uzmovi` `tg_inline://` `failed`), bumped `15` already-queued replacements to `priority=25`, linked `3` dangling `published` rows to `S#1135/1155/1173`, and updated `STATE.md` and `docs/learned.md`.

## Changed files
- `STATE.md` - Recorded post-cleanup DB counts, Telegram purge results, re-queued `ingest_items` totals, and verification outputs.
- `docs/learned.md` - Documented hybrid cascade purge, `cross_source_conflict` unblocking, and Bot API 48h `deleteMessage` limit.
- `reports/2026-12-16-catalog-cleanup-and-requeue.md` - Recorded cleanup summary, verification outputs, and remaining risks.

## check output
```text
TELEGRAM_DONE: topics_deleted=28/28 (warn=0), storage_msgs_deleted=14/232 (warn=218)
DB_DELETED: smm=24, ann=1, eps=6, series=25, series_sources=25, movies=5, rejected=0
DB_REQUEUED: direct_reset=14, bumped=15, anitoob_fail=12, asilmedia_fail=152, uzmovi_inline_fail=44
CACHE_FLUSHED: ok
POST_MOVIES: 112, POST_SERIES: 111, POST_SEASONS: 154, POST_EPISODES: 3072
POST_INGEST_BY_STATUS: {'queued': 1442, 'failed': 224, 'needs_review': 72, 'rejected': 26, 'already_exists': 23, 'published': 18}
ORPHAN_EMPTY_SEASONS: 0, LEFTOVER_TARGETS: movies=0, series=0, episodes=0

$ cd backend && ..\backend\.venv\Scripts\alembic.exe heads
l2a3b4c5d6e7 (head)

$ .\backend\.venv\Scripts\ruff.exe check backend/tests/test_autopilot_vision_gate.py backend/tests/test_slice10_universal_topic_guard.py backend/tests/test_catalog_worker.py
All checks passed!

$ .\backend\.venv\Scripts\pytest.exe backend/tests/test_catalog_worker.py backend/tests/test_autopilot_vision_gate.py backend/tests/test_slice10_universal_topic_guard.py -q
34 passed, 4 warnings in 11.43s

$ $env:PYTHONPATH="."; .\backend\.venv\Scripts\pytest.exe bot/tests/ -q
129 passed in 13.62s

LIVE Render API:
/health -> 200 {"status":"healthy","service":"MediaPlus",...}
/api/v1/movies/836,848,849,850,941 -> 404
/api/v1/series/1017,1030,1036,1061 -> 404
```

## Risks and unknowns
- `218` legacy (`>48h` old) Storage channel (`-1003762157591`) messages returned `HTTP 400: Bad Request: message can't be deleted` via Bot API; deleting those historical files requires a Telethon Userbot run during a maintenance window without concurrent Render Telethon usage (`AuthKeyDuplicatedError` guard).
- `14` healthy multi-episode series still have minor internal `EPISODE_GAPS` (`S#1002, 1005, 1021, 1025, 1035, 1037, 1043, 1057, 1108, 1115, 1122, 1124, 1133, 1159`) and `24` `asilmedia` site-only `failed` + `196` legacy `uzmovi.net` `failed` items were intentionally left `failed` so bots do not burn quota on dead site-only links.
- Note on live `/api/v1/series/{id}`: IDs `1101`, `1161`, `1168`, `1169` return `200` on Render only because the endpoint falls back to matching episode `short_code` (`1101..1169` belong to episodes of other intact series like `S#999`), while `series.id` rows themselves are `0` in DB.

## Concept to explain to the user
- **Cascade Purge (`DB + Forum Topic + SMM + Cache`) va Bot API 48 soat chegarasi**: Buzilgan kontentni bazadan o'chirish bilan birga Telegramdagi forum topikni (`deleteForumTopic`) va `cross_source_conflict` to'siqlarini yechmasak Avtopilot yangi manbadan yuklay olmaydi; lekin Bot API `48` soatdan eski Storage xabarlarini o'chira olmagani uchun eski fayllar Userbot orqali alohida tozalanishi kerak.

## Next step
- Push local hotfixes (`Slice 9 + home-bundle`) and monitor Autopilot `queued` (`1,442`) processing once `@asilmediabot` daily limit resets; optionally purge the `218` legacy Storage channel messages via Userbot in a maintenance window.
