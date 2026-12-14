# Slice Report: 2026-12-14-uzmovi-reply-and-anitoob-prevision

## What was done
1. `@UzmovieTV_Bot` (`scraper/telethon_moderator_pipeline.py`, `_fetch_uzmovie_video`): `if clean_code.isdigit():` ichida qolib ketgan `has_uzmovie_reply` funksiyasi tashqariga chiqarilib `Yerosti` (`uzmovi_inline_2026_fde733ca0c`) dagi `UnboundLocalError` bartaraf etildi; inline `best_res.click` dan keyin javoblarni o'qish va `[🎬 Ko'rish]` / `episodes` tugmalarini bosish qo'shildi.
2. `AniToob` 1-qismli anime filmlar (`scraper/telethon_moderator_pipeline.py`, `run_anitoob_anime`): `verify_autopilot_media_vision` endi Topic ochish va video/poster yuklashdan **OLDIN** ishlaydi (`Agar Saitama...` vs `JJK 0` kabi chalkashlik guruhga tushmaydi; `+41/-43` diff <= 200).
3. `backend/tests/test_uzmovi_reply_and_anitoob_prevision.py` (3 ta TDD test), `STATE.md`, `docs/learned.md` va hisobot yangilandi.

## Changed files
- `scraper/telethon_moderator_pipeline.py` - Hoisted `has_uzmovie_reply`, added `[Ko'rish]` inline click handling, and moved single-movie AniToob Vision check before Topic creation
- `backend/tests/test_uzmovi_reply_and_anitoob_prevision.py` - Added 3 TDD tests covering `UnboundLocalError`, `[Ko'rish]` click, and pre-topic Vision abort
- `STATE.md`, `docs/learned.md`, `reports/2026-12-14-uzmovi-reply-and-anitoob-prevision.md` - Session protocol updates

## check output
```text
RED: pytest backend\tests\test_uzmovi_reply_and_anitoob_prevision.py -v -> 3 failed
GREEN: pytest test_uzmovi_reply_and_anitoob_prevision + test_donor_quota_uzmovi_inline_and_anime_guard + test_catalog_worker + test_bot_first_catalog_cascade -v -> 25 passed, 2 warnings in 2.81s
pytest bot\tests\ -q -> 122 passed in 6.34s
ruff check backend/tests/test_uzmovi_reply_and_anitoob_prevision.py -> All checks passed!
ruff check --select F821 scraper/telethon_moderator_pipeline.py -> All checks passed!
git diff --stat scraper/telethon_moderator_pipeline.py -> +41/-43
```

## Risks and unknowns
- Lokal kompyuterdan PostgreSQL ga `WinError 64` tarmoq reseti berayotgani sabab `Yerosti` (`needs_review` ga o'tgan bo'lsa) DB holatini Render B push/deploydan keyin tekshirish kerak bo'ladi.
- `run_anitoob_anime` da serial ko'p-qismli holatlarda har bir qism yuklangandan keyin `L4346` emas `L4420+` ep-vision tekshiruvidan o'tadi (`is_single_movie` uchun esa endi Topicdan oldin to'siladi).

## Concept to explain to the user
- **Pre-Topic Vision Verification & Unconditional Scope:** Tekshiruv funksiyasini faqat raqamli shox ichida qoldirmaslik va Vision Gate ni Telegram guruhga yuklashdan oldin qo'yish.
- **Analogy:** Xatni pochtaga tashlab yuborgandan keyin emas, konvertga solmasdan oldin ichidagi hujjat to'g'riligini tekshirish.

## Next step
- Foydalanuvchi tasdig'i bilan Slice 3 ni commit + `main` ga push qilish va Render B da `Manual Deploy` bosish.
