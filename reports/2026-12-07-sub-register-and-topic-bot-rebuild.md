# Slice Report: 2026-12-07-sub-register-and-topic-bot-rebuild

## What was done
1. Added fail-open hourly-cached `_ensure_user_registered` inside `SubscriptionMiddleware` (`bot/middlewares/subscription_check.py`) plus `register_user` fallback inside `check_subscription_callback` (`bot/handlers/check_sub.py`), ensuring new bot users are recorded in `public.users` even when blocked at the mandatory channel gate (`@MediaPlusOfficial`). Verified live Render `/api/v1/auth/public-config` returns `"bot_username":"MediaPlusOfficialBot"` matching `smm_settings.bot_username = '@MediaPlusOfficialBot'` (while `@kinochi_mvp_bot` is `"MediaPlusBot-Yo'naltiruvchi"`).
2. Extracted shared topic rebuild plan/commit helpers and added `rebuild_series_topic_via_bot_api` in `scraper/topic_order_guard.py` using Bot API `createForumTopic` + `copyMessage` + rollback `deleteForumTopic` (0 Telethon conflict).
3. Executed live ordered topic rebuilds for `S#1054` (*Mob Psycho 100*, `topic 6451 -> 12238`, `2` episodes `1..2`) and `S#1065` (*Arra odam*, `topic 6526 -> 12244`, `12` episodes `1..12`) and verified post-rebuild `series_sources` in live DB.

## Changed files
- `bot/middlewares/subscription_check.py` - Throttled fail-open user registration before mandatory-channel blocking
- `bot/handlers/check_sub.py` - Also refresh/register user when verifying channel subscription
- `bot/tests/test_subscription_fail_open.py` - TDD regression test (`test_subscription_registers_unsubscribed_user_before_blocking`)
- `scraper/topic_order_guard.py` - Shared rebuild plan/commit helpers + `rebuild_series_topic_via_bot_api`
- `backend/tests/test_slice10_universal_topic_guard.py` - TDD test (`test_rebuild_series_topic_via_bot_api_copies_in_order_and_rolls_back_on_error`)
- `STATE.md`, `docs/learned.md` - Session tracking and concept notes updated

## check output
```text
.\backend\.venv\Scripts\python.exe -m pytest backend\tests\test_slice10_universal_topic_guard.py backend\tests\test_slice9_gap_fill_and_smm_resilience.py backend\tests\test_poster_backfill_pacing_and_uzbek_titles.py -v
-> 17 passed, 3 warnings in 14.43s

.\backend\.venv\Scripts\python.exe -m ruff check scraper\topic_order_guard.py backend\tests\test_slice10_universal_topic_guard.py bot\middlewares\subscription_check.py bot\handlers\check_sub.py bot\tests\test_subscription_fail_open.py
-> All checks passed!

$env:PYTHONPATH=".;bot"; .\backend\.venv\Scripts\python.exe -m pytest bot\tests\ -q
-> 122 passed in 6.53s

cd backend; .\.venv\Scripts\alembic.exe heads
-> l2a3b4c5d6e7 (head)
```

## Risks and unknowns
- Render `bot` container only picks up `SubscriptionMiddleware` changes after automatic deploy of this commit (`main`). Until then, unsubscribed new visitors on Render are only registered once they subscribe and run `/start`.
- Local `.env` `BOT_TOKEN` (`@kinochi_mvp_bot`) differs from Render `BOT_USERNAME` (`MediaPlusOfficialBot`); because `@kinochi_mvp_bot` holds `can_manage_topics: true` in `-1003847632555` and admin rights in `STORAGE_CHANNEL_ID`, `copyMessage` worked identically on Telegram servers.

## Concept to explain to the user
- **Pre-Gate Registration + Bot API `copyMessage` Rebuild:** Foydalanuvchini kanal tekshiruvidan oldin DBga yozib qo'yish va Telegram forum topiklarini faol Telethon sessiyasini uzmasdan Bot API `copyMessage` bilan tartiblab qayta yig'ish.

## Next step
- Render deployidan keyin `S#1092` (*86: Sakson olti*) yangi o'zbekcha posteri va yangi foydalanuvchilar sonining o'sishini kuzatish.
