# Slice Report: 2026-12-23-channel-digest-6grid-studio

## What was done
1. Updated batched Telegram channel digest defaults to **6 items per batch** (`should_flush_digest`, `build_digest_batches`, `build_digest_messages`, `CHANNEL_DIGEST_BATCH_SIZE=6`) so every post forms a symmetric **3×2 visual poster grid** and **2×3 inline button grid** with zero orphan buttons.
2. Upgraded `backend/app/core/channel_digest_visuals.py` with `fetch_digest_poster_entries` (preserving `(num, title)` mapping per downloaded poster) and `_rounded_card` bottom footer strips (`#1..#6` Cinema Red pill + truncated title inside a `1080×950` canvas) so poster artwork is never covered by corner badges.
3. Prefixed inline button text with item numbers (`🎬 1. So'nggi guvoh / Qo'zg'olon`) for 1-to-1 parity between banner cards, caption list, and deep-link buttons; verified with RED->GREEN tests (`51 passed`, `144 passed`), `ruff`, `alembic heads`, and sent live 6-movie preview to `@XOJAorg` Saved Messages.

## Changed files
- `backend/app/core/channel_digest_visuals.py` - `1080×950` 3×2 studio poster cards with dedicated bottom index+title footer strip and positional poster fetching.
- `backend/app/core/channel_digest.py` - 6-item batch defaults (`max_items_per_msg=6`, `batch_size=6`) and numbered title-only inline buttons.
- `backend/tests/test_channel_digest.py` - Updated batch/column/button assertions and `test_build_digest_banner_bytes_renders_6_card_3x2_studio_grid`.
- `STATE.md` - Recorded 6-grid studio slice verification and commit state.
- `reports/2026-12-23-channel-digest-6grid-studio.md` - Slice report.

## check output
```text
$ backend\.venv\Scripts\python.exe -m pytest backend/tests/test_channel_digest.py backend/tests/test_channel_digest_schema.py backend/tests/test_channel_digest_wiring.py backend/tests/test_smm_worker.py backend/tests/test_topic_alerts_and_smm_routing.py
======================= 51 passed, 1 warning in 16.56s ========================

$ backend\.venv\Scripts\python.exe -m pytest bot/tests/
============================= 144 passed in 9.59s =============================

$ backend\.venv\Scripts\python.exe -m ruff check --select F821,E9,F823 backend/app/core/channel_digest.py backend/app/core/channel_digest_visuals.py backend/tests/test_channel_digest.py
All checks passed!

$ cd backend && .venv\Scripts\python.exe -m alembic heads
o5d6e7f8a9b0 (head)
```

## Risks and unknowns
- Render B/A must deploy the pushed commit before live channel posts switch from `9`-item to `6`-item `3×2` layout.
- If a backlog of `41` pending entries flushes all at once, `6`-item batches send `7` messages (`6×6 + 5`); `20–21` Dec items can be marked `skipped` if only today's batch should publish.

## Concept to explain to the user
- **Symmetric Grid Batching (`3×2` Poster + `2×3` Buttons):** `6` talik partiya har ikki ko'rinishda (rasmda `3×2`, tugmada `2×3`) yetim element qoldirmaydi, raqam + nom esa poster tagidagi alohida poydevor chizig'ida turib poster san'atini to'sib qo'ymaydi — xuddi striming vitrinasida film plakatining ostida tartib raqami va nomi yozilgan toza kartochka kabi.

## Next step
- Confirm Render B/A deployment of the commit and decide whether pending `20–21` Dec digest items should also publish or be marked `skipped`.
