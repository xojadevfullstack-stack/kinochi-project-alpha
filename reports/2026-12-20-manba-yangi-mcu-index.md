# Slice Report: 2026-12-20-manba-yangi-mcu-index

## What was done
1. Built and ran idempotent `scripts/index_manba_yangi_topics.py` using Bot API `forwardMessage` -> `copyMessage` -> `deleteMessage` so all 25 valid topics in `Manba Yangi` (`-1003847632555`) — including `#990..#995`, `2724.1 MB` `Qasoskorlar: Qiyomat kuni` (*Avengers: Doomsday*, `topic=13357`, `M#1009`, `code=5071`), and 18 Marvel/Spider-Man Multiverse films (`topic=13359..13394`) — were copied to Storage (`-1003762157591`), validated with `final_check("movie", ...)`, published (`publish_status='published'`), and replied to inside each topic.
2. Reordered `CANON_FRANCHISES["mcu"]` (`1..57`) by true story-event causality (`voqealar bo'yicha`) and release order (`release_order`), adding `Shang-Chi` (`39`), `Eternals` (`41`), `Guardians Holiday Special` (`47`, before `Vol. 3`), `Logan` (`51`, before `Deadpool & Wolverine` `52`), placing pre-MCU Spider-Man / Blade / Daredevil / Elektra / Punisher / Ghost Rider / Venom / Spider-Verse before their MCU crossovers, `Across the Spider-Verse` (`43`) & `Morbius` (`44`) after `No Way Home` (`42`), and `Avengers: Doomsday` strictly last (`57`); resynced all `30` MCU `collection_items` in live Postgres with zero collisions and flushed collection caches.
3. Added RED/GREEN unit tests (`backend/tests/test_franchise_canon_mcu_dune_winter.py`, `backend/tests/test_index_manba_yangi_topics.py`), updated `STATE.md`, and verified `ruff`, `alembic heads`, backend tests, and `bot/tests/`.

## Changed files
- `backend/app/core/franchise_canon.py` - Ordered full 57-item MCU + Multiverse chronology by story events (`chronological_order`) and release date (`release_order`).
- `backend/tests/test_franchise_canon_mcu_dune_winter.py` - Added story-event causality assertions (`No Way Home`, `Morbius`, `Logan < Deadpool & Wolverine`, `Holiday Special < Vol. 3`, `Doomsday == 57`).
- `scripts/index_manba_yangi_topics.py` - Idempotent Bot API indexer, TMDb enrichment, Uzbek normalization, `final_check` gate, and idempotent `mcu` order resync.
- `backend/tests/test_index_manba_yangi_topics.py` - Unit tests for topic coverage, caption/genre helpers, media meta extraction, and `copy_topic_video_via_bot`.
- `STATE.md` - Updated state tracking, check outputs, and Render A auto-index env reminder.

## check output
```text
$env:PYTHONPATH="."; backend\.venv\Scripts\ruff.exe check backend/app/core/franchise_canon.py backend/tests/test_franchise_canon_mcu_dune_winter.py backend/tests/test_index_manba_yangi_topics.py scripts/index_manba_yangi_topics.py
All checks passed!

pushd backend; .\.venv\Scripts\alembic.exe heads; popd
n4c5d6e7f8a9 (head)

backend\.venv\Scripts\pytest.exe backend/tests/test_franchise_canon_mcu_dune_winter.py backend/tests/test_index_manba_yangi_topics.py backend/tests/test_bootstrap_f0.py -q
12 passed, 2 warnings in 9.98s

backend\.venv\Scripts\pytest.exe bot/tests/ -q
134 passed in 17.13s
```

## Risks and unknowns
- Render A live `AUTO_INDEX` requires setting `AUTO_INDEX_DRY_RUN=false` and `AUTO_INDEX_ALLOWED_CHAT_IDS=-1003847632555` in Render A environment variables; otherwise future topic posts only log dry-run decisions.
- Pre-existing `backend/tests/test_admission_gate.py::test_final_check_valid_and_invalid` still fails (`1 failed, 16 passed` across that batch) because it asserts a `2500 MB` rejection while `MAX_FILE_SIZE_BYTES` in `admission_gate.py` is `4000 * 1024 * 1024`.
- `M#1009` (`Qasoskorlar: Qiyomat kuni`, `2724.1 MB`) is currently a low-quality cam/pirate copy per user confirmation; replace its video when a clean release arrives.

## Concept to explain to the user
- **Causal Story-Event Graph (`Voqealar bo'yicha topologik tartib`):** Multikoinot filmlarini chiqish sanasi emas, voqea sabab-oqibati bo'yicha qo'yish (masalan, *Logan* va *Bleyd* -> *Dedpul va Rosomaxa* dan oldin, *Morbius* va *O'rgimchak odam: Koinotlar tarmog'i* -> *Uyga yo'l yo'q* afsunidan keyin, *Qasoskorlar: Qiyomat kuni* eng oxirida) xuddi serial fasllarini syujet uzilmaydigan tartibda tomosha qilishga o'xshaydi.

## Next step
- Enable `AUTO_INDEX_DRY_RUN=false` and `AUTO_INDEX_ALLOWED_CHAT_IDS=-1003847632555` on Render A if live topic auto-indexing is desired for future uploads.
