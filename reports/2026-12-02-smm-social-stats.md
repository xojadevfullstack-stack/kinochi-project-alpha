# Slice Report: 2026-12-02-smm-social-stats

## What was done
1. `backend/app/core/smm_stats.py` va `backend/app/api/v1/smm.py` (`GET /api/v1/smm/stats`, `POST /api/v1/smm/stats/sync`) orqali Zernio (TikTok), Telegram kanal embed (`t.me/<username>/<post_id>?embed=1` + `BOT_TOKEN getChat`) va ixtiyoriy YouTube (`YOUTUBE_API_KEY`) ko'rish/layk/izoh/ulashish statistikasi qo'shildi.
2. `admin-panel/app/smm/page.tsx` da `"Ijtimoiy Tarmoqlar Statistikasi"` paneli, `"Statistikani yangilash"` tugmasi va har bir klipp kartasida platforma nishonlari yoniga real `views👁 likes❤️` qo'shildi (kaliti yo'q Meta/YouTube uchun soxta `0` o'rniga `"Ulanmagan"` ko'rsatiladi).
3. Jonli DB da dastlabki sinxronlash bajarilib TikTok (`24/27` post: `3 194` views, `60` likes, `6` comments, `10` saves) va Telegram (`27/27` post: `421` views) raqamlari bazaga saqlandi (`3 615` jami ko'rish).

## Changed files
- `backend/app/core/smm_stats.py` - Added Zernio TikTok, Telegram embed, optional YouTube Data API v3 sync & DB aggregation
- `backend/app/api/v1/smm.py` - Exposed admin `GET /smm/stats` and `POST /smm/stats/sync` endpoints
- `admin-panel/app/smm/page.tsx` - Added SMM Social Statistics overview card, sync button, and per-clip platform stats
- `backend/tests/test_smm_stats.py` - Added TDD tests for compact parser, stats sync persistence, unconnected statuses, and auth
- `STATE.md`, `docs/learned.md`, `reports/2026-12-02-smm-social-stats.md` - Session protocol documentation updates

## check output
```text
ruff check backend/app/core/smm_stats.py backend/app/api/v1/smm.py backend/tests/test_smm_stats.py: All checks passed!
alembic heads: j0e1f2a3b4c5 (head)
pytest tests/test_smm_stats.py tests/test_smm_api.py tests/test_smm_clip_numbering.py tests/test_smm_pipeline_and_telegram_pub.py tests/test_alembic.py -v: 39 passed, 2 warnings in 8.42s
pytest bot/tests/ -q: 116 passed in 7.09s
npm --prefix admin-panel run build: Compiled successfully, 23 routes, Exit 0
```

## Risks and unknowns
- YouTube uchun `YOUTUBE_API_KEY` berilmaguncha va Meta token (`META_ACCESS_TOKEN`) yangilanmaguncha bu 3 ta tarmoq `"Ulanmagan"` holatida turadi.
- Telegram `t.me/<username>/<post_id>?embed=1` faqat ommaviy `@username` ga ega kanallarda ishlaydi (`-100...` yopiq kanal bo'lsa username topilmaydi).

## Concept to explain to the user
- **Read-Through DB Snapshot + Cooldown On-Demand Sync:** Tashqi API larni har sahifa ochilishida bezovta qilmasdan oxirgi raqamlarni DB JSONB da keshlab turish va faqat tugma/kesh orqali sinxronlash tezlik hamda kvota xavfsizligini ta'minlaydi.
- **Analogy:** Do'kon kassasida har soniyada barcha filiallarga qo'ng'iroq qilmasdan, oxirgi hisob varaqasini ko'rib turish va kerak bo'lganda bitta "Yangilash" tugmasi bilan aloqa bor filiallardan yangi raqam olish kabi.

## Next step
- Foydalanuvchi tasdig'i bilan Admin Dashboard (`admin-panel/app/page.tsx`) da `Jami (/start)` yonida `Faol (7 kun)` ko'rsatkichini ham chiqarish.
