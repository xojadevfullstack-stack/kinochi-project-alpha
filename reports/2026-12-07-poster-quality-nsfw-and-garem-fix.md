# Slice Report: 2026-12-07-poster-quality-nsfw-and-garem-fix

## What was done
1. Wired `_verify_rendered_poster_quality` into BOTH `edit_poster_with_cloudflare` branches in `backend/app/infrastructure/external/poster_localizer.py` so uncleaned background original titles (`SAINIK`, DVD/credits) are rejected before Telegram upload.
2. Upgraded `_verify_rendered_poster_quality` Vision prompt to reject leftover foreign title/credits (`broken_text`) and explicit nudity/hentai/bath artwork (`nsfw=true`), and gated `reference_bytes=None` unconstrained textless fallback behind `not is_adult` (propagating `is_18_plus` from `backend/app/api/v1/posters.py`).
3. Updated live PostgreSQL: `S#1095` `title` -> `'Dunyo oxiridagi garem'` (preserving `'Dunyo oxiridagi haram'` in `search_aliases`) + reset `S#1095` & `M#923` `poster_url` back to their original SFW TMDb URLs.

## Changed files
- `backend/app/infrastructure/external/poster_localizer.py` - Cloudflare quality-gate check, leftover-text & `nsfw` rejection, and `is_adult` alt-textless guard
- `backend/app/api/v1/posters.py` - Pass `is_adult=bool(getattr(obj, "is_18_plus", False))` into poster localization
- `backend/tests/test_poster_localizer.py` - 2 TDD regression tests (`test_cloudflare_output_must_pass_quality_gate_before_upload`, `test_adult_media_skips_unconstrained_textless_and_quality_gate_blocks_nsfw`)
- `STATE.md`, `docs/learned.md` - Session tracking and concept notes updated

## check output
```text
.\backend\.venv\Scripts\python.exe -m pytest backend\tests\test_poster_localizer.py backend\tests\test_poster_backfill_pacing_and_uzbek_titles.py backend\tests\test_posters_storage.py backend\tests\test_smm_worker.py -v
-> 100 passed, 1 warning in 18.66s

.\backend\.venv\Scripts\python.exe -m ruff check backend\app\infrastructure\external\poster_localizer.py backend\app\api\v1\posters.py backend\tests\test_poster_localizer.py
-> All checks passed!

$env:PYTHONPATH=".;bot"; .\backend\.venv\Scripts\python.exe -m pytest bot\tests\ -q
-> 122 passed in 6.67s

cd backend; .\.venv\Scripts\alembic.exe heads
-> l2a3b4c5d6e7 (head)
```

## Risks and unknowns
- Render picks up this fix after deploying the pushed commit; if `M#923` (*Askar*, 1993 VHS cover) still cannot be cleaned without leaving `SAINIK`, the quality gate will now reject it instead of uploading a broken poster.
- Render's Redis 7-day skip keys / cached API movie/series responses clear on TTL or next successful backfill localization.

## Concept to explain to the user
- **Unified Post-Render Quality & NSFW Gate + `is_adult` Twin Constraint:** Cloudflare natijasini ham yakuniy Vision sifat/NSFW nazoratidan o'tkazish va `18+` seriallarda begona `reference_bytes=None` fan-artga almashtirmaslik.

## Next step
- Render deployidan so'ng `S#1095` (*Dunyo oxiridagi garem*) va `M#923` (*Askar*) natijalarini tekshirish.
