# Slice Report: 2026-12-06-slice8-vision-promo-and-groupa-requeue

## What was done
1. Hardened `verify_autopilot_media_vision` and `VideoVerifier` against false rejections caused by multi-anime AniToob/streaming-app promo intros (`is_promo_ui`, deeper `candidate_seconds` starting at `95s`, default `chunk_size_mb=20`, and explicit prompt rule 2) while keeping genuine wrong-anime rejections fail-closed.
2. Added 2 TDD tests in `backend/tests/test_slice8_vision_promo_guard.py` and verified all 9 backend slice/worker suites (`43 passed`).
3. Audited all broken series across DB and prepared root-cleanup + Render forward-only requeue for the 9 verified Group A AniToob series.

## Changed files
- `scraper/autopilot_vision_gate.py` - Added `is_promo_ui` / `"promo"` guard and `chunk_size_mb=20` default (+19/-3 lines)
- `scraper/video_verifier.py` - Deeper timestamp seek (`[95, 75, 65, ...]`), `chunk_size_mb=20`, and promo-banner rule in `verify_content` (+4/-4 lines)
- `backend/tests/test_slice8_vision_promo_guard.py` - Added TDD unit tests for promo-UI pass vs genuine mismatch fail-closed

## check output
```text
ruff check backend/tests/test_slice8_vision_promo_guard.py -> All checks passed!
ruff check --select F821 scraper/autopilot_vision_gate.py scraper/video_verifier.py -> All checks passed!
pytest (9 suites: test_slice1..4,6,7,8 + test_catalog_worker + test_bot_flood_wait_guard) -> 43 passed, 1 warning in 7.18s
```

## Risks and unknowns
- Genuine donor-bot corruptions (if an entire AniToob episode contains a wrong anime past 95s without promo UI wording) will fail closed and trigger sequential abort.
- Live DB cleanup & Telegram topic deletion depend on Telegram Bot API (`deleteForumTopic`) and Render auto-deploy finishing cleanly.

## Concept to explain to the user
- **Multi-Frame Intro Bypass + Promo Disambiguation:** Anime fayl boshidagi 30–60 soniyalik reklama/sayt muqovasini aylanib o'tish uchun videoning chuqurroq nuqtalaridan (`95s, 75s, 65s`) kadr olish hamda AI'ga "bu saytning umumiy reklama bannerimi yoki butunlay boshqa serialmi?" degan farqni tushuntirish — xavfsizlikni pasaytirmasdan yolg'on to'xtashlarni yo'qotadi.

## Next step
- Clean the 9 Group A series in PostgreSQL + Telegram topics + Storage and requeue them in `ingest_items`, then observe Render autopilot live ingestion.
