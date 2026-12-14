# Slice Report: 2026-12-14-smm-unposted-backfill

## What was done
1. `scraper/smm_worker.py` ga `enqueue_unposted_catalog_jobs(db, limit=200, include_series=True, resume_paused=True)` qo'shildi: `smm_clip_jobs` da hali yo'q barcha nashr qilingan va storage'li kino/seriallarning 1-qismlarini hamda `paused` holatdagi ishlarni `status='generating'` navbatiga qo'yadi (`18+` va dublikat kodlar o'tkazib yuboriladi).
2. `backend/app/api/v1/smm.py` da admin-only `POST /api/v1/smm/enqueue-unposted` endpointi ochildi (`+152` qator prod diff <= 200).
3. `backend/tests/test_smm_unposted_backfill.py` TDD testlari, `STATE.md`, `docs/learned.md` va hisobot yangilandi.

## Changed files
- `scraper/smm_worker.py` - Added `enqueue_unposted_catalog_jobs` bulk backfill & paused job resume
- `backend/app/api/v1/smm.py` - Added admin-only `POST /api/v1/smm/enqueue-unposted`
- `backend/tests/test_smm_unposted_backfill.py` - Added 2 TDD tests for unposted movies/series backfill and endpoint auth
- `STATE.md`, `docs/learned.md`, `reports/2026-12-14-smm-unposted-backfill.md` - Session protocol updates

## check output
```text
RED: pytest backend\tests\test_smm_unposted_backfill.py -v -> 2 failed
GREEN: pytest backend\tests\test_smm_unposted_backfill.py backend\tests\test_smm_api.py backend\tests\test_smm_bot_restore.py backend\tests\test_smm_worker.py -v -> 43 passed, 2 warnings in 11.44s
pytest backend\tests\test_smm_policy_gate.py -v -> 17 passed, 1 warning in 3.44s
ruff check scraper/smm_worker.py backend/app/api/v1/smm.py backend/tests/test_smm_unposted_backfill.py -> All checks passed!
alembic heads -> l2a3b4c5d6e7 (head)
git diff --stat: backend/app/api/v1/smm.py (+19), scraper/smm_worker.py (+133) -> 152 insertions(+)
```

## Risks and unknowns
- `enqueue_unposted_catalog_jobs` render qilingandan keyin ham `cfg.daily_limit` (`3`) bo'yicha kuniga `3` tadan (`11:00`, `16:00`, `21:00`) nashr etiladi; `scene` kliplarni Instagramga chiqarish (`smm_policy_gate.py`), Make.com 2-akkaunt va `YOUTUBE_REFRESH_TOKEN` alohida tasdiq/tashqi sozlashni kutmoqda.

## Concept to explain to the user
- **Idempotent Bulk Queue Backfill:** Mavjud `movie_code`/`media_id` larni tekshirib, qolib ketgan barcha kino va seriallarni dublikatsiz navbatga kiritish va `paused` ishlarni tiklash.
- **Analogy:** Kuniga 3 ta mashina yuklaydigan omborda qolgan 164 ta yukni ham ro'yxatga kiritib qo'yib, navbati kelishi bilan uzluksiz jo'natishga o'xshaydi.

## Next step
- Foydalanuvchi tasdig'i bilan Slice 1 + Slice 2 ni `main` ga push qilish, Render A/B deploydan keyin `POST /api/v1/smm/enqueue-unposted` va `uzmovi_inline_*` qayta navbatini ishga tushirish.
