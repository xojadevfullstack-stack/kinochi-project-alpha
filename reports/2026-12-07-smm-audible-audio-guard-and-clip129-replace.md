# Slice Report: 2026-12-07-smm-audible-audio-guard-and-clip129-replace

## What was done
1. Tightened `render_vertical_clip` and added `_verify_audible_audio_track` in `scraper/smm_clipper.py` so clips without an output audio stream (`-map 0:a?` on video-only sources) or with pure digital silence (`max_volume <= -65.0 dB` via FFmpeg `volumedetect`) fail closed before upload/publish.
2. Removed silent published job `#129` (*Mashaqqatlar sari S01E01*) from `@MediaPlusOfficial` (`deleteMessage msg=60 -> 200 ok`) and marked `#129` `status='failed'` in live PostgreSQL so today's `11:00` publish slot immediately reopens for the next rendered clip (`#142` *Monster* queued/generating on Render). (Note: YouTube token locally returned HTTP 400 and TikTok/FB lack automated delete hooks here, so those external copies remain if not removed manually.)
3. Added TDD regression test `test_render_vertical_clip_raises_on_muted_or_missing_audio_stream` in `backend/tests/test_smm_clipper.py`.

## Changed files
- `scraper/smm_clipper.py` - Unconditional output audio stream check + `_verify_audible_audio_track` (`volumedetect`)
- `backend/tests/test_smm_clipper.py` - TDD regression test (`RED -> GREEN`) for video-only and silent-track MP4 rejection
- `STATE.md`, `docs/learned.md` - Session tracking and concept notes updated

## check output
```text
.\backend\.venv\Scripts\python.exe -m pytest backend\tests\test_smm_clipper.py backend\tests\test_smm_worker.py backend\tests\test_smm_fast_scene_pipeline.py -v
-> 56 passed, 1 warning in 21.20s

.\backend\.venv\Scripts\python.exe -m pytest backend\tests\test_smm_pipeline_and_telegram_pub.py -q
-> 19 passed, 1 warning in 2.27s

.\backend\.venv\Scripts\python.exe -m ruff check scraper\smm_clipper.py backend\tests\test_smm_clipper.py
-> All checks passed!

$env:PYTHONPATH=".;bot"; .\backend\.venv\Scripts\python.exe -m pytest bot\tests\ -q
-> 122 passed in 7.97s

cd backend; .\.venv\Scripts\alembic.exe heads
-> l2a3b4c5d6e7 (head)
```

## Risks and unknowns
- YouTube (`fjfDgl9tjJ8`), TikTok (`6b164bc9087773d55764683e`), and Facebook copies of silent `#129` were not auto-deleted (`YT TOKEN HTTP: 400` locally; no delete endpoint wired for TikTok/FB), so only Telegram `@MediaPlusOfficial` `msg=60` and DB `daily_cnt` were cleared cleanly.
- Render will restart `#142` (*Monster*, `[1/2]`) cleanly when deploying this commit and publish it immediately into the reopened `11:00` slot once rendering finishes.

## Concept to explain to the user
- **Post-Render `Output #0` Stream Check + `volumedetect` Guard:** `-map 0:a?` tufayli ovoz treksiz yoki raqamli jim (`anullsrc`, `<= -65 dB`) chiqadigan MP4 larni `volumedetect` bilan aniqlab yuklashdan oldin to'xtatish.

## Next step
- Render deployidan keyin `#142` (*Monster*) klippining ovozli tayyorlanishi va `11:00` o'rniga barcha tarmoqlarga nashr qilinishini tasdiqlash.
