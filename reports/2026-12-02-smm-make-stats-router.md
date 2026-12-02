# Slice Report: 2026-12-02-smm-make-stats-router

## What was done
1. `backend/app/core/smm_stats.py` ga Make.com `Router` (`action == "stats"`) orqali Facebook (`7183391`) va Instagram (`7183257`) post metrikalarini tortish (`fetch_make_platform_stats`, jumladan Facebook'dan qaytgan ichma-ich `[{"items": [...]}]` tuzilmasini ochuvchi `_extract_make_items`), caption'dan kino kodini ajratib (`_extract_movie_code_from_caption`) `"Accepted"` postlarni haqiqiy ID va raqamlarga bog'lash (`_match_and_apply_external_items`) hamda `apply_make_stats_ingest` qo'shildi.
2. `backend/app/api/v1/smm.py` da `POST /api/v1/smm/stats/sync?include_make=true` va `X-Bot-Secret` bilan himoyalangan `POST /api/v1/smm/stats/make-ingest` ochildi; `admin-panel/app/smm/page.tsx` ga `"Make (IG/FB) yangila"` tugmasi qo'shildi.
3. Jonli Make webhook'lari bilan sinovda (`86` ta post-metrika saqlandi): TikTok `3 417` views / `61` likes / `6` comments / `10` saves, Telegram `464` views, Instagram `27` likes (`15` post), Facebook `19` post bog'landi (`0` views/likes).

## Changed files
- `backend/app/core/smm_stats.py` - Added Make Router webhook fetch, `_extract_make_items`, caption code extraction, and external metrics matcher
- `backend/app/api/v1/smm.py` - Added `include_make` sync option and `POST /smm/stats/make-ingest`
- `admin-panel/app/smm/page.tsx` - Added `"Make (IG/FB) yangila"` button next to main sync button
- `backend/tests/test_smm_stats.py` - Added unit tests for nested Make unwrapping, caption code extraction, Make Router sync, and ingest auth
- `STATE.md`, `docs/learned.md`, `reports/2026-12-02-smm-make-stats-router.md` - Session protocol documentation updates

## check output
```text
ruff check backend/app/core/smm_stats.py backend/tests/test_smm_stats.py: All checks passed!
pytest tests/test_smm_stats.py tests/test_smm_api.py tests/test_smm_clip_numbering.py tests/test_smm_pipeline_and_telegram_pub.py tests/test_alembic.py -v: 43 passed, 2 warnings in 11.43s
pytest bot/tests/ -q: 116 passed in 11.17s
npm --prefix admin-panel run build (prior edit on page.tsx): Compiled successfully, 23 routes, Exit 0
```

## Risks and unknowns
- Make.com da `Router` oldidagi 1-yo'lga `action Not equal to stats` filtri qo'yilmasa, Make upload modulini bo'sh URL bilan ishga tushirib xato berishi mumkin; shu sababli `"Make (IG/FB) yangila"` alohida tugma qilindi.
- Make bepul `1 000 kredit/oy` limitini tejash uchun har safar ko'pi bilan `15-20` ta oxirgi post so'raladi.

## Concept to explain to the user
- **In-Place Webhook Router + Caption Code Reconciliation:** Bepul `2` ta senariy limitini saqlagan holda bitta Make webhook ichida `Router` orqali ham upload, ham statistika yo'lini ajratish hamda qaytgan caption'dan `#movie_code` o'qib eski `"Accepted"` postlarga raqam yozish.
- **Analogy:** Bitta kuryer liniyasidan ham posilka yuborish, ham "hisobot" so'ralganda ombordagi qoldiqni sanab kelish.

## Next step
- Foydalanuvchi Make.com da `7183391` va `7183257` ichiga `Router` qo'shib admin paneldagi `"Make (IG/FB) yangila"` tugmasini bosib tekshirishi.
