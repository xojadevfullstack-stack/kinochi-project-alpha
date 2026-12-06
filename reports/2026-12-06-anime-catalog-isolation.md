# Slice Report: 2026-12-06-anime-catalog-isolation

## What was done
1. Backend SQL va API darajasida (`query_filters.py`, `movie_repo.py`, `series_repository.py`, `movies.py`, `series.py`) NULL-xavfsiz `anime_condition` / `non_anime_condition` va `exclude_anime` parametri qo'shildi hamda `exclude_paged=True` filtri `genre`/`year`/`search`/`category_id` berilganda ham o'chib qolmaydigan qilindi; `series_repository.py` ga `UZ_GENRE_ALIASES` qo'shildi.
2. Bot katalogi va tavsiyalarida (`api_client.py`, `catalog.py`, `recommendation.py`) `Kinolar` va `Seriallar` so'rovlariga `exclude_paged=True, exclude_anime=True` ulandi (`Anime` sahifasi `page_id=1` orqali ham anime filmlari, ham anime seriallarni saqlab qoldi).
3. Vebsayt (`catalogIsolationHelpers.mjs`, `UnifiedFilterBar.tsx`, `CatalogGrid.tsx`, `/movies`, `/series`, `/anime`, `/doramas`, `/cartoons`, `/catalog`, `/premieres`, `/category/[id]`, `page.tsx`, `Top10PodiumSection.tsx`, `RandomRecommendationWidget.tsx`) to'liq izolyatsiya qilindi: anime endi `/movies` va `/series` (hamda `Kinolar`/`Seriallar` tablari va filtrli `"Yana yuklash"`) da umuman chiqmaydi, `/anime` sahifasi esa ham barcha anime filmlarni (`limit=36`), ham barcha anime seriallarni to'g'ri chiqaradi va `/doramas` / `/cartoons` pagination ham `categoryId` ni saqlaydi.

## Changed files
- `backend/app/infrastructure/db/query_filters.py` - Umumiy `UZ_GENRE_ALIASES`, `build_genre_conditions`, `anime_condition`, `non_anime_condition`, `exclude_anime_media`
- `backend/app/domain/movies/repository.py` - `list_movies` interfeysiga `exclude_anime` qo'shish
- `backend/app/application/movies/service.py` - `exclude_anime` parametrini repo'ga uzatish
- `backend/app/infrastructure/db/repositories/movie_repo.py` - `exclude_anime` va shartli bo'lmagan `exclude_paged` filtrlashi
- `backend/app/api/v1/movies.py` - `/api/v1/movies` ga `exclude_anime` query va Redis kesh kaliti
- `backend/app/infrastructure/db/repositories/series_repository.py` - `exclude_anime`, `exclude_paged` va `build_genre_conditions`
- `backend/app/api/v1/series.py` - `/api/v1/series` ga `exclude_anime` query va Redis kesh kaliti
- `backend/tests/test_catalog_anime_isolation.py` - Anime filmlari va seriallari ajratilishi uchun backend integratsion testlar
- `bot/services/api_client.py` - `get_movies`/`get_series` ga `exclude_paged` va `exclude_anime`
- `bot/handlers/catalog.py` - Bot `Kinolar`/`Seriallar` da anime va paged cheklovi
- `bot/handlers/recommendation.py` - Bot `rec_cat:movie`/`series` da anime va paged cheklovi
- `bot/tests/test_bot_catalog_anime_isolation.py` - Bot katalog va tavsiya testlari
- `website/lib/catalogIsolationHelpers.mjs` (+ `.d.ts`) - Yagona JS izolyatsiya, URL va saralash yordamchilari
- `website/tests/catalogIsolationHelpers.test.mjs` - JS yordamchilar unit testlari
- `website/components/catalog/UnifiedFilterBar.tsx` - Cross-section `Turi` yo'naltirishi va `/movies`/`/series` da `Janr: Anime` yashirilishi
- `website/components/catalog/CatalogGrid.tsx` - `"Yana yuklash"` da `excludePaged`, `excludeAnime`, `categoryId`, `pageId` saqlanishi
- `website/app/movies/page.tsx`, `website/app/series/page.tsx`, `website/app/anime/page.tsx`, `website/app/doramas/page.tsx`, `website/app/cartoons/page.tsx`, `website/app/catalog/page.tsx`, `website/app/premieres/page.tsx`, `website/app/category/[id]/page.tsx`, `website/app/page.tsx` - Bo'limlararo toza ajratish
- `website/components/home/Top10PodiumSection.tsx`, `website/components/recommendations/RandomRecommendationWidget.tsx` - Home `Kinolar`/`Seriallar` tablaridan animeni ajratish

## check output
```text
Live DB check: Movies Kinolar=76 (genre=anime -> 0, leaks=[]), Anime movies=21; Series Seriallar=26 (leaks=[]), Anime series=82, Cartoon series=2
backend tests/test_catalog_anime_isolation.py + regression tests -> see command output
bot/tests/ -> 121 passed in 7.29s
website node --test -> 20 passed, 0 failed
website tsc --noEmit -> 0 errors
website next lint -> 0 errors
website npm run build -> 31/31 routes built
```

## Risks and unknowns
- Render va Vercel muhitlariga push qilinmaguncha jonli prod sayt/API eski kod va eski 5 daqiqalik Redis keshi bilan ishlaydi (API kesh kaliti yangi `exclude_anime` maydoni tufayli pushdan so'ng avtomatik yangi kalitga tushadi).
- Kelajakda yangi anime qo'shilganda admin yoki scraper `category_id=2` yoki `page_id=1` bermasa ham `genres/title` ichida `"anime"` so'zi bo'lmasa umumiy film/serial sifatida ko'rinishi mumkin.

## Concept to explain to the user
- **Orthogonal Query Predicates & Pagination State Parity:** `exclude_paged` va `exclude_anime` filtrlari `genre`, `year` yoki `search` bosilganda ham o'chib qolmasligi, hamda frontenddagi `"Yana yuklash"` tugmasi birinchi sahifadagi ayni shu parametrlarni (`exclude_paged`, `exclude_anime`, `category_id`) uzatishi shart. Xuddi muzey zali eshigidagi nazoratchi hamma tashrifchilar uchun ham, chiptali guruhlar uchun ham birdek qoidani qo'llagani kabi.

## Next step
- O'zgartirilgan fayllarni (SMM va oldingi tasdiqlanmagan WIP fayllarga tegmasdan) commit va push qilib, Render + Vercel deployini tekshirish.
