# Slice Report: 2026-12-16-mcu-dune-winter-queue

## What was done
1. Added MCU Phase 5/6 (2025–2026 up to pre-Doomsday: *Captain America: Brave New World*, *Thunderbolts\**, *The Fantastic Four: First Steps*, *Spider-Man: Brand New Day*), *Dune* (2021, 2024), and *Winter Vibe* (16 holiday/winter films, `is_franchise=False`) to `backend/app/core/franchise_canon.py` (`+96/-1` lines) with RED -> GREEN tests in `backend/tests/test_franchise_canon_mcu_dune_winter.py`.
2. Created live DB collections `mcu` (`id=15`), `dune` (`id=16`), `winter-vibe` (`id=17`), linked already-published MCU movies (`Movie #827` slot `23`, `Movie #918` slot `35`), boosted `15` existing `queued` items (`priority=70..98`), and enqueued `60` verified `uzmovi` (`tg_inline://UzmovieTV_Bot/uzmovi_inline_curated_<id>`) & `asilmedia` (`<id>`) items (`priority=62..99`, `total=75`).
3. Updated `STATE.md` and `docs/learned.md`, and verified live Render A/B health, `/api/v1/collections` (`12` collections incl. `('mcu', 2)`), and `ingest_items` status (`#360393` published, `#360289` `in_progress`).

## Changed files
- `backend/app/core/franchise_canon.py` - Added MCU slots 32–35, `dune` blueprint, `winter-vibe` theme blueprint, and moved `import re` to file top (`E402` fix).
- `backend/tests/test_franchise_canon_mcu_dune_winter.py` - Added RED/GREEN test asserting canonical resolution for MCU 2025–2026, Dune 2, and Winter Vibe.
- `STATE.md` - Recorded verification output, collection seeding, live queue state, and next deployment step.
- `docs/learned.md` - Documented non-numeric inline `source_id` routing and alias ordering.

## check output
```text
backend\.venv\Scripts\python.exe -m pytest backend\tests\test_franchise_canon_mcu_dune_winter.py backend\tests\test_uzmovi_reply_and_anitoob_prevision.py backend\tests\test_catalog_worker.py backend\tests\test_bot_first_catalog_cascade.py backend\tests\test_poster_and_vision_resilience.py -v
-> 32 passed, 3 warnings in 4.04s

backend\.venv\Scripts\python.exe -m ruff check backend/app/core/franchise_canon.py backend/tests/test_franchise_canon_mcu_dune_winter.py
-> All checks passed!

alembic heads
-> l2a3b4c5d6e7 (head)

backend\.venv\Scripts\python.exe -m pytest bot/tests -q
-> 129 passed in 13.20s
```

## Risks and unknowns
- *Avengers: Doomsday* is unreleased and absent from both `uzmovi.net` and `asilmedia.org`, so it was excluded rather than fabricated.
- `@UzmovieTV_Bot` inline search depends on the bot's live catalog parity with `uzmovi.net` (previously `Qorbobo 2/3` `uzmovi:9239, 9240` returned `Hech narsa topilmadi` in the bot even though they were on the website); items missing from `@UzmovieTV_Bot` will fall back cleanly or need `asilmedia` equivalents later.
- Render B currently runs `5902ac0` until manual deploy pushes `franchise_canon.py` updates so newly published `dune`/`winter-vibe`/`mcu` 2025–2026 films auto-link immediately on save.

## Concept to explain to the user
- **Non-Numeric Inline Source ID (`uzmovi_inline_curated_<id>`):** Vebsayt (`uzmovi.net`) ID raqamini bot kodi deb yubormaslik uchun harfli identifikator bilan `tg_inline://` rejimida yuboriladi, aks holda `@UzmovieTV_Bot` da o'sha raqam ostidagi boshqa film kelishi mumkin.

## Next step
- Trigger `Manual Deploy -> Deploy latest commit` on Render B (and Render A) after `git push origin main`, and monitor `ingest_items` as Render B processes `priority=99..62`.
