# Slice Report: 2026-12-14-smm-ad-banner-and-subtitle-sync

## What was done
1. Hardened `smm_scene_scorer.py` & `smm_pipeline.py` so gambling banners (`has_ad_banner=True`) always force `is_clean=False` and `scene_rejected=True` (never bypassed by corner `blur_boxes`), `check_frames_for_ads_or_nsfw` inspects up to `4` sampled frames (`0, 2, 4, 6, 8`) and fails CLOSED (`vision_failed=True, is_clean=False`) when Gemini Vision keys exist and all models time out/error, scorer timeouts fail closed when `check_vision=True`, and `cap.release()` is safely guarded under `if cv2 is not None:` (`low_ram max_zones=1` OOM bound preserved).
2. Prioritized dubbed Uzbek audio transcription (`transcribe_clip_uz_subtitles`) BEFORE OpenSubtitles SRT fallback (`translate_srt_window_to_uz`) in `smm_pipeline.py`, and added `pts_scale` (`0.98` when `copyright_shield=True`) to `build_scene_uz_ass` in `smm_clipper.py` so subtitles track `setpts=0.98*(PTS-STARTPTS)` frame-accurately.
3. Added `6` TDD regression tests in `backend/tests/test_smm_ad_banner_and_subtitle_sync.py` (all failed RED first, then passed GREEN), updated `STATE.md` and `docs/learned.md`.

## Changed files
- `scraper/smm_scene_scorer.py` - Force `is_clean=False` on `has_ad_banner=True`, inspect 4-5 window frames, fail-closed Vision fallback when API keys exist, remove `not blur_boxes` loophole on `has_ad_banner`, guard `cap.release()`.
- `scraper/smm_pipeline.py` - Fail-closed scorer timeouts when `check_vision=True`, run `transcribe_clip_uz_subtitles` before `translate_srt_window_to_uz`, pass `pts_scale=0.98 if copyright_shield else 1.0`.
- `scraper/smm_clipper.py` - Add `pts_scale: float = 1.0` timestamp scaling to `build_scene_uz_ass` while keeping `max_zones=1 if low_ram else 4` Render 512MB OOM bound intact.
- `backend/tests/test_smm_ad_banner_and_subtitle_sync.py` - 6 unit/pipeline regression tests for ad-banner blocking and subtitle sync.
- `STATE.md` - Updated In progress slice & Last verification section.
- `docs/learned.md` - Documented Fail-Closed Vision Ad Screening & PTS-Scaled Audio-First Subtitles.

## check output
```text
.\backend\.venv\Scripts\python.exe -m pytest backend\tests\test_smm_ad_banner_and_subtitle_sync.py backend\tests\test_smm_scene_scorer.py backend\tests\test_smm_clipper.py backend\tests\test_smm_pipeline_and_telegram_pub.py backend\tests\test_smm_policy_gate.py backend\tests\test_smm_fast_scene_pipeline.py backend\tests\test_smm_variant_a_quality.py backend\tests\test_smm_self_critic_and_audio.py backend\tests\test_smm_worker.py -v
-> 128 passed, 1 warning in 28.08s

.\backend\.venv\Scripts\python.exe -m pytest bot\tests\ -q
-> 122 passed in 5.05s

.\backend\.venv\Scripts\python.exe -m ruff check scraper\smm_scene_scorer.py scraper\smm_pipeline.py scraper\smm_clipper.py backend\tests\test_smm_ad_banner_and_subtitle_sync.py
-> All checks passed!

.\backend\.venv\Scripts\python.exe -m ruff check --select F821 scraper\smm_scene_scorer.py scraper\smm_pipeline.py scraper\smm_clipper.py
-> All checks passed!

alembic heads -> l2a3b4c5d6e7 (head)
```

## Risks and unknowns
- If Telegram clip audio has very noisy background SFX/music without clear speech, Whisper may return fewer lines and fall back to OpenSubtitles (`srt_blocks`), which preserves subtitles instead of blank output.
- Render B still needs `Manual Deploy` (with auto-deploy disabled) after push to pick up these fixes and clean/re-cut `#75` if desired.

## Concept to explain to the user
- **Fail-Closed xavfsizlik filtratsiyasi va Audio-Birinchi PTS-sinxron subtitr:** Vision API javob bermay qolsa ("ReadTimeout") yoki burchakda oddiy logo blur bo'lsa ham qimor banneri bo'lgan sahnani "toza" deb o'tkazib yubormaslik, subtitrlarni esa avval begona inglizcha SRT faylidan emas, bevosita dublyaj qilingan o'zbekcha audiodan chiqarib video tezlashtirishiga (`0.98x`) moslashtirishdir.

## Next step
- Push Slice 4 (and `b7c791c` if pending) to `origin/main` upon user approval and trigger Manual Deploy on Render B; optionally re-cut clip `#75` cleanly.
