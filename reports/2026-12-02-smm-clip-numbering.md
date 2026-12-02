# Slice Report: 2026-12-02-smm-clip-numbering

## What was done
1. `smm_clip_jobs` jadvaliga PostgreSQL `SERIAL` PK (`job.id`) dagi uzilishlardan mustaqil `clip_number` ustuni (`j0e1f2a3b4c5` migratsiyasi + `deps.py` DDL guard) qo'shildi va `assign_clip_number_if_missing` orqali ketma-ket raqamlash (`MAX(clip_number) + 1`) joriy etildi.
2. `telegram_pub.py`, `smm_worker.py`, `api/v1/smm.py` va `admin-panel/app/smm/page.tsx` da ko'rinadigan sarlavhalar (`Yangi SMM Klipp (#N)` / `Klipp #N`) `clip_number` ga o'tkazildi, ichki fayl yo'llari va inline callback (`smm_approve:{job_id}`) lar esa xavfsizlik uchun `job.id` da qoldirildi.
3. Jonli Supabase bazasidagi barcha `completed`/`scheduled` yozuvlar `1..25`, `38`, `40`, `41`, `42` (`MAX=42`) ga tartiblandi, joriy `BOT_TOKEN` yuborgan 5 ta Telegram topik xabari (`10233`, `10709`, `10713`, `10716`, `10717`) `#1`, `#38`, `#40`, `#41`, `#42` qilib yangilandi (`sender_id=8982586767` bo'lgan eski botning 37 ta xabari esa Telegram `MessageAuthorRequiredError` sababli tahrirlab bo'lmasligi tasdiqlandi).

## Changed files
- `backend/app/infrastructure/db/models/smm.py` - Added `clip_number` mapped column (`Integer`, nullable, indexed)
- `backend/alembic/versions/j0e1f2a3b4c5_add_clip_number_to_smm_clip_jobs.py` - Added Alembic migration `i9d0e1f2a3b4 -> j0e1f2a3b4c5`
- `backend/app/api/deps.py` - Added `ALTER TABLE smm_clip_jobs ADD COLUMN IF NOT EXISTS clip_number INTEGER` guard
- `backend/app/api/v1/smm.py` - Included `clip_number` in `/smm/progress` `active_jobs` payload
- `scraper/smm_publishers/telegram_pub.py` - Used `clip_number` in `send_admin_smm_preview` and `send_smm_topic_clip` captions while preserving `job_id` in callbacks
- `scraper/smm_worker.py` - Added `assign_clip_number_if_missing` and passed `clip_number` to Telegram publishers
- `admin-panel/app/smm/page.tsx` - Added `clip_number` badge on SMM cards (`Klipp #{job.clip_number ?? job.id}`)
- `backend/tests/test_smm_clip_numbering.py` - Added unit tests for gap-free numbering and caption vs callback separation
- `STATE.md`, `docs/learned.md`, `reports/2026-12-02-smm-clip-numbering.md` - Session protocol documentation updates

## check output
```text
ruff check (modified python files): All checks passed!
alembic heads: j0e1f2a3b4c5 (head)
pytest tests/test_smm_clip_numbering.py tests/test_smm_worker.py tests/test_alembic.py -v: 37 passed, 1 warning in 9.01s
pytest tests/test_smm_api.py -v: 10 passed, 2 warnings in 2.72s (note: combined run after test_smm_worker.py fails 2 pre-existing settings default assertions due to shared SQLite session state)
pytest tests/test_smm_pipeline_and_telegram_pub.py -v: 19 passed, 1 warning in 2.23s
pytest bot/tests/ -q: 116 passed in 7.42s
npm --prefix admin-panel run build: Compiled successfully, 23 static/dynamic routes, Exit 0
```

## Risks and unknowns
- Oldingi bot (`sender_id=8982586767`) tomonidan topikga yuborilgan 37 ta eski video caption'ini joriy `BOT_TOKEN` ham, superguruh admin Telethon akkaunti ham (`MessageAuthorRequiredError`) tahrir qila olmaydi; ularni faqat o'sha eski bot tokeni bilan tahrirlash yoki o'chirib qayta yuborish orqali almashtirish mumkin.
- Yana 2 ta bir vaqtda parallel ishlaydigan worker jarayoni bo'lsa, `MAX(clip_number) + 1` nazariy jihatdan bir xil raqam olishi mumkin (hozir SMM worker singleton bo'lib ketma-ket ishlaydi).

## Concept to explain to the user
- **Surrogate Primary Key vs Display Sequence (`job.id` vs `clip_number`):** Ma'lumotlar bazasining ichki `id` raqami (`SERIAL`) o'chirilgan yoki xato bergan qatorlar sabab sakrab ketishi tabiiy, shuning uchun uni foydalanuvchi ko'radigan tartib raqami sifatida ishlatmasdan alohida `clip_number` hisoblagichi yuritish tizim havolalarini buzmasdan toza raqamlash beradi.
- **Analogy:** Oshxonada chek raqami (`id=123`) bekor bo'lgan buyurtmalar bilan sanalsa ham, tayyor chiqqan taomlar peshtaxtasida haqiqiy chiqarilgan taomlar soni (`#42`) alohida yuritilishi kabi.

## Next step
- Foydalanuvchi xohlasa eski bot (`8982586767`) yuborgan 37 ta topik videosini o'chirib qayta yuborish yoki eski token bilan caption'ini yangilash; aksi holda `#43` dan boshlab yangi kliplar avtomatik tartibda chiqishini kuzatish.
