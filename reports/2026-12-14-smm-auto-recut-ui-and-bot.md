# Slice Report: 2026-12-14-smm-auto-recut-ui-and-bot

## What was done
1. Refactored `POST /api/v1/smm/jobs/{job_id}/recut` with shared `_apply_recut` (`start_sec=0.0` default, clearing `clip_path`, `clip_storage_message_id`, `scheduled_at`, `error_message`, resetting `status='generating'`, `progress_pct=0`), and added `POST /api/v1/smm/bot/jobs/{job_id}/recut` protected by `_verify_bot_secret` and `_verify_bot_admin_user`.
2. Wired `smm_recut:{job_id}` (`🔄 Qayta kesish`) across `telegram_pub.py`, `bot/handlers/smm_admin.py`, and `bot/services/api_client.py`, plus added a one-click **`Auto AI`** (`start_sec: 0`) recut button in `admin-panel/app/smm/page.tsx`.
3. Added TDD tests in `backend/tests/test_smm_api.py` and `bot/tests/test_smm_admin.py` (failed RED first, then passed GREEN), and verified `admin-panel` `tsc` and Next.js production build.

## Changed files
- `backend/app/api/v1/smm.py` - `_apply_recut`, optional `SmmRecutRequest`, and `POST /bot/jobs/{job_id}/recut`.
- `bot/services/api_client.py` - Support `action="recut"` in `act_on_smm_job`.
- `bot/handlers/smm_admin.py` - Handle `smm_recut:{job_id}` admin callback.
- `scraper/smm_publishers/telegram_pub.py` - Add `🔄 Qayta kesish` button in `send_admin_smm_preview`.
- `admin-panel/app/smm/page.tsx` - Add `Auto AI` recut button (`start_sec: 0`) and clear stale `clip_path` optimistically.
- `backend/tests/test_smm_api.py` - Regression test for admin + bot Auto-AI recut endpoints.
- `bot/tests/test_smm_admin.py` - Test `smm_recut:7` callback dispatch.
- `STATE.md`, `docs/learned.md` - Slice 5 state and engineering note.

## check output
```text
.\backend\.venv\Scripts\python.exe -m pytest backend\tests\test_smm_api.py backend\tests\test_smm_pipeline_and_telegram_pub.py backend\tests\test_smm_ad_banner_and_subtitle_sync.py -v
-> 36 passed, 2 warnings in 3.87s

.\backend\.venv\Scripts\python.exe -m pytest bot\tests\ -q
-> 122 passed in 5.47s

.\backend\.venv\Scripts\python.exe -m ruff check backend\app\api\v1\smm.py backend\tests\test_smm_api.py bot\handlers\smm_admin.py bot\tests\test_smm_admin.py scraper\smm_publishers\telegram_pub.py
-> All checks passed!

npx tsc --noEmit (admin-panel) -> 0
npm --prefix admin-panel run build -> Compiled successfully, 23/23 routes, exit 0
alembic heads -> l2a3b4c5d6e7 (head)
```

## Risks and unknowns
- Render A (`/api/v1/smm/...` + Telegram bot) and Vercel (`admin-panel`) auto-deploy on push to `main`; Render B needs Manual Deploy only if worker code changes (worker already uses `start_sec <= 0` from `3e991fb`).
- Direct Windows -> Supabase TCP connections still drop on TLS handshake (`WinError 10054`), so triggering recut on `#75` should be done via Admin Panel (`Auto AI` button) after push/deploy.

## Concept to explain to the user
- **Umumiy Auto-AI Recut holatini tozalash (`_apply_recut`):** Qayta kesishda `start_sec=0.0` bilan birga eski `clip_path`, `clip_storage_message_id` va `scheduled_at` ham tozalanishi shart, aks holda admin panel yoki worker eski reklama chiqqan klipni qayta ko'rsatishi/yuklashi mumkin.

## Next step
- Push Slice 5 to `origin/main` upon user approval (deploys Render A + Bot + Vercel `admin-panel`), then click **`Auto AI`** on clip `#75` in `/smm`.
