# Slice Report: 2026-12-01-poster-v11-lab-inpaint-and-title-guard

## What was done
1. `poster_localizer.py` ichida `_inpaint_boxes` 3 kanalli `LAB` `(43,43)` `TOPHAT`/`BLACKHAT` + `RETR_CCOMP` kontur teshiklarini to'ldirish bilan yangilanib, qalin/rangli harf ichidagi bo'sh dog'lar (`The Runner`, `Aura`) yo'qotildi.
2. `_clean_poster_display_title(..., original_title=...)` ga `_uzbek_vs_english_score` qo'shilib `"A Silent Voice (Ovoz shakli)"` kabi teskari qavsli nomlardan o'zbekcha variantni ajratish va `_looks_untranslated_english` bilan inglizcha DB nomlarini `translator_service.translate_title_to_uzbek` orqali o'zbekchaga tarjima qilish (`posters.py` bilan birga) joriy qilindi; `is_dark_flat_ink` uchun xira qora drop-shadow o'chirildi va `is_top` 2 qatorli sarlavha balandligi cheklandi.
3. Jonli DB + Telegram posterlari (`M#849`, `M#854`, `M#896`, `M#903`) qayta ishlanib vizuallar ko'zdan kechirildi (`BA4CQZ` va `2JYBSP` toza Telegramda qoldirildi; `HB6KYM` Vision hakami rad etgani uchun va `EN96U2` vizual tekshiruvda tepa qahramon peshonasida chaplanish bo'lgani uchun toza asl TMDb posterlarida saqlandi/qaytarildi), unit testlar (`test_poster_localizer.py`), `STATE.md` va `docs/learned.md` yangilandi.

## Changed files
- `backend/app/infrastructure/external/poster_localizer.py` - Multi-channel LAB `(43,43)` hole-fill inpaint, Uzbek/English parenthetical scoring, auto-translate guard, dark flat ink shadow skip, top box height cap, tightened Vision prompts.
- `backend/app/api/v1/posters.py` - Pass `original_title` into `localize_poster_and_upload` in both live task and idle backfill.
- `backend/tests/test_poster_localizer.py` - Unit tests for reverse-parenthetical Uzbek title choice and thick colored glyph Lab inpainting.
- `STATE.md` - Updated slice status and terminal verification evidence.
- `docs/learned.md` - Recorded Lab thick-stem inpainting + reverse-parenthetical concept and analogy.

## check output
```text
All checks passed!
i9d0e1f2a3b4 (head)
........................................................................ [ 77%]
.....................                                                    [100%]
93 passed in 24.68s
........................................................................ [ 62%]
............................................                             [100%]
116 passed in 8.28s
```
(Eslatma: `make check` to'liq backend suitasi Windows muhitidagi eski DB/pool testlarida osilib qolgani uchun shu o'zgarishga tegishli 6 ta backend test to'plami, `ruff check`, `alembic heads` va to'liq `bot/tests` ishlatildi.)

## Risks and unknowns
- `M#903` (*Ichimizdagi sir*) da Gemini Vision hakami tepa qahramon peshonasidagi chaplanishni bir marta o'tkazib yubordi; shu sabab u qo'lda ko'rikdan so'ng toza asl TMDb posteriga qaytarildi va Redis 7 kunlik cooldown bilan keyinchalik qayta urinilishdan himoyalangan (yoki kelajakda `face_mesh`/`head_overlap` detektorini qat'iylashtirish mumkin).
- `M#849` (*Ovoz shakli*) osmondagi ghost-konturlar tufayli sifat hakamidan o'tolmadi (`score=3.0`) va toza asl posterda qoldirildi.

## Concept to explain to the user
- **3-Channel LAB TopHat/BlackHat + Hole Fill & Score-Driven Parenthetical Choice** — Qalin harf ichini oq dog' qoldirmasdan tozalash uchun rangning barcha 3 LAB kanalini kattaroq cho'tkada (`43px`) qarab kontur ichini yopish, hamda qavsli nomda tashqi so'zni ko'r-ko'rona emas, o'zbekcha belgilar vazniga qarab tanlash.

## Next step
- Render deploy (`origin/main`) tugagach `Job #10` (`#1272`), `Job #13` (`#1119`), va `Job #19` (`#1182`) yakunlanishini kuzatish.
