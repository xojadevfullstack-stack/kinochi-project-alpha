# Slice Report: 2026-12-07-periodic-tile-guard-and-s1089-reset

## What was done
1. Fixed `_is_periodic_tile_style`, `analyze_poster_style`, `used_alt_textless`, and `_verify_rendered_poster_quality` in `backend/app/infrastructure/external/poster_localizer.py` by adding `_has_positive_periodic_motif` so `badge_motif="none"`, negated phrases ("no periodic chemical..."), or unverified Vision hallucinations never trigger Breaking Bad green periodic squares (`[12] Yu`, `[62] Xu`) on non-Breaking-Bad posters like *Classroom of the Elite* (`S#1089`).
2. Reset `S#1089` (*Yuqori sinfga xush kelibsiz*) and `S#1095` (*Dunyo oxiridagi garem*, which re-ran 39s before `07e1d60` pushed) back to their clean original SFW TMDb URLs so Render's new deployed code renders them cleanly.
3. Added TDD regression test `test_periodic_tile_does_not_trigger_on_none_or_non_chemical_hallucination` in `backend/tests/test_poster_localizer.py`.

## Changed files
- `backend/app/infrastructure/external/poster_localizer.py` - `_has_positive_periodic_motif` guard, `"none"` short-circuit, `alt_style` badge isolation, and quality gate rejection of misplaced periodic tiles
- `backend/tests/test_poster_localizer.py` - TDD regression test (`RED -> GREEN`)
- `STATE.md`, `docs/learned.md` - Session tracking and concept notes updated

## check output
```text
.\backend\.venv\Scripts\python.exe -m pytest backend\tests\test_poster_localizer.py backend\tests\test_poster_backfill_pacing_and_uzbek_titles.py backend\tests\test_posters_storage.py -v
-> 71 passed, 1 warning in 7.22s

.\backend\.venv\Scripts\python.exe -m ruff check backend\app\infrastructure\external\poster_localizer.py backend\tests\test_poster_localizer.py
-> All checks passed!

$env:PYTHONPATH=".;bot"; .\backend\.venv\Scripts\python.exe -m pytest bot\tests\ -q
-> 122 passed in 6.93s

cd backend; .\.venv\Scripts\alembic.exe heads
-> l2a3b4c5d6e7 (head)
```

## Risks and unknowns
- Genuine periodic-table posters (e.g. *Breaking Bad*) require Vision's `style_brief` or `title_motifs` to positively mention periodic/chemical squares (`badge_motif="periodic_tile"` directly in `render_uzbek_title_on_poster` continues working unchanged).
- Render takes ~1-3 minutes after push to deploy the updated container before the next backfill run picks up `S#1089` and `S#1095`.

## Concept to explain to the user
- **Explicit Enum Short-Circuit + Positive Motif Verification:** Vision `"none"` qaytarganda matnli qidiruvga tushmaslik va "yo'q" inkor gaplarini motif deb o'qimaslik.

## Next step
- Render deployidan so'ng `S#1089` (*Yuqori sinfga xush kelibsiz*) va `S#1095` (*Dunyo oxiridagi garem*) yangi posterlarini tekshirish.
