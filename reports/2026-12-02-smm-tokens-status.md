# Slice Report: 2026-12-02-smm-tokens-status

## What was done
1. `backend/app/core/smm_tokens.py` va `backend/app/api/v1/smm.py` (`GET /api/v1/smm/tokens-status`) orqali Meta (`/debug_token` `expires_at` / `days_left`), YouTube OAuth + API Key, Zernio, Telegram `BOT_TOKEN` va Make webhook holatlarini tekshiruvchi xavfsiz monitor qo'shildi (hech qachon maxfiy token qiymatini qaytarmaydi).
2. `admin-panel/app/smm/page.tsx` ga **"Tokenlar va Muddatlar"** kartasi (`Faol`, `N kun qoldi`, `Eskirgan`, `Kiritilmagan`, tugash sanasi va `<= 7 kun` ogohlantirishi + **"Tokenlarni tekshirish"** tugmasi) qo'shildi.
3. `backend/tests/test_smm_tokens.py` da Meta `expires_at` (`5 kun qoldi`), `never_expires`, `expired` hamda endpoint auth + secret leak yo'qligi testlari yozildi va o'tdi.

## Changed files
- `backend/app/core/smm_tokens.py` - Added non-secret token health & expiration introspection with 10m Redis cache
- `backend/app/api/v1/smm.py` - Exposed admin-only `GET /smm/tokens-status`
- `admin-panel/app/smm/page.tsx` - Added `"Tokenlar va Muddatlar"` card with expiry warning and refresh button
- `backend/tests/test_smm_tokens.py` - Added TDD tests for token expiry parsing and secret-free endpoint output
- `STATE.md`, `docs/learned.md`, `reports/2026-12-02-smm-tokens-status.md` - Session protocol documentation updates

## check output
```text
ruff check backend/app/core/smm_tokens.py backend/app/api/v1/smm.py backend/tests/test_smm_tokens.py: All checks passed!
alembic heads: j0e1f2a3b4c5 (head)
pytest tests/test_smm_tokens.py tests/test_smm_stats.py tests/test_smm_api.py tests/test_smm_clip_numbering.py tests/test_smm_pipeline_and_telegram_pub.py tests/test_alembic.py -v: 45 passed, 2 warnings in 11.36s
pytest bot/tests/ -q: 116 passed in 10.97s
npm --prefix admin-panel run build: Compiled successfully, 23 routes, Exit 0
```

## Risks and unknowns
- Meta `debug_token` uchun `User Token` ning o'zi yetarli bo'lishi uchun token o'sha ilova adminidan olingan va amalda bo'lishi kerak (yoki `META_APP_ID` + `META_APP_SECRET` berilsa har qanday tokenni tekshiradi).
- Make.com ichidagi IG/FB connection muddati tashqi webhook orqali olinmaydi (~60 kunda Make kabinetida yangilanadi).

## Concept to explain to the user
- **Read-Only Token Introspection:** Maxfiy kalitlarni frontendga bermasdan server tomonda tekshirib faqat holat va `expires_at`/`days_left` ni chiqarish.
- **Analogy:** Pasportni qo'lga bermasdan faqat uning "haqiqiy, muddati tugashiga 60 kun qoldi" ma'lumotnomasini ko'rsatish.

## Next step
- Foydalanuvchi Google Cloud Console (`https://console.cloud.google.com/apis/credentials`) dan `YOUTUBE_API_KEY` olib Render Environment'ga qo'shishi (va kerak bo'lsa `https://developers.google.com/oauthplayground/` orqali yangi YouTube OAuth token olishi).
