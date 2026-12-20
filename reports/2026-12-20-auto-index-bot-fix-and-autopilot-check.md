# Slice Report: 2026-12-20-auto-index-bot-fix-and-autopilot-check

## What was done
1. Audited Movie `#1035` (`Birinchi qasoskor`, `topic=13610` in `-1003847632555`) and live Render A/B bots: confirmed Render A already runs `@MediaPlusOfficialBot` (`bot_alive: true`, created topic `13610`), while local `.env` files hold the deleted `401` token and Render auto-index requires `AUTO_CONTENT_ENABLED=true`, `AUTO_INDEX_DRY_RUN=false`, `AUTO_INDEX_ALLOWED_CHAT_IDS=-1003847632555`, and `SCRAPER_ACCOUNT_IDS`.
2. Fixed 3 code blockers in `bot/`: bypassed `SubscriptionMiddleware` for non-private chats (`supergroup`/`group` topic uploads), extended `extract_media_info` in `bot/handlers/auto_index.py` to accept video `document` extensions (`.mp4/.mkv/.mov/.avi/.webm/.m4v`), and added clear topic replies on HTTP `400` Admission Gate rejections instead of silent returns.
3. Audited Render B (`catalog` worker): found `@asilmediabot` is in a `781`-minute flood cooldown (`2026-12-20 05:32:29Z -> ~18:33:29Z`), `anitoob` is throttled by `anime_over_cap` (`29.9%` vs `15%`), fixed live `ingest_items #535467` (`year=2046` -> `2004`, title `'2046'`), and clamped `IngestService.get_highest_queued_year` to `<= current_year + 1`.

## Changed files
- `bot/middlewares/subscription_check.py` - Bypass mandatory subscription checks on non-private `Message` events.
- `bot/handlers/auto_index.py` - Support video `document` files by extension and reply with Admission Gate 400 rejection details in the topic.
- `backend/app/application/ingest_service.py` - Remove shadowed duplicate `get_highest_queued_year` and enforce `max_year <= current_utc_year + 1`.
- `bot/tests/test_auto_index_fixes.py` - Added 3 RED/GREEN regression tests for supergroup bypass, `.mkv` document acceptance, and 400 reply behavior.
- `backend/tests/test_forward_two_sources_year_cascade.py` - Added `test_get_highest_queued_year_ignores_bogus_future_years`.
- `STATE.md`, `docs/learned.md`, `reports/2026-12-20-auto-index-bot-fix-and-autopilot-check.md` - Session tracking and report.

## check output
```text
bot/tests/: 137 passed in 9.23s
backend/tests/ (5 autopilot/bootstrap suites): 47 passed, 3 warnings in 6.40s
ruff check --select F821,E9,F823: All checks passed!
alembic heads: o5d6e7f8a9b0 (head)
git diff --stat (3 prod files): +48/-21 lines
```

## Risks and unknowns
- Render A environment variables (`AUTO_CONTENT_ENABLED=true`, `AUTO_INDEX_DRY_RUN=false`, `AUTO_INDEX_ALLOWED_CHAT_IDS=-1003847632555`, `SCRAPER_ACCOUNT_IDS`) cannot be inspected from local shell without a Render API key; if unset, Render A will still ignore/dry-run topic videos even after deploy.
- Telegram `document` uploads without video `duration` metadata (`msg.video is None`) will still fail `final_check` (`duration_missing`) until uploaded as streamable `video` (now clearly reported in the topic).
- Once `@asilmediabot`'s cooldown lifts (~`23:33` Tashkent), `anitoob` will remain paused unless anime catalog share drops below `15%` or fallback logic changes later.

## Concept to explain to the user
- **Supergroup Middleware Izolyatsiyasi va Yil Chegarasi (`<= current + 1`):** Majburiy obuna devori faqat shaxsiy (`private`) chatga ishlaydi (superguruh admin videolari bloklanmaydi), navbat yil kaskadi esa `"2046"` kabi nomdan xato tushgan yilni tashlab `2026 -> 2025` tartibini saqlaydi.
- **Analogy:** Do‘kon kirishidagi chipta nazoratchisini orqa yuk eshigiga qo‘ymaslik (yuk mashinalarini ushlab qolmasligi uchun) va omborda *"2046"* nomli eski kitobni *"2046-yilgi"* deb navbat boshiga qo‘ymaslik kabi.

## Next step
- Push changes to `main`, redeploy Render A & B, verify Render A auto-index env vars (`AUTO_CONTENT_ENABLED`, `AUTO_INDEX_DRY_RUN`, `AUTO_INDEX_ALLOWED_CHAT_IDS`, `SCRAPER_ACCOUNT_IDS`), and re-drop `Birinchi qasoskor` (`#1035`) video into topic `13610` as a streamable video.
