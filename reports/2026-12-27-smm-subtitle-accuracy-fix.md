# Slice Report: 2026-12-27-smm-subtitle-accuracy-fix

## What was done
1. Audited 5 real uploaded SMM clips (`#390`, `#388`, `#183`, `#377`, `#374`) fetched from Render/Telegram Storage against their audio and benchmarked `CF Whisper (auto)` vs `CF Whisper (uz)` vs `Gemini audio` (`gemini-flash-lite-latest`). Found root causes: CF Whisper mis-detecting Uzbek as Persian/English (`"ی ق س و م"`, `"TOMOSHA QILGANINGIZ UCHUN RAHMAT."`, `"FU!"`) and emitting raw uncleaned ASR on LLM failure; `build_scene_uz_ass` truncating long lines with `[:2]`; `loudnorm` upsampling AAC to `96000 Hz`; `align_single_take_rubric_audio` weighting fallback proportions by display CTA length (`"Kod: 53 06."`, 11 chars) instead of spoken length (48 chars), shifting `#374` subtitles 2–4s late.
2. Implemented Variant A fixes with TDD (`6/7` RED initially, tightened 7th test, then `124 passed`): switched `transcribe_clip_uz_subtitles` to Gemini audio-first with anti-hallucination prompt and filtered CF Whisper fallback (never returning raw uncleaned gibberish); added `is_hallucinated_subtitle`, chunked long-line wrapping in `build_scene_uz_ass`, and `aresample=48000` in `build_cinematic_filter_complex`; upgraded `align_single_take_rubric_audio` with adaptive RMS silence threshold + spoken-length proportional fallback; instructed `generate_rubric_script_uz` to keep numbers as digits (`7.6`, `2025`).
3. Verified live against real `#390`, `#183`, and `#388` clips (`11`, `7`, and `1` accurate Uzbek phrases, zero hallucinations), updated `STATE.md` and `docs/learned.md`.

## Changed files
- `scraper/smm_clipper.py` - Added `is_hallucinated_subtitle`, chunked wrapping in `build_scene_uz_ass`, and `aresample=48000` in `af_parts`.
- `scraper/smm_pipeline.py` - Flipped `transcribe_clip_uz_subtitles` to Gemini audio-first with anti-hallucination prompt; prevented `_transcribe_whisper_cf_uz` fallback from returning raw uncleaned ASR.
- `scraper/smm_rubric_engine.py` - Added adaptive RMS silence threshold, spoken-length proportional fallback in `align_single_take_rubric_audio`, and digit formatting rule in `generate_rubric_script_uz`.
- `backend/tests/test_smm_subtitle_accuracy.py` - Added 7 TDD regression tests.
- `STATE.md` - Recorded verification evidence.
- `docs/learned.md` - Added 2-line concept summary.

## check output
```text
pytest backend/tests/test_smm_subtitle_accuracy.py backend/tests/test_smm_ad_banner_and_subtitle_sync.py backend/tests/test_smm_clipper.py backend/tests/test_smm_fast_scene_pipeline.py backend/tests/test_smm_fast_rubric_upgrade.py backend/tests/test_smm_rubric_engine.py backend/tests/test_smm_rubric_sync_and_picker.py backend/tests/test_smm_pipeline_and_telegram_pub.py backend/tests/test_smm_variant_a_quality.py backend/tests/test_smm_self_critic_and_audio.py backend/tests/test_smm_worker.py -q
-> 124 passed, 1 warning in 119.62s (0:01:59)

ruff check scraper/smm_clipper.py scraper/smm_pipeline.py scraper/smm_rubric_engine.py backend/tests/test_smm_subtitle_accuracy.py
-> All checks passed!

alembic heads (in backend/)
-> r8a9b0c1d2e3 (head)

Live verification on downloaded clips:
- clip_390_firibgarlar_scene.mp4: 11 accurate Uzbek phrases (0 hallucinations)
- clip_183_avgust_scene.mp4: 7 accurate Uzbek phrases (0 Persian script)
- clip_388_mario_scene.mp4: 1 phrase ("Yo'q!", 0 "FU!" hallucinations)
```

## Risks and unknowns
- If all Gemini keys hit `429`/`503`, `transcribe_clip_uz_subtitles` falls back to filtered CF Whisper (returning `[]` instead of gibberish if LLM cleanup fails).
- Already-uploaded clips (`#390`, `#388`, `#183`, `#374`) retain their burned-in subtitles until re-cut (`recut`) on Render B after deploy.
- Note: `bot/tests/` was not re-run (no `bot/` files changed).

## Concept to explain to the user
- **Spoken-Weighted Alignment & Multimodal Audio-First ASR:** Subtitr vaqtini ekrandagi qisqa yozuv (`"Kod: 53 06."`) emas, aynan aytilgan uzun jumla (`"To'liq film botimizda. Kod: ellik uch, nol olti."`) bo'yicha hisoblash hamda ovozni matn-tozalash vositachisiz to'g'ridan-to'g'ri audio tushunuvchi modelga berish.

## Next step
- Push changes to `origin/main` and deploy Render B (`smm_worker`), then optionally `recut` queued clips `#390`, `#388` (and `#386`/`#385`/`#384`) so they get clean Uzbek subtitles.
