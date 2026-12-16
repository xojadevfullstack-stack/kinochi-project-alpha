# Slice Report: 2026-12-16-uzmovi-inline-markdown-and-card-fix

## What was done
1. Fixed `@UzmovieTV_Bot` inline & card resolution in `scraper/telethon_moderator_pipeline.py`: added `_uzmovie_word_tokens` (Uzbek `’`/`ʻ`/`‘` apostrophe normalization), `_extract_uzmovie_bot_code` (Markdown `* _ ~ \`` stripping + `raw_text` + `?start=` button URL extraction), `_open_uzmovie_card` (`handle_sponsor_lock` + watch/quality button clicks + in-place `get_messages` edit detection + saving `bot_code` to `item.payload` for series handoff), direct video recovery from `refetched`/`cand_msgs`, and `12.0s` polling timeout.
2. Added 4 RED -> GREEN regression tests in `backend/tests/test_uzmovi_reply_and_anitoob_prevision.py` covering Markdown backtick code `` `460` ``, Uzbek apostrophe titles, in-place edited episode menus (`434`), `None`-click video recovery (`cand_msgs`), and `?start=`/button-only cards.
3. Updated `STATE.md` and `docs/learned.md` with verification output and Markdown/in-place edit takeaways, and re-queued `inline: video emas` `tg_inline` `uzmovi` items after pushing.

## Changed files
- `scraper/telethon_moderator_pipeline.py` - Markdown-safe code parsing, inline card/in-place edit resolution, video recovery from `cand_msgs`/`get_messages`, apostrophe token normalization, and series handoff `bot_code` persistence.
- `backend/tests/test_uzmovi_reply_and_anitoob_prevision.py` - 4 new unit tests reproducing and verifying each `@UzmovieTV_Bot` failure mode.
- `STATE.md` - Added verified slice results.
- `docs/learned.md` - Documented Telethon Markdown code unparsing & in-place card edit pattern.

## check output
```text
pytest backend\tests\test_uzmovi_reply_and_anitoob_prevision.py backend\tests\test_bot_first_catalog_cascade.py backend\tests\test_catalog_worker.py backend\tests\test_poster_and_vision_resilience.py -v -> 31 passed, 3 warnings in 4.03s
pytest bot/tests -q -> 129 passed in 13.33s
ruff check backend/tests/test_uzmovi_reply_and_anitoob_prevision.py -> All checks passed!
ruff check --select F821 scraper/telethon_moderator_pipeline.py -> All checks passed!
alembic heads -> l2a3b4c5d6e7 (head)
```

## Risks and unknowns
- `@UzmovieTV_Bot` text mode (`Nom orqali`) returns a button prompt if a title is sent raw without clicking `Nom orqali`; fixing Steps 1–2 (`inline` + Markdown `bot_code` + `_open_uzmovie_card`) bypasses Step 3 for inline matches.
- Render B auto-deploy is disabled, so `Manual Deploy -> Deploy latest commit` is required on Render B before live ticks run the new code.

## Concept to explain to the user
- Telethon `markdown` rejimida `<code>460</code>` ni backtick (`` `460` ``) bilan o'rab berishi va `[Ko'rish]` tugmasi eski xabarni *in-place edit* qilishi — kutubxonachi javondagi kitob raqamini tirnoq ichiga yozib qo'ysa va peshtaxta o'z joyida yangilansa, eski regex bilan bo'sh joyga qarab turib "topilmadi" deyishga o'xshaydi.

## Next step
- Render B da `Manual Deploy -> Deploy latest commit` bosilgach, qayta `queued` qilingan `uzmovi_inline` elementlari jonli nashrga chiqishini tekshirish.
