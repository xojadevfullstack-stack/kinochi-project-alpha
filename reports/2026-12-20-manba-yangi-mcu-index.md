# Slice Report: 2026-12-20-manba-yangi-mcu-index

## What was done
1. Built and ran idempotent `scripts/index_manba_yangi_topics.py` using Bot API `forwardMessage` -> `copyMessage` -> `deleteMessage` so all 25 valid topics in `Manba Yangi` (`-1003847632555`) — including `#990..#995`, `2724.1 MB` `Qasoskorlar: Qiyomat kuni` (*Avengers: Doomsday*, `topic=13357`, `M#1009`, `code=5071`), and 18 Marvel/Spider-Man Multiverse films (`topic=13359..13394`) — were copied to Storage (`-1003762157591`), validated with `final_check("movie", ...)`, published (`publish_status='published'`), and replied to inside each topic.
2. Expanded `CANON_FRANCHISES["mcu"]` (`36..55`) in `backend/app/core/franchise_canon.py`, linked all 25 films cleanly into `mcu` (`collection_id=15`, total `30` items with zero `chronological_order` collisions), and repaired truncated/English metadata on `M#991`, `M#995`, `M#1012`, and `M#1014` against verified TMDb metadata.
3. Added RED/GREEN unit tests (`backend/tests/test_franchise_canon_mcu_dune_winter.py`, `backend/tests/test_index_manba_yangi_topics.py`), updated `STATE.md`, and documented why live auto-indexing remained inactive (`AUTO_INDEX_DRY_RUN=True`, `AUTO_INDEX_ALLOWED_CHAT_IDS=[]`).

## Changed files
- `backend/app/core/franchise_canon.py` - Added MCU Phase 6 / Multiverse items `36..55` (`Avengers: Doomsday`, `Guardians Holiday Special`, and 18 Marvel legacy/Spider-Man films).
- `backend/tests/test_franchise_canon_mcu_dune_winter.py` - Added tests covering `Avengers: Doomsday`, `Holiday Special`, and Multiverse canon resolution.
- `scripts/index_manba_yangi_topics.py` - Idempotent Bot API indexer, TMDb enrichment, Uzbek genre/description normalization, `final_check` gate, and `mcu` collection linking.
- `backend/tests/test_index_manba_yangi_topics.py` - Unit tests for topic coverage, caption/genre helpers, media meta extraction, and `copy_topic_video_via_bot`.
- `STATE.md` - Recorded completion, verification evidence, and live auto-index env prerequisite.

## check output
```text
$env:PYTHONPATH="."; backend\.venv\Scripts\ruff.exe check backend/app/core/franchise_canon.py backend/tests/test_franchise_canon_mcu_dune_winter.py backend/tests/test_index_manba_yangi_topics.py scripts/index_manba_yangi_topics.py
All checks passed!

pushd backend; .\.venv\Scripts\alembic.exe heads; popd
n4c5d6e7f8a9 (head)

backend\.venv\Scripts\pytest.exe backend/tests/test_index_manba_yangi_topics.py backend/tests/test_franchise_canon_mcu_dune_winter.py -q
6 passed, 1 warning in 7.51s

backend\.venv\Scripts\pytest.exe bot/tests/ -q
134 passed in 16.85s
```

## Risks and unknowns
- Render A live `AUTO_INDEX` requires setting `AUTO_INDEX_DRY_RUN=false` and `AUTO_INDEX_ALLOWED_CHAT_IDS=-1003847632555` in Render A environment variables; otherwise future topic posts only log dry-run decisions.
- Pre-existing `backend/tests/test_admission_gate.py::test_final_check_valid_and_invalid` still fails (`1 failed, 16 passed` across that batch) because it asserts a `2500 MB` rejection while `MAX_FILE_SIZE_BYTES` in `admission_gate.py` is `4000 * 1024 * 1024`.
- `M#1009` (`Qasoskorlar: Qiyomat kuni`, `2724.1 MB`) is currently a low-quality cam/pirate copy per user confirmation; when a clean release arrives, replace its video translation cleanly.

## Concept to explain to the user
- **Bot API `forwardMessage + copyMessage` patterni:** Telegram'da `Userbot` (oddiy akkaunt) `2 GB` dan katta faylni qayta yubora olmaydi va boshqa sessiya `file_id` ni `BOT_TOKEN` o'qiy olmaydi; bot esa server ichida xabarni vaqtincha **forward** qilib o'zining `file_id` sini oladi, so'ng toza **copy** qilib vaqtincha xabarni o'chiradi — xuddi omborchi yuk mashinasidan qutini bir soniya skanerga tutib, shtrix-kodni o'qigach toza tokchaga yorliq bilan qo'yganidek.

## Next step
- Enable `AUTO_INDEX_DRY_RUN=false` and `AUTO_INDEX_ALLOWED_CHAT_IDS=-1003847632555` on Render A if live topic auto-indexing is desired for future uploads.
