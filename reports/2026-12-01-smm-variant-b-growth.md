# Slice Report: 2026-12-01-smm-variant-b-growth (with V2 Retention & Quality Overhaul)

## What was done
1. Implemented **SMM Variant B + V2 Daily Mix (`select_daily_slot_mode`)** while preserving `daily_limit = 3` (`["11:00", "16:00", "21:00"]` UTC+5): runs **2x daily 4-Rubrika** (`11:00` morning & `21:00` prime evening) + **1x upgraded `scene`** (`16:00` midday) alternating Movies & TOP Series (`S01E01`, high IMDb), and fixes duplicate rubric headlines & list-wrapped Gemini JSON (`scraper/smm_rubric_planner.py`, `scraper/smm_worker.py`, `scraper/smm_rubric_engine.py`).
2. Implemented **Slice A (`scraper/smm_scene_scorer.py`)**: added `silencedetect` silence penalty (`parse_audio_profile_stderr`, `score_audio_profile`), `silence_end` dialogue boundary snapping (`choose_dialogue_snap_start`, `_snap_start_to_dialogue_sync`) so dialogue is not chopped mid-sentence, and list-wrapped Gemini Vision JSON unwrapping.
3. Implemented **Slice B (`scraper/smm_clipper.py`, `scraper/smm_pipeline.py`)**: replaced tiny `30%` horizontal strip with clean vertical zoom-crop (`crop=min(iw\,ih*1.22):ih`), kept Frame-0 branded cover non-blocking at `0.12s` (3 frames), added Gemini audio-to-Uzbek ASS subtitle transcription (`transcribe_clip_uz_subtitles`) and ASS styling (`build_scene_uz_ass`: top `ContextHook` + bottom-of-video `SceneSub`, without heavy red boxes), plus tighter lead-in (`mapped_peak - min(12.0, duration_sec * 0.45)`).
4. Sharpened captions, YouTube titles, and Bot->Channel CTA (`telegram_pub.py`, `youtube_tiktok_pub.py`, `smm_scene_finder.py`, `bot/handlers/start.py`, `bot/keyboards/inline.py`) and updated live DB `smm_settings.clip_duration_sec = 20`.
5. Rendered & verified live V2 demo clip for `#1213` (*Mashaqqatlar sari* S01E01 -> `variant_b_v2_breaking_bad_1213.mp4`): `start=2885.03s`, `dur=19.63s`, only `0.77s` silence pause (`5.92s–6.69s`), verified all 4 frames & 16kHz Uzbek audio track directly.

## Changed files
- `scraper/smm_scene_scorer.py` - Audio silence penalty, `silence_end` dialogue snap, Vision `[...]` unwrap.
- `scraper/smm_clipper.py` - Vertical `1.22:1` zoom-crop, `0.12s` cover default, `build_scene_uz_ass` & ASS burn-in support.
- `scraper/smm_pipeline.py` - Tighter SRT peak lead-in, `transcribe_clip_uz_subtitles` & `build_scene_uz_ass` integration.
- `scraper/smm_rubric_planner.py` - Added `select_daily_slot_mode` (`2x` rubric + `1x` scene per day).
- `scraper/smm_worker.py` - Wired `select_daily_slot_mode`, `_pick_top_series_episode`, movie/series alternation, morning+evening rubric preemption & publish priority.
- `scraper/smm_rubric_engine.py` - Anti-duplicate rubric `headline` prompt/guard & list-JSON unwrap.
- `scraper/smm_publishers/telegram_pub.py`, `scraper/smm_publishers/youtube_tiktok_pub.py`, `scraper/smm_scene_finder.py` - Curiosity-gap hooks, hashtags, comment triggers.
- `bot/handlers/start.py`, `bot/keyboards/inline.py` - Soft `@MediaPlusOfficial` link & button.
- Tests: `backend/tests/test_smm_scene_scorer.py`, `test_smm_clipper.py`, `test_smm_pipeline_and_telegram_pub.py`, `test_smm_rubric_planner.py`, `test_smm_worker.py`, `test_smm_external_publishers.py`, `bot/tests/test_bot_flow_repair.py`.

## check output
```text
ruff check (modified SMM files) -> All checks passed!
alembic heads -> i9d0e1f2a3b4 (head)
pytest tests/test_smm_scene_scorer.py -q -> 19 passed in 7.43s
pytest tests/test_smm_rubric_planner.py tests/test_smm_pipeline_and_telegram_pub.py tests/test_smm_external_publishers.py tests/test_smm_clipper.py tests/test_smm_facts_clipper.py tests/test_smm_rubric_engine.py -q -> 72 passed in 25.17s
pytest tests/test_smm_worker.py tests/test_smm_policy_gate.py -q -> 38 passed in 13.42s
pytest tests/test_smm_api.py -q -> 10 passed, 1 warning in 4.76s
PYTHONPATH=".;.." pytest bot/tests/ -q -> 116 passed in 13.24s
```

## Risks and unknowns
- Running `test_smm_worker.py` + `test_smm_scene_scorer.py` in the same pytest process causes `sys.modules` / `:memory:` SQLite cross-file bleed (6 failures when combined; 19/19 pass when `test_smm_scene_scorer.py` runs separately and 38/38 pass for worker+policy).
- TikTok trending audio and pinned/auto first comments still require native platform UI not exposed via Zernio API.

## Concept to explain to the user
- **Silence-Snapped Dialogue Scoring + `0.12s` Fast Cover + Audio-Synced ASS Subtitles + `2x` Rubric Mix:** Kesishdan oldin jimjitlik qismlari jarimalanadi va boshlanish nuqtasi gap boshiga (`silence_end`) taqaladi; `0.12s` muqova videoni to'xtatib qo'ymaydi, kadr kattalashtirilib ostiga o'zbekcha sinxron subtitr chiqadi va kuniga 3 ta postning 2 tasi 4-Rubrika bo'ladi.

## Next step
- Get Xoja's approval on `variant_b_v2_breaking_bad_1213.mp4`, commit & push `feat/smm-autopilot` to `origin`, deploy to Render, and monitor 48-hour retention/comment lift.
