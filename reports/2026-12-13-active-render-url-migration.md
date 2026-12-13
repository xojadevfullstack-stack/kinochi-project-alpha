# Slice Report: Active Render A Domain Migration & `/api/v1` Normalization

- **Date:** 2026-12-13
- **Goal:** Remove stale `kinochi-project-alpha-9g6j.onrender.com` hardcodes/rewrites pointing traffic back to the throttled Render account and normalize missing `/api/v1` suffixes in frontend API clients.
- **Changes (`+21/-20`):**
  - `website/lib/api.ts`, `admin-panel/lib/api.ts`, `admin-panel/next.config.mjs`: Updated `PROD_API_URL` to `https://kinochi-project-alpha.onrender.com/api/v1`, removed stale `.replace(...)` redirect to `-9g6j`, added `/api/v1` suffix normalization.
  - `backend/app/api/v1/posters.py`, `backend/app/api/v1/smm.py`, `bot/services/api_client.py`, `scraper/smm_pipeline.py`, `scraper/smm_worker.py`: Updated fallback `PUBLIC_API_BASE_URL` / `bot-login` URLs to `https://kinochi-project-alpha.onrender.com`.
  - `backend/tests/test_active_render_url.py`: Added 3 regression checks.
- **Verification:**
  - RED: `3 failed`; GREEN: `pytest backend/tests/test_active_render_url.py backend/tests/test_run_service_roles.py` -> `12 passed in 1.08s`.
  - Bot tests: `bot/tests/` -> `122 passed in 4.91s`.
  - Lint & Alembic: `ruff check` & `F821` -> `All checks passed!`; `alembic heads` -> `l2a3b4c5d6e7 (head)`.
  - Frontend builds: `admin-panel` (`23/23 routes`, `ADMIN_BUILD_EC=0`) & `website` (`31/31 routes`, `WEB_BUILD_EC=0`).
- **Risks:**
  - Existing DB `poster_url` rows stored while `-9g6j` was active may still contain the retired hostname until migrated or backfilled.
