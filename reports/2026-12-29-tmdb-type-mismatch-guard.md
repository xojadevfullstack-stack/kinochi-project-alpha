# Slice Report: 2026-12-29-tmdb-type-mismatch-guard

## What was done
1. `tmdb_client.search()` (`cache:tmdb:search:v5:...`) raqamli ID qidiruvi natijasiga `title_en` qo'shildi, shuning uchun `1084244` qidirilganda `Toy Story 5` (ru: `История игрушек 5`) ko'rinadi.
2. `admin-panel/lib/tmdbFormHelpers.mjs` ga `checkTmdbTypeMismatch(item, expectedType)` qo'shildi; `MovieFormModal.tsx` va `SeriesFormModal.tsx` noto'g'ri turdagi TMDb ID ni `/details/...` ga yuborishni bloklab, aniq ogohlantirish va `Kino`/`Serial` badge chiqaradi (kompozit React `key` bilan).
3. TDD testlari avval RED (`KeyError: 'title_en'`, `SyntaxError: ... checkTmdbTypeMismatch`), keyin GREEN holatga keltirildi; `STATE.md` va `docs/learned.md` yangilandi.

## Changed files
- `backend/app/infrastructure/external/tmdb_client.py` - Direct numeric ID search itemiga `title_en` qo'shildi, search cache kaliti `v5` ga oshirildi.
- `admin-panel/lib/tmdbFormHelpers.mjs` - `checkTmdbTypeMismatch()` yordamchi funksiyasi qo'shildi.
- `admin-panel/components/SeriesFormModal.tsx` - Serial modalida kino ID larini bloklash, qidiruvda avtomatik ogohlantirish, `Kino`/`Serial` badge va kompozit `key`.
- `admin-panel/components/MovieFormModal.tsx` - Kino modalida serial ID larini bloklash, qidiruvda avtomatik ogohlantirish, `Kino`/`Serial` badge va kompozit `key`.
- `backend/tests/test_tmdb_admin_multilang_search.py` - Raqamli ID uchun `title_en`, `content_type` va `v5` kesh testi qo'shildi.
- `admin-panel/tests/tmdbSearchDisplay.test.mjs` - `checkTmdbTypeMismatch` va ikkala modal himoyasi bo'yicha testlar qo'shildi.

## check output
```text
backend\.venv\Scripts\pytest.exe backend/tests/test_tmdb_admin_multilang_search.py -q
5 passed, 2 warnings in 1.97s
PYTEST_EXIT=0

backend\.venv\Scripts\ruff.exe check backend/tests/test_tmdb_admin_multilang_search.py backend/app/infrastructure/external/tmdb_client.py
E741 Ambiguous variable name: `l` (backend\app\infrastructure\external\tmdb_client.py:1486:24 — pre-existing, untouched)
RUFF_EXIT=1

node --test (Get-ChildItem -Path admin-panel/tests -Filter "*.test.mjs").FullName
# tests 46 / pass 46 / fail 0
NODE_ROOT_EXIT=0

admin-panel npx tsc --noEmit
TSC_EXIT=0
```

## Risks and unknowns
- `make check` to'liq ishga tushirilmadi (maqsadli backend `pytest`/`ruff`, admin `node --test` va `tsc` tekshirildi).
- `tmdb_client.py` dagi oldindan mavjud `E741` (`logos = [l for l in ...]`, line 1486) tegilmadi.
- Eski `cache:tmdb:search:v4:*` kalitlari `v5` ga o'tgani uchun darhol e'tiborsiz qoldiriladi va TTL bo'yicha o'chadi.

## Concept to explain to the user
- **Discriminated Type Guard (`content_type` tekshiruvi):** Tashqi API bir xil qidiruvdan har xil turdagi yozuv (`movie` vs `series`) qaytarganda, ma'lumotni noto'g'ri endpointga yuborishdan oldin turini tekshirib to'xtatish — xuddi pasport tekshiruvida chiptadagi bo'lim nomini zal eshigida solishtirish kabi.

## Next step
- O'zgarishlarni commit/push qilib, jonli admin panelda `1084244` ni `Seriallar` va `Kinolar` modallarida tekshirish.
