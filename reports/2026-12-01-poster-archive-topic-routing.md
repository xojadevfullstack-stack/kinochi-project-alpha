# Slice Report: 2026-12-01-poster-archive-topic-routing

## What was done
1. `config.py` ga `POSTERS_TOPIC_ID: int | None = 9998` qo'shilib, `upload_poster_to_telegram` (`posters.py`) barcha yangi va yangilanadigan posterlarni `STORAGE_CHANNEL_ID` (`-1003762157591`), medianing shaxsiy forum topiki va manba superguruhidagi `"posterlar"` (`9998`) topikiga barobar yuboradigan qilindi; `smm_worker.py` epizod seriallari uchun ham shaxsiy topik uzatish ulandi.
2. `poster_localizer.py` da `_ensure_readable_contrast` (qorong'u fon ustida qora yozuv yo'qolib qolishini to'sish — *Interstellar*), tor qutilar uchun minimal `0.78*sw` o'lcham (*Salmokji qishlog'i arvohi*), `Chainsaw Man -> Arra odam` kanon qoidasi (*Arra odam: Reze hikoyasi*) va inglizcha prefiks tarjima tekshiruvi qo'shildi.
3. Jonli DB va Telegram sinxronizatsiyasi bajarildi: `5` ta v12 namuna (`S#1129`, `S#1126`, `S#1127`, `M#811`, `M#839`), `75` ta avvalgi o'zgartirilgan poster (`28` file_id + `47` Render HTTP, `failed=0`), hamda xabar qilingan `4` ta poster (`M#850` *Jodugarlar jangi 0*, `M#836`, `M#826`, `M#842` *Arra odam: Reze hikoyasi*) 3 manzilga tushirilib PostgreSQL + kesh yangilandi.

## Changed files
- `backend/app/core/config.py` - Added `POSTERS_TOPIC_ID: int | None = 9998`.
- `backend/app/api/v1/posters.py` - Added `_mirror_poster_to_topic` and 3-way delivery (storage channel + media topic + `posterlar` topic `9998`).
- `backend/app/infrastructure/external/poster_localizer.py` - Added `_ensure_readable_contrast`, narrow serif width expansion, proportional `sub_size`, and `Arra odam` canonical normalization.
- `scraper/smm_worker.py` - Passed `SeriesModel.source` `chat_id`/`topic_id` to `_ensure_localized_poster_url`.
- `backend/tests/test_posters_storage.py` - Added TDD test for 3-destination topic mirroring.
- `backend/tests/test_poster_localizer.py` - Added TDD tests for dark-background contrast lift, narrow title expansion, and `Arra odam` normalization.
- `STATE.md`, `docs/learned.md` - Recorded verification evidence and key takeaways.

## check output
```text
All checks passed!
i9d0e1f2a3b4 (head)
........................................................................ [ 67%]
...................................                                      [100%]
107 passed in 25.19s
........................................................................ [ 62%]
............................................                             [100%]
116 passed in 7.47s
```
(Eslatma: `make check` to'liq backend suitasi Windows muhitidagi eski DB/pool testlarida osilib qolgani uchun shu o'zgarishga tegishli 6 ta backend test to'plami, `ruff check`, `alembic heads` va to'liq `bot/tests` ishlatildi.)

## Risks and unknowns
- Avvalgi bot tokenida yuklangan `47` ta eski `file_id` joriy lokal `BOT_TOKEN` da `getFile` 400 bergani uchun ular Render proksi (`https://kinochi-project-alpha-9g6j.onrender.com/api/v1/posters/tg/...`) orqali yuklab `9998` ga yuborildi; Render `origin/main` deployi yakunlangach barcha in-memory keshlar ham tozalanib vebsaytda darhol aks etadi (`website/app/page.tsx` `dynamic = "force-dynamic"`).

## Concept to explain to the user
- **3-Destination Fan-Out (`STORAGE_CHANNEL_ID` + Media Topic + Global Archive Topic `9998`) & Luminance Contrast Guard** — Bitta poster yuklanganda uni bir vaqtda doimiy proksi kanalga, medianing o'z topikiga va umumiy `posterlar` (`9998`) topikiga tarqatish, hamda matnni chizishdan oldin orqa fon yorug'ligini o'lchab kontrastni avtomatik ko'tarish.

## Next step
- Render deploy (`origin/main`) tugagach saytda yangilangan posterlarni (`M#850`, `M#826`, `M#836`, `M#842`, `S#1129`, `S#1126`, `S#1127`, `M#811`, `M#839`) ko'zdan kechirish.
