# Slice Report: 2026-12-16-focus-lock-and-audit-cleanup

## What was done
1. Added `CATALOG_FOCUS_MIN_PRIORITY` (default `60`) across `IngestService.claim_next`, `QueueManager.claim_next_async`, and `catalog_worker.py` (`_claim_forward_item`, `run_catalog_worker_tick`, `is_catalog_turbo_active`), and disabled `_refresh_forward_queues_if_empty` / `_sync_inline_year_step` while focus lock is active so no non-focus movies consume daily quota.
2. Added `is_heavy_ai_paused()` (`CATALOG_PAUSE_HEAVY_WORK=auto`, on while `priority >= 60` backlog exists even during `asilmedia` cooldown) in `catalog_worker.py`, wired into `smm_worker.py` and `telethon_moderator_pipeline.py` so SMM generation and AI poster backfill/inline stay paused until the focus sprint finishes (`auto-reverts` afterwards).
3. Probed `@UzmovieTV_Bot` for Winter Vibe / MCU / Dune (`0` hits for `Uyda yolg'iz`, `Muzyurak`, `Grinch`, `Muzlik`, `Paddington`, and older MCU; `Dyuna 2024` had `>3.5 GB` Part 1). Audited `#960–#974` Storage files and Vision: deleted wrong matches `M#966` (`Begonalar` <- `yirtqich itlar 2026`) and `M#971` (`Yirtqich: Badlands` <- `Yomonlar Hududi 2024`, Vision `is_match=False`) including topics `13213, 13233`, storage msgs, and SMM rows, and re-queued `#360350` & `#360398`; fixed `M#965`, `M#967` (deduped `#479837`), `M#970`, and linked `M#960`/`M#961` to `MCU` (`collection 15`).

## Changed files
- `backend/app/application/ingest_service.py` - Add `min_priority` filter to `claim_next`.
- `scraper/queue_manager.py` - Forward `min_priority` in `claim_next_async`.
- `scraper/catalog_worker.py` - Add `get_catalog_focus_min_priority`, `is_heavy_ai_paused`, focus-filtered turbo/claim, and skip inline/site refresh under focus lock.
- `scraper/smm_worker.py`, `scraper/telethon_moderator_pipeline.py` - Respect `is_heavy_ai_paused()`.
- `backend/tests/test_catalog_turbo_mode.py`, `STATE.md` - Add Focus Lock / Heavy AI Pause tests (`6/6`) and update state.

## check output
```text
backend/.venv/Scripts/python.exe -m pytest backend/tests/test_catalog_turbo_mode.py backend/tests/test_catalog_worker.py backend/tests/test_smm_worker.py backend/tests/test_movie_multipart_translations.py backend/tests/test_video_verifier_progressive_and_queue_fairness.py -v
-> 57 passed, 3 warnings in 36.67s
backend/.venv/Scripts/ruff.exe check backend/tests/test_catalog_turbo_mode.py scraper/catalog_worker.py scraper/smm_worker.py
-> All checks passed!
alembic heads -> m3b4c5d6e7f8 (head)
pytest bot/tests -q -> 132 passed in 15.40s
```

## Risks and unknowns
- `@UzmovieTV_Bot` does not carry `Uyda yolg'iz`, `Muzyurak`, `Grinch`, `Muzlik`, `Paddington`, or older `MCU`; the remaining `36` focus items wait on `asilmedia` cooldown until `19:20:42` Tashkent (after which Focus Lock + Turbo processes them automatically with SMM/AI Poster paused).

## Concept to explain to the user
- **Priority Focus Lock + Heavy-Load Isolation (Fokus Qulfi):** Katalogda ustuvor maqsad (`Dyuna/Qish/MCU`, `priority >= 60`) tugamaguncha tasodifiy fon yig‘ish, SMM FFmpeg va AI poster butunlay to‘xtatiladi; fokus tugashi bilan barcha tizim o‘zi yana avvalgi tartibga qaytadi.

## Next step
- Push `main` so Render B deploys Focus Lock before `19:20:42` Tashkent, then verify `Dyuna 1/2`, `Uyda yolg'iz 1–3`, `Muzyurak 1/2`, and `MCU` ingestion after `19:20`.
