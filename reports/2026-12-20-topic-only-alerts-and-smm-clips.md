# Slice Report: 2026-12-20-topic-only-alerts-and-smm-clips

## What was done
1. Routed all SMM clip previews and approvals away from admin DM (`ADMIN_TELEGRAM_ID`) directly into the `smm cliplar` forum topic (`SMM_CLIPS_TOPIC_ID=10000`), attaching `SEMI_AUTO` inline approval buttons (`smm_approve`, `smm_publish`, `smm_reject`, `smm_recut`) inside the topic without duplicate delivery.
2. Routed all SMM/worker/pipeline alerts (`send_admin_alert`, `notify_admin_user`, `send_photo_to_user`) and user error reports (`reports.py` via `TelegramClient.send_message`/`send_video` `message_thread_id`) directly into the new `Botdagi Hatolar` topic (`BOT_ERRORS_TOPIC_ID=13514`) whenever `AUTO_TOPIC_CHAT_ID` (`-1003847632555`) is active.
3. Added RED/GREEN unit tests in `backend/tests/test_topic_alerts_and_smm_routing.py`, verified all SMM/report/bot suites, and updated `STATE.md`.

## Changed files
- `backend/app/core/config.py` - Added `SMM_CLIPS_TOPIC_ID=10000` and `BOT_ERRORS_TOPIC_ID=13514`.
- `scraper/smm_publishers/telegram_pub.py` - Extracted `_build_smm_preview_markup`, suppressed DM previews when topic routing is active, added `mode`/buttons to `send_smm_topic_clip`, and routed `send_admin_alert` to `Botdagi Hatolar`.
- `scraper/smm_worker.py` - Passed `mode=cfg.mode` to `send_smm_topic_clip` when topic-routed.
- `scraper/telegram_notifier.py` - Routed `notify_admin_user` and `send_photo_to_user` to `Botdagi Hatolar`.
- `backend/app/infrastructure/telegram/telegram_client.py` - Added `message_thread_id` support to `send_message` and `send_video`.
- `backend/app/api/v1/reports.py` - Passed `message_thread_id=settings.BOT_ERRORS_TOPIC_ID` when reporting to `AUTO_TOPIC_CHAT_ID`.
- `backend/tests/test_topic_alerts_and_smm_routing.py` - RED/GREEN tests covering topic defaults, alerts, SMM clips, `smm_worker`, notifier, and `TelegramClient`.

## check output
```text
$env:PYTHONPATH="."; backend\.venv\Scripts\ruff.exe check backend/app/core/config.py backend/app/infrastructure/telegram/telegram_client.py scraper/smm_publishers/telegram_pub.py scraper/smm_worker.py scraper/telegram_notifier.py backend/tests/test_topic_alerts_and_smm_routing.py
All checks passed!

pushd backend; .\.venv\Scripts\alembic.exe heads; popd
n4c5d6e7f8a9 (head)

backend\.venv\Scripts\pytest.exe backend/tests/test_topic_alerts_and_smm_routing.py backend/tests/test_smm_worker.py -q
38 passed, 1 warning in 50.29s

backend\.venv\Scripts\pytest.exe backend/tests/test_smm_pipeline_and_telegram_pub.py backend/tests/test_fix_f010_reports_system.py -q
24 passed, 2 warnings in 6.28s

backend\.venv\Scripts\pytest.exe bot/tests/ -q
134 passed in 15.17s
```

## Risks and unknowns
- Render A & Render B must have `AUTO_TOPIC_CHAT_ID=-1003847632555` set in their environment variables (otherwise topic routing falls back to DM/storage as a fail-safe). Note `BOT_ERRORS_TOPIC_ID=13514` and `SMM_CLIPS_TOPIC_ID=10000` already default cleanly in code, so no extra Render topic ID env var is strictly required unless topic IDs change.
- Pre-existing `F541` lint warning exists on untouched `backend/app/api/v1/reports.py:120`.

## Concept to explain to the user
- **Topic-Scoped Notification Bus (`message_thread_id`):** Xuddi kompaniyadagi hamma xabarlarni direktor shaxsiy telefoniga yubormasdan, hisobxona xatolarini "Xatolar" papkasiga, tayyor reklama roliklarini esa "SMM Kliplar" papkasiga ajratib tashlash kabi — admin DM toza qoladi va har bir bo'lim o'z topicida boshqariladi.

## Next step
- Confirm Render A and Render B have `AUTO_TOPIC_CHAT_ID=-1003847632555` configured so both bots/workers route all clips to `#10000` and errors to `#13514`.
