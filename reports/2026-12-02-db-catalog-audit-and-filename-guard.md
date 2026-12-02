# Slice Report: 2026-12-02-db-catalog-audit-and-filename-guard

## What was done
1. Ran Variant 1 zero-quota metadata & storage audit across all `133` series (`3 496`->`3 497` episodes) and `99` movies against `STORAGE_CHANNEL_ID` (`-1003762157591`), plus targeted Vision/Telethon diagnostics on ambiguous items (`#846` movie fan-animation confirmation and `#1011`/`#1131` storage message inspection).
2. Fixed 3 false-positive bugs in `detect_filename_episode_anomaly` (`Title_{season}_{ep}_1080.mp4` underscore pairs, video resolutions like `_1920x1080_` mimicking `20x108`, and duplicate upload tags like `115(1).mp4` / `Hunter22(1).mp4`) via strict RED -> GREEN TDD in `backend/tests/test_autopilot_vision_gate.py`.
3. Updated `STATE.md`, `docs/learned.md`, and categorized every anomaly cleanly to request user confirmation before any DB/topic cleanup.

## Changed files
- `scraper/autopilot_vision_gate.py` - Added explicit underscore resolution stripping, `S2_12`/`_{season}_{ep}_` pair handling, and duplicate `(N)` upload-tag whitelist when `expected_episode` is present in stem.
- `backend/tests/test_autopilot_vision_gate.py` - Added regression test `test_detect_filename_episode_anomaly_avoids_false_positives_and_catches_real_shifts`.
- `STATE.md` - Recorded catalog audit findings, current Vision quota block (`429`/`503`/`ReadTimeout`), and next cleanup approval step.
- `docs/learned.md` - Documented `\b` underscore boundary pitfall and metadata-first catalog audit pattern.

## check output
```text
$ ruff check scraper/autopilot_vision_gate.py backend/tests/test_autopilot_vision_gate.py
All checks passed!

$ cd backend && alembic heads
j0e1f2a3b4c5 (head)

$ pytest backend/tests/test_autopilot_vision_gate.py backend/tests/test_quota_budget_and_vision_hardening.py backend/tests/test_gemini_key_separation.py backend/tests/test_video_verifier.py backend/tests/test_poster_localizer.py backend/tests/test_smm_rubric_sync_and_picker.py backend/tests/test_smart_enricher_regression.py -q
92 passed, 1 warning in 13.17s

$ PYTHONPATH=. pytest bot/tests/ -q
116 passed in 12.12s
```

## Risks and unknowns
- `7` numeric-filename series (`Gachiakuta #1131`, `Ishlayotgan yovuz qirol #1116`, `Casus oila #1042`, `Sening to abadiyating ildizlari #1058`, `Solo Leveling #1015`, `Qahramon bo'lish #1017`, `Yovvoyi oxirgi boshliq #1024`) and `37` single-episode `0-anomaly` series still require Gemini Vision spot-checking once daily free-tier RPD quota resets (currently shared key returns `429 Quota Exceeded` on Flash models and `503`/`ReadTimeout` on Gemma 4).
- `19` of the `28` shifted/mixed multi-episode series (including `#1036 Qora klever`, `#1011 Bleach`, `#1020 Po'lat alximik`, `#1049 Oshi no Ko`, `#1109 Belzebub`) require explicit user approval before deleting or re-indexing production DB rows.

## Concept to explain to the user
- **Explicit Underscore Word-Boundary & Two-Phase Catalog Audit**: Regex'dagi `\b` chegarasi `_` belgisini ajratuvchi deb bilmaydi (`Yigitlar_1_2` va `_1920x1080_`), shu bois `(?:^|[\W_])` ishlatish shart; katta katalogni tekshirishda esa avval `0` kvotali fayl nomi/davomiylik auditi bilan aniq xatolarni ajratib, Vision API ni faqat noma'lum raqamli fayllarga qaratish bepul limitni tejaydi.

## Next step
- Obtain user confirmation from Xoja on the exact cleanup buckets (`#846` movie, `#1037 E303`, missing `#1035 E58` / `#1063 E18`, `#1085`/`#1047` wrong-anime E1, `21` shifted single-ep series, and multi-episode shifted series).
