# Slice Report: 2026-12-07-smm-low-ram-ffmpeg-and-144-clip

## What was done
1. Eliminated peak RGBA Pillow + FFmpeg decode/encode memory spikes across `render_scene_hud_png`, `build_cinematic_filter_complex`, `render_vertical_clip`, `_transcribe_whisper_cf_uz`, and `render_rubric_reels_mp4` (`low_ram=True`: direct `(720, 1280)` canvas drawing, bilinear scaling without duplicate wide-frame scaling, `max_zones=1` foreground blur, pre-input `-threads 1 -filter_threads 1 -filter_complex_threads 1 -probesize 500000 -analyzeduration 500000`, `x264` lookahead cap `rc-lookahead=4:sync-lookahead=0:ref=1:bframes=0`, `-max_muxing_queue_size 128`, and `gc.collect()`).
2. Stopped the live `#143` (`Yigitlar S02E01`) Render OOM crash loop, rendered a verified audible `scene` replacement clip locally (`#144 Ob-havo farzandi`, `code=1022`, `clip_storage_message_id=6869`, `status=scheduled`) for the `11:00` slot, and added 3 TDD regression tests in `backend/tests/test_smm_clipper.py`.
3. Updated `STATE.md` and `docs/learned.md`.

## Changed files
- `scraper/smm_clipper.py` - Direct target-size HUD drawing, bilinear low-RAM filter graph, pre-input thread/probe limits, x264 lookahead caps, and GC cleanup
- `scraper/smm_pipeline.py` - Added `-threads 1 -probesize 500000 -analyzeduration 500000` to Whisper MP3 extraction FFmpeg call
- `scraper/smm_rubric_engine.py` - Added low-RAM pre-input thread/probe flags, bilinear scaling, x264 lookahead caps, and GC before final rubric encode
- `backend/tests/test_smm_clipper.py` - Added 3 TDD regression tests enforcing low-RAM HUD canvas size, scene FFmpeg flags, and rubric FFmpeg caps
- `STATE.md`, `docs/learned.md` - Updated verification ledger and low-RAM lookahead concept

## check output
```text
backend\.venv\Scripts\python.exe -m pytest backend/tests/test_smm_clipper.py backend/tests/test_smm_pipeline_and_telegram_pub.py backend/tests/test_smm_fast_scene_pipeline.py backend/tests/test_smm_fast_rubric_upgrade.py backend/tests/test_slice1_render_smm_stability.py -q
-> 60 passed, 1 warning in 15.82s

backend\.venv\Scripts\ruff.exe check scraper/smm_clipper.py scraper/smm_pipeline.py scraper/smm_rubric_engine.py backend/tests/test_smm_clipper.py
-> All checks passed!

alembic heads (from backend/)
-> l2a3b4c5d6e7 (head)

backend\.venv\Scripts\python.exe -m pytest bot/tests/ -q
-> 122 passed in 10.96s
```

## Risks and unknowns
- Render `512 MB` container hosts 5 services (`run.py`); extremely heavy 1080p HEVC/H264 inputs or `libass` font scanning could still challenge RAM under concurrent requests if traffic spikes during SMM rendering.
- `16:00` catalog auto-picking stays temporarily paused only until `git push` triggers the new Render build, then `auto_pick_from_catalog` is re-enabled.

## Concept to explain to the user
- **X264 Lookahead & Demuxer Probe Buffering (`low_ram` Bounding):** FFmpegning oldindan 5 MB tekshirishi va x264 ning 40+ kadrli lookahead navbatini 4 kadrgacha qisqartirish xotira cho'qqisini keskin pasaytiradi — kichik oshxonada 40 ta qozonni birga qo'ymay faqat navbatdagisini qo'lda ushlash kabi.

## Next step
- Push `feat/smm-autopilot` & `main`, re-enable `smm_settings.auto_pick_from_catalog = True`, and verify `#144 Ob-havo farzandi` publishes cleanly for the `11:00` slot.
