# Slice Report: SMM Bot-API Clip Restore Fallback on Render A

- **Date:** 2026-12-14
- **Goal:** Fix Make.com (`Instagram`/`Facebook`) `404` failures on `GET/HEAD /api/v1/smm/jobs/{id}/video` caused by Render A running without `SMM_TELEGRAM_STRING_SESSION`.
- **Changes (`backend/app/api/v1/smm.py` `+83/-26`):**
  - Added `_restore_clip_via_bot_api()` using `BOT_TOKEN` (`forwardMessage` inside `STORAGE_CHANNEL_ID` -> extract `video.file_id` -> `getFile` download -> `deleteMessage` cleanup) as fallback when Telethon session is absent/fails.
  - Added `backend/tests/test_smm_bot_restore.py`.
- **Verification:**
  - RED: `1 failed`; GREEN: `test_smm_bot_restore.py` (`1 passed in 0.85s`), `test_smm_bot_restore + test_smm_worker` (`31 passed in 17.45s`), `bot/tests/` (`122 passed in 4.47s`).
  - Lint & Alembic: `ruff check` -> `All checks passed!`; `alembic heads` -> `l2a3b4c5d6e7 (head)`.
- **Risks:**
  - Bot API `getFile` supports clips `<= 20 MB` (rendered 25–32s 720x1280 clips are typically `3–10 MB`, well within the cap).
  - YouTube Shorts still needs Production Google OAuth token renewal (`YouTube token HTTP 400`).
