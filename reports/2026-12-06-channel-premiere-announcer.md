# Slice Report: 2026-12-06-channel-premiere-announcer

## What was done
1. TMDb `get_details` (`tmdb_status`, `in_production`, `last_air_date`, `first_air_date`) va `resolve_series_status_from_meta` orqali yangi seriallar/anime/doramalarda haqiqiy `ongoing` vs `completed` holatini ajratish hamda `channel_announcements` (`l2a3b4c5d6e7`) jadvali joriy etildi.
2. `backend/app/core/channel_announcer.py` da Premyera & Haqiqiy Ongoing filtri (`release_year >= joriy_yil - 1` yoki oxirgi 365 kunda chiqqan ongoing), tur badge (`Anime`, `Dorama`, `Multfilm`, `Serial`, `Kino`), `gap-fill` himoyasi, `15` daqiqalik qism guruhlash (`1–4-qismlar`) va yagona `▶️ Tomosha qilish` (`https://t.me/<bot>?start=...`) tugmali Telegram kanal jo'natuvchisi yaratildi.
3. Scraper (`telethon_moderator_pipeline.py`), Admin/API (`movies.py`, `series.py`) va `smm_worker.py` (`run_smm_worker_tick` + `run_channel_announcer_cycle`) ga ulandi; `STATE.md` va `docs/learned.md` yangilandi.

## Changed files
- `backend/app/infrastructure/db/models/channel_announcement.py` - `ChannelAnnouncementModel` ORM modeli
- `backend/app/infrastructure/db/models/__init__.py` - model eksporti
- `backend/alembic/versions/l2a3b4c5d6e7_add_channel_announcements_table.py` - Alembic migratsiya (`l2a3b4c5d6e7 (head)`)
- `backend/app/infrastructure/external/tmdb_client.py` - TMDb `tmdb_status`, `in_production`, `last_air_date`, `first_air_date`
- `backend/app/core/channel_announcer.py` - Premyera gate, batching va Telegram kanal publisher
- `backend/app/api/v1/movies.py` - Kino publish/update/link da kanal e'loni navbatga qo'shish
- `backend/app/api/v1/series.py` - Serial/qism publish/upload/link da kanal e'loni navbatga qo'shish
- `scraper/smart_enricher.py` - TMDb status/air-date maydonlarini metadata'ga uzatish
- `scraper/telethon_moderator_pipeline.py` - `resolve_series_status_from_meta` va publish hooklari
- `scraper/smm_worker.py` - `run_smm_worker_tick` va mustaqil `run_channel_announcer_cycle` flush
- `backend/tests/test_channel_announcements_slice1.py` - Slice 1 testlari
- `backend/tests/test_channel_announcer_slice2.py` - Slice 2 testlari
- `backend/tests/test_channel_announcer_slice3.py` - Slice 3 testlari

## check output
```text
ruff check (new/edited core & test files): All checks passed!
ruff check --select F821 (movies.py, series.py, telethon_moderator_pipeline.py, smart_enricher.py): All checks passed!
alembic heads: l2a3b4c5d6e7 (head)
pytest backend/tests/test_channel_announcements_slice1.py backend/tests/test_channel_announcer_slice2.py backend/tests/test_channel_announcer_slice3.py backend/tests/test_smm_worker.py backend/tests/test_alembic.py backend/tests/test_series_duplicate_upload_guard.py backend/tests/test_anime_duplicate_topic_upload_guard.py backend/tests/test_series_publish_status_admin_access.py -v: 53 passed, 2 warnings in 35.46s
pytest bot/tests/ -q (PYTHONPATH=".;bot"): 121 passed in 6.80s
```

## Risks and unknowns
- Render / Supabase bazasiga `alembic upgrade head` (yoki `main.py` startup `Base.metadata.create_all`) hali qo'llanmadi (push/deploy qilinmagan).
- Jonli `SMM_TELEGRAM_CHANNEL_ID` kanalga haqiqiy post chiqarish hali prod muhitda ishga tushirib ko'rilmadi (testlar `_send_telegram_announcement` mock bilan o'tdi).

## Concept to explain to the user
- **Debounced Outbox (`channel_announcements`) + Gap-Aware TMDb Premiere Gate** — Bir nechta yangi qismlarni 15 daqiqa kutib bitta postga yig'ish va faqat haqiqiy premyera/ongoinglarni o'tkazish. Analogi: har bir xatni alohida yuborish o'rniga 15 daqiqa kutib bitta umumiy konvertda yuborish va faqat yangi sonlarni solish.

## Next step
- Foydalanuvchi tasdig'i bilan o'zgarishlarni push qilib Render'da migratsiyani qo'llash va 1 ta jonli premyera e'lonini kanalda tasdiqlash.
