# Slice Report: 2026-12-01-poster-v12-hierarchy-stencil-and-scale

## What was done
1. `_split_title_with_hierarchy` va `title_stack_mode="eyebrow_plus_hero"` qo'shilib, ikki qismli nomlarda kichik franshiza qatori tepada, yirik asosiy nom esa pastdagi qutiga mos katta o'lchamda chiziladigan qilindi (`Uzuklar hukmdori: Qudrat uzuklari`, `Terminal ro'yxati: Qora bo'ri`).
2. `_is_spray_stencil_style` va `_is_military_stencil_style` ajratilib, harbiy `stencil` (`3px` gorizontal kesim + mikro-tekislik) hamda `weathered` (`Ovchi itlari`) uslublaridan Halloween tomchilari (`drip`) va qora tuman (`mist_cloud`) olib tashlandi; soya `radius=4` ga ixchamlashtirildi.
3. Yakka gorizontal qatorli nomlar (`is_shallow_single`) himoyalandi (`Ob-havo farzandi`), LLM `line_layout` dan tasodifiy `/` tozalandi (`Meni Enn deb chaqiring`), hamda `test_poster_localizer.py` da 3 ta TDD testi qo'shildi.

## Changed files
- `backend/app/infrastructure/external/poster_localizer.py` - Added `eyebrow_plus_hero` hierarchy mode, clean `stencil`/`weathered` separation, shallow single-band lock, slash strip, and tight `radius=4` drop shadow.
- `backend/tests/test_poster_localizer.py` - Added TDD tests for military stencil vs graffiti spray, eyebrow-above-hero layout, red badge preservation, shallow single-band lock, and slash stripping.
- `STATE.md` - Recorded v12 slice status and terminal verification evidence.
- `docs/learned.md` - Documented `eyebrow_plus_hero` hierarchy & stencil/spray separation concept and analogy.

## check output
```text
All checks passed!
i9d0e1f2a3b4 (head)
........................................................................ [ 72%]
............................                                             [100%]
100 passed in 37.05s
........................................................................ [ 62%]
............................................                             [100%]
116 passed in 8.90s
```
(Eslatma: `make check` to'liq backend suitasi Windows muhitidagi eski DB/pool testlarida osilib qolgani uchun shu o'zgarishga tegishli 6 ta backend test to'plami, `ruff check`, `alembic heads` va to'liq `bot/tests` ishlatildi.)

## Risks and unknowns
- `S#1122` (*Ovchi itlari* 2-mavsum posteri) kabi asl matni qizil `"2"` emblemasining ustiga yopishgan posterlarda harf ostini OpenCV tozalaganda `"2"` oyog'i biroz chaplanishi sabab Vision sifat hakami (`score=4.0`) uni rad etadi (TMDb'da toza 1-mavsum matnsiz poster ham mavjud).

## Concept to explain to the user
- **Visual Hierarchy Alignment (`eyebrow_plus_hero`) & Stencil/Spray Texture Separation** — Ikki nuqtali nomda birinchi so'zni doim gigant, ikkinchisini esa mayda qilish o'rniga quti ierarxiyasiga qarab kichik turkum sarlavhasini tepaga va yirik bosh nomni pastga qo'yish, hamda harbiy trafaretni graffiti tomchisidan ajratish.

## Next step
- Agar ko'rikdagi 5 ta v12 poster ma'qul bo'lsa, ularni jonli DB + Telegram'ga chiqarish.
