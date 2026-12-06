# Slice Report: 2026-12-06-smm-fast-unified-upgrade

## What was done
1. Scene quvuri (`smm_scene_scorer.py`, `smm_scene_finder.py`, `smm_pipeline.py`, `smm_clipper.py`, `smm_worker.py`) tezkor `22–32s` ritm (`defolt 30s`), `4s+` jimlik jarimasi, calm-dialogue filtri, Cloudflare `@cf/openai/whisper-large-v3-turbo` + Gemma 4 o'zbekcha subtitr generatori hamda **2-rasm uslubidagi** Image-2 hook HUD + keng `wide_framing=True` kadr bilan yangilandi.
2. Rubrika quvuri (`smm_rubric_engine.py`, `smm_rubric_visuals.py`) **1-rasm HUD**, qisqa `4–5` gaplik ssenariy, `0.06s` pauza + bitta ixcham CTA, `-22dB` fon ritm pulsi, `-15 LUFS` ovoz, jonli kino ko'rinib turadigan ixcham outro kartasi va TTS `200`/bo'sh `parts` `KeyError` himoyasi bilan yangilandi.
3. TDD testlar (`test_smm_fast_scene_pipeline.py`, `test_smm_fast_rubric_upgrade.py`), barcha `21` ta SMM test to'plami (`204 passed`) va to'liq avtonom `Metal alximik aka uka` (`Series #1153`, AI Director `S01E04 #4812`) E2E generatsiyasi (`auto_alximik_scene.mp4`, `auto_alximik_rubrika_v2.mp4`) o'tkazildi va foydalanuvchi tomonidan tasdiqlandi.

## Changed files
- `scraper/smm_scene_scorer.py` - Jimlik (`>4s`) va calm-dialogue jarimasi, uzluksiz faollik bonusi
- `scraper/smm_scene_finder.py` - Tezkor `25-30s` kulminatsiya prompti va yaqinlashtirilgan taymkod bog'lashi
- `scraper/smm_pipeline.py` - Cloudflare Whisper + LLM o'zbekcha subtitr, `22..32s` klamp, SRT bo'lmaganda 5 nuqtali skan, `Image-2` HUD ulanishi
- `scraper/smm_clipper.py` - `render_scene_hud_png` (2-rasm uslubi), keng `wide_framing=True` kadr, `-15 LUFS` ovoz, yangilangan `build_clip_cover_image`
- `scraper/smm_rubric_engine.py` - `_rubric_editorial_brief` (anti-tavsif dilemma/fakt), `pick_dynamic_rubric_windows`, `align_single_take_rubric_audio` (`1` ta TTS so'rovi = `6x` kvota tejash), `-22dB` fon pulsi
- `scraper/smm_rubric_visuals.py` - Jonli kadrni to'smaydigan ixcham CTA outro kartasi
- `scraper/smm_worker.py` - `_resolve_scene_meta` va `episode` rubrikasi uchun `SeriesModel` metadata
- `backend/tests/test_smm_fast_scene_pipeline.py` - Tezkor Scene + Whisper + HUD testlari
- `backend/tests/test_smm_fast_rubric_upgrade.py` - Anti-tavsif hikoya, yorqin kadr tanlash va `1`-so'rovli TTS tekislash testlari

## check output
```text
.\backend\.venv\Scripts\ruff.exe check scraper/smm_*.py backend/tests/test_smm_fast_*.py -> All checks passed!
alembic heads -> k1f2a3b4c5d6 (head)
pytest (21 ta backend/tests/test_smm*.py) -> 204 passed, 2 warnings in 78.83s (0:01:18)
```

## Risks and unknowns
- To'liq `backend/tests/` va `bot/tests/` yugurtirilishida SMM dan tashqari oldingi ishchi daraxtda `test_analytics`, `test_anime_catalog_titles_and_kaiju`, `test_autopilot_rebuild` xatolari hamda `test_bot_supervision_and_health.py` da Windows osilib qolishi mavjud (SMM ga aloqador emas).
- `git diff` dagi yangi o'zgarishlar hali commit/push qilinmagan (Render prod ga chiqishi uchun push talab etiladi).

## Concept to explain to the user
- **Multi-Modal ASR + LLM Grounding & Dual HUD Isolation:** Avval ovoz oqimi FFmpeg `loudnorm` bilan tekislanib Whisper orqali matnga olinadi, so'ng LLM bilan imlosiz/keraksiz qismlardan tozalanadi; vizual tarafda esa Rubrika uchun `1-rasm` (`MEDIA PLUS` markazda + `TAVSIYA` nishoni), Scene klipp uchun esa `2-rasm` (`MEDIA PLUS` / `IMDb` + 2 qatorli hook) mustaqil ajratilgan. Xuddi jurnal muqovasi va tezkor yangilik lentasi har xil vazifaga mos bezatilgani kabi.

## Next step
- Foydalanuvchi tasdiqlagan SMM o'zgarishlarni `feat/smm-autopilot` va `main` tarmoqlariga commit/push qilish va Render prod holatini kuzatish.
