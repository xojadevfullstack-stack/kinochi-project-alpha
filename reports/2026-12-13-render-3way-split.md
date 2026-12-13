# Slice Report: Multi-Render 3-Way Service Split (`run.py`)

- **Date:** 2026-12-13
- **Goal:** Split the monolithic 5-task `run.py` Render deployment into 3 isolated Render services (`api_bot`, `catalog`, `smm`) using env role presets and a DB-free minimal `/health` server for Free Web Service workers.
- **Changes:**
  - `run.py` (`+137/-15`): Added `SERVICE_ROLE_PRESETS`, `resolve_runtime_flags()`, `start_worker_health_server()`, `run_worker_health_server()`, and `worker_keep_alive()`; skipped `BACKEND_API_URL` localhost patching when `RUN_API=false`; spawned only enabled tasks.
  - `backend/tests/test_run_service_roles.py`: Added 9 unit tests covering default backward compatibility, all 5 role presets, explicit `RUN_*` overrides, invalid role rejection, live TCP `/health` + `HEAD /` + `404` checks, and Render worker `DB_POOL_SIZE=2` verification.
- **Verification:**
  - RED: `8 failed, 1 passed` before implementing `run.py` helpers.
  - GREEN: `pytest backend/tests/test_run_service_roles.py -v` -> `9 passed in 0.62s`.
  - Lint: `ruff check run.py backend/tests/test_run_service_roles.py` -> `All checks passed!`.
  - Migrations: `alembic heads` -> `l2a3b4c5d6e7 (head)`.
- **Risks:**
  - Worker services on Render Free Web Service still require external HTTP ping every 10–14 min if Render blocks self-ping during sleep.
  - `TELETHON_SESSION` (Catalog) and `SMM_SESSION_STRING` (SMM) must not reuse the exact same Telegram session string concurrently.
