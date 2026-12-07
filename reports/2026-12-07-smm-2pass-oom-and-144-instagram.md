# Slice Report: 2026-12-07-smm-2pass-oom-and-144-instagram

## What was done
1. Isolated `512 MB` Render RAM peaks without removing any clip features (`HUD`, `Cover`, `ASS`, `loudnorm`, `Whisper`, `OpenCV`): added `ENV MALLOC_ARENA_MAX=2` in `Dockerfile`, `_trim_os_memory()` (`gc.collect()` + Linux `libc.so.6 malloc_trim(0)`) across `smm_clipper.py`, `smm_scene_scorer.py`, and `smm_rubric_engine.py`, plus 2-pass sequential FFmpeg in `render_vertical_clip(low_ram=True)` (`116.4 MB` peak vs `151.1 MB` single-pass in local 1080p benchmark) so 1080p decoding/`boxblur`/`loudnorm` never co-reside in RAM with `HUD`/`libass`/`cover` overlays.
2. Added `force_publish` override handling for `#144` (`#54 Ob-havo farzandi`) on Instagram in `smm_worker.py` (`process_publish_job`) so Render dispatches `#144` to Instagram without touching Telegram/YouTube/TikTok/Facebook (`published`) and without weakening automatic `smm_policy_gate` rules.
3. Added 2 TDD tests (`test_smm_clipper.py`, `test_slice1_render_smm_stability.py`), updated `STATE.md` and `docs/learned.md`.

## Changed files
- `Dockerfile` - Added `MALLOC_ARENA_MAX=2` to prevent multi-arena glibc RSS bloat in 512MB container
- `scraper/smm_clipper.py` - Added `_trim_os_memory()`, `_run_ffmpeg_render()`, and 2-pass sequential low-RAM render path
- `scraper/smm_scene_scorer.py` - Wrapped `cv2.VideoCapture` in `try/finally` with `CAP_PROP_BUFFERSIZE=1` and `_trim_os_memory()`
- `scraper/smm_rubric_engine.py` - Replaced bare `gc.collect()` with `_trim_os_memory()` before final rubric encode
- `scraper/smm_worker.py` - Added `force_publish` single-platform Instagram override in `process_publish_job`
- `backend/tests/test_smm_clipper.py`, `backend/tests/test_slice1_render_smm_stability.py` - Added 2 TDD regression tests
- `STATE.md`, `docs/learned.md` - Updated verification results and 2-pass/malloc_trim concept

## check output
```text
backend\.venv\Scripts\python.exe -m pytest backend/tests/test_smm_clipper.py backend/tests/test_slice1_render_smm_stability.py backend/tests/test_smm_policy_gate.py backend/tests/test_smm_scene_scorer.py backend/tests/test_smm_pipeline_and_telegram_pub.py backend/tests/test_smm_fast_scene_pipeline.py backend/tests/test_smm_fast_rubric_upgrade.py backend/tests/test_smm_worker.py -q
-> 128 passed, 1 warning in 27.90s

backend\.venv\Scripts\ruff.exe check scraper/smm_clipper.py scraper/smm_worker.py scraper/smm_scene_scorer.py scraper/smm_rubric_engine.py backend/tests/test_smm_clipper.py backend/tests/test_slice1_render_smm_stability.py
-> All checks passed!

alembic heads (from backend/)
-> l2a3b4c5d6e7 (head)

backend\.venv\Scripts\python.exe -m pytest bot/tests/ -q
-> 122 passed in 7.95s
```

## Risks and unknowns
- Render's `#144 -> Instagram` retry relies on Render's `MAKE_WEBHOOK_URL` / Meta Graph API succeeding once deployed.
- Extremely high-bitrate HEVC sources could still pressure `512 MB` RAM under simultaneous web traffic; if observed on Render logs after deploy, the next step would be isolating `cv2.VideoCapture` window scoring into a short-lived subprocess.

## Concept to explain to the user
- **2-Pass Sequential FFmpeg & `malloc_trim(0)`:** Og'ir yukni ikki kichik aravada ketma-ket o'tkazish va har bosqichdan keyin bo'shagan C++ xotirasini darhol OS yadrosiga qaytarish xuddi bir xil mahsulotni ko'prikni sindirmasdan yetkazib berishga o'xshaydi.

## Next step
- Push to `main`, trigger `#144 -> Instagram` (`force_publish: true`), re-enable `auto_pick_from_catalog = true`, and monitor Render deploy + `#144` Instagram publish status.
