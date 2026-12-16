# Slice Report: 2026-12-16-taps-support-integration

## What was done
1. Restored the `Sovg'a` (`/support`) donation page, Admin Panel form, backend DB/API, and Telegram Stars `/start stars` handler onto `feat/support-taps` with linear Alembic migration `n4c5d6e7f8a9`.
2. Connected Taps payment page (`https://taps.so/mediaplusofficialbot`) as primary CTA and live OBS goal widget (`taps_widget_url` via `TAPS_WIDGET_URL` / Admin Panel, validated by URL allowlist) without committing secrets/tokens in git.
3. Verified all backend, bot, website, and admin-panel automated checks and updated `STATE.md`.

## Changed files
- `backend/alembic/versions/n4c5d6e7f8a9_add_support_settings_table.py` - Linear idempotent migration adding `support_settings` with `taps_donate_url` and `taps_widget_url`
- `backend/app/infrastructure/db/models/support.py` - Added `taps_donate_url` and `taps_widget_url` ORM fields
- `backend/app/api/v1/support.py` - Validated & serialized `taps_donate_url` and `taps_widget_url`
- `backend/tests/test_support_api.py` - Tested Taps defaults, admin update, and unsafe scheme rejection
- `website/app/support/page.tsx` - Merged `taps_donate_url` default and `process.env.TAPS_WIDGET_URL` fallback
- `website/components/support/SupportClientView.tsx` - Added Taps primary CTA (`Payme • Click • Uzum • Karta`) and safe `isSafeTapsWidgetUrl` iframe
- `website/tests/supportPage.test.mjs` - Verified Taps CTA, iframe guard, and zero token leak in repo
- `admin-panel/app/support/page.tsx` - Added `taps_donate_url` and `taps_widget_url` admin fields

## check output
```text
backend pytest (test_support_api.py): 4 passed, 2 warnings in 6.31s
ruff check: All checks passed!
alembic heads: n4c5d6e7f8a9 (head)
bot pytest (bot/tests/): 134 passed in 22.17s
website node --test: 44/44 passed
website tsc --noEmit & lint: 0 errors
admin-panel tsc --noEmit: 0 errors
```

## Risks and unknowns
- Local `website` dev server loads `TAPS_WIDGET_URL` from ignored `.env.local`; Render backend does not yet have `/api/v1/support` or `n4c5d6e7f8a9` deployed until `feat/support-taps` is merged/pushed.
- `pro.taps.so/w/goals` renders with a light card style; wrapped cleanly in a bright container on `#09090B`.

## Concept to explain to the user
- **Widget Allowlist (`isSafeTapsWidgetUrl`) & Env Isolation:** Begona `iframe` manzillarini bloklash xuddi do'konga faqat muhrlangan rasmiy kassa terminalini qo'yishga o'xshaydi — begona script kiritilmaydi, token esa kodda emas, mahalliy `.env.local` / Admin Panelda saqlanadi.

## Next step
- Review `/support` on `http://localhost:3099/support` and decide whether to merge/push `feat/support-taps` to `main` and add `TAPS_WIDGET_URL` via Admin Panel after deploy.
