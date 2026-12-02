# Slice Report: 2026-12-02-smm-quality-slices-1-3

## What was done
1. Implemented Slices 1–3 (`d1a4af4`, `de0a0b4`, `ce873ee`) plus sparse/Telethon/cooldown stability fixes (`a842023`, `88a830d`, `70b3107`): 0-drift per-sentence rubric TTS concatenation, `loudnorm` audio + tight SRT climax locking + `evaluate_rendered_clip_quality` Self-Critic retry, AI Director climax-episode selector (`_choose_best_viral_episode`), `5`-episode anti-repeat filter, and Telethon reconnect / sparse scan ceiling / `45s` transient cooldown.
2. Verified all 12 SMM pytest suites and `ruff check` cleanly after commit `70b3107` (`All checks passed!`, `136 passed in 52.86s`).
3. Executed live 1-day pure-algorithm showcase across all 3 daily slots (`11:00` `#132`/`clip=#50`, `16:00` `#133`/`clip=#52`, `21:00` `#134`/`clip=#51`) and visually inspected extracted frames.

## Changed files
- `scraper/smm_rubric_engine.py` - Per-sentence `concat_tts_segments_exact`, `_trim_pcm_silence`, Gemma 4 fallback models.
- `scraper/smm_rubric_visuals.py` - Subtitle chunk end capped at `sp_en` for 0-drift stop timing.
- `scraper/smm_rubric_planner.py` - `IMDb >= 7.3` gate, `created_at DESC` priority for `yangiliklar`, franchise anti-repeat.
- `scraper/smm_clipper.py` - Replaced `dynaudnorm` with `highpass=f=80` + `loudnorm=I=-16:TP=-1.5:LRA=11`.
- `scraper/smm_scene_finder.py` - Tight `find_viral_scene_target` lock, `translate_srt_window_to_uz`, long-episode line cap, `timeout=45.0`.
- `scraper/smm_scene_scorer.py` - Post-render `evaluate_rendered_clip_quality` and `45s` `503`/`ReadTimeout` cooldown.
- `scraper/smm_pipeline.py` - Tighter scan anchor inside sparse chunk bounds (`+1.0s`), `<=650MB` `allow_multi_probe`, SRT-first subtitles, Self-Critic `1x` retry.
- `scraper/smm_worker.py` - `_choose_best_viral_episode`, `5`-episode anti-repeat, `IMDb >= 7.3` series floor, `_fetch_storage_message_safe`.
- `backend/tests/test_smm_rubric_sync_and_picker.py`, `backend/tests/test_smm_self_critic_and_audio.py`, `backend/tests/test_smm_worker_director.py` - Unit tests for Slices 1–3.

## check output
```text
backend/.venv/Scripts/ruff.exe check ...
All checks passed!

backend/.venv/Scripts/python.exe -m pytest -p no:cacheprovider ... (12 SMM test files)
........................................................................ [ 52%]
................................................................         [100%]
136 passed in 52.86s
```

## Risks and unknowns
- During peak Gemini load (`task-8120` for `#133` *Yigitlar S02E08*), transient `429`/`503`/`ReadTimeout` triggered fast fallback (`45s` cooldown) to OpenCV motion+audio peak + generic hook (`'Bu sahnadan keyin hamma hayratda qoldi!'`); dedicated `gemini_keys` separation (being wired concurrently) or paid Gemini tier reduces fallback frequency.
- Parallel session changes exist in working tree (`scraper/smm_*`, `scraper/video_verifier.py`, etc.) and were intentionally left unstaged.

## Concept to explain to the user
- **Post-Render Self-Critic Gate (Kesib bo'lgandan keyingi o'z-o'zini tekshiruvchi filtr):** Xuddi oshpaz ovqatni stolga tortishdan oldin o'zi bir qoshiq totib ko'rib, tuzi past bo'lsa boshqa qozondan yangisiga almashtirgani kabi, `evaluate_rendered_clip_quality` tayyor bo'lgan MP4 faylning ovoz va kadr hayajonini qayta tekshirib, jim/zerikarli chiqsa zaxira nuqtadan qayta kesadi.

## Next step
- Watch the 3 live showcase clips (`#50`, `#52`, `#51`) in Telegram `smm cliplar` / Admin `/smm` and confirm audio/subtitles/scene excitement on real playback.
