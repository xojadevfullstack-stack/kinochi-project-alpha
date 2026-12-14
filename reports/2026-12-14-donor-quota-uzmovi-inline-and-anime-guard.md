# Slice Report: 2026-12-14-donor-quota-uzmovi-inline-and-anime-guard

## What was done
1. `@asilmediabot` kvota himoyasi (`scraper/telethon_moderator_pipeline.py`): `extract_quality_ladder(..., prefer_max_rank=720)` orqali `720p -> 480p -> 360p` ustuvorligi qo'shildi (`>720p` faqat `<=720p` tugmalar umuman bo'lmagandagina olinadi) hamda `_parse_button_size_mb` bilan `> max_file_size_mb` tugmalar bosishdan oldin o'tkazib yuborildi (`1 kino = 1 video` so'rovi).
2. `@UzmovieTV_Bot` `tg_inline://` va DB flood cooldown (`scraper/telethon_moderator_pipeline.py`, `scraper/catalog_worker.py`): `_fetch_video` dagi `L5875` `no_exact_code` to'sig'i `tg_inline://` bot-inline elementlari uchun ochildi (oddiy M3 sayt slug guard saqlangan); `_hydrate_source_cooldowns_from_db` Render restartidan keyin ham `ingest_items` dagi flood timerini tiklaydi; `run_catalog_worker_tick` `anime > target * 1.5` paytida `anitoob` fallbackini yopadi (`+89/-10` prod diff <= 200).
3. TDD testlar (`backend/tests/test_donor_quota_uzmovi_inline_and_anime_guard.py`), `STATE.md`, `docs/learned.md` va hisobot yangilandi.

## Changed files
- `scraper/telethon_moderator_pipeline.py` - Added `_parse_button_size_mb`, `prefer_max_rank=720` ladder order, pre-click size filtering, and `tg_inline://` pass-through in `_fetch_video`
- `scraper/catalog_worker.py` - Added `_hydrate_source_cooldowns_from_db` and `allow_anime_source` over-cap guard in `run_catalog_worker_tick`
- `backend/tests/test_donor_quota_uzmovi_inline_and_anime_guard.py` - Added 4 TDD tests covering quality cap, oversized skip, `tg_inline://`, DB cooldown, and anime guard
- `STATE.md`, `docs/learned.md`, `reports/2026-12-14-donor-quota-uzmovi-inline-and-anime-guard.md` - Session protocol documentation updates

## check output
```text
RED: pytest backend\tests\test_donor_quota_uzmovi_inline_and_anime_guard.py -v -> 4 failed
GREEN: pytest backend\tests\test_donor_quota_uzmovi_inline_and_anime_guard.py backend\tests\test_catalog_worker.py backend\tests\test_bot_first_catalog_cascade.py backend\tests\test_video_verifier_progressive_and_queue_fairness.py backend\tests\test_k8s_resource_limits.py -v -> 29 passed, 3 warnings in 4.03s
pytest backend\tests\test_autopilot_rebuild.py -k "not test_pipeline_m1_m2_no_db_write" -v -> 9 passed, 1 deselected in 5.78s
pytest bot\tests\ -q -> 122 passed in 6.05s
ruff check scraper/catalog_worker.py backend/tests/test_donor_quota_uzmovi_inline_and_anime_guard.py -> All checks passed!
ruff check --select F821 scraper/telethon_moderator_pipeline.py scraper/catalog_worker.py backend/tests/test_donor_quota_uzmovi_inline_and_anime_guard.py -> All checks passed!
alembic heads -> l2a3b4c5d6e7 (head)
```

## Risks and unknowns
- `@asilmediabot` da jonli `30 ta/kun` flood kutishi (`~11 soat 59 daqiqa`) tugamaguncha bot video bermaydi; deploydan keyin esa `Dovud` (`#360202`) qayta urilmaydi va har kino uchun faqat `720p` (yoki pastrog'i) so'raladi.
- Make.com da `Kot Bich` akkauntida faqat `Insights/Stats` scenario'lari (`7280547`, `7280357`) bor va Dec 11/13/14 kreditlari `0` — demak `MAKE_WEBHOOK_URL` ulangan 2-Make.com akkaunti tekshirilishi kerak.

## Concept to explain to the user
- **Katta hajmni oldindan filtrlash va DB-barqaror Cooldown (`prefer_max_rank=720` + `_hydrate_source_cooldowns_from_db`):** `@asilmediabot` da avval `1080p` bosib limit yoqish o'rniga darhol `720p -> 480p -> 360p` olish va flood vaqtini bazadan tiklab, Render qayta yonganda ham botni bezovta qilmaslik.
- **Analogy:** Kuniga 30 ta non beradigan novvoyxonadan avval katta non olib "sig'mas ekan" deb o'rtachasini olish (2 ta hisoblanadi!) o'rniga darhol o'rtachasini olish, va novvoyxona yopilgan soatni daftarga yozib qo'yib qaytib urmaslikka o'xshaydi.

## Next step
- Foydalanuvchi tasdig'i bilan Slice 1 ni commit/push qilib Render B da deploy qilish, `uzmovi_inline_*` dagi `needs_review` elementlarni `queued` ga qaytarish va Slice 2 (SMM backfill + Make.com 2-akkaunt + YouTube OAuth) ga o'tish.
