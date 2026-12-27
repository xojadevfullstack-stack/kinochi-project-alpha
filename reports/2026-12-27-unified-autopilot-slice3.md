# Slice Report: 2026-12-27-unified-autopilot-slice3

## What was done
1. Added `classify_vision_outcome(ok, err_msg)` to `scraper/autopilot_vision_gate.py` separating `publish`, `retry_later` (`vision_unavailable`, `429`, `resource_exhausted`, `timeout`, `unconfirmed`, `inconclusive`), and hard `reject` (confirmed mismatches).
2. Created `scraper/low_ram_relay.py` (`71` lines) providing `build_low_ram_transfer_kwargs()` (`connection_count=1`, `part_size_kb=512`), `validate_relay_eligibility()` (hard-blocking `forwards_allowed=False`, enforcing `110 MB` free RAM and `700 MB` default relay cap within Telegram `2/4 GB`), and `stream_url_to_chunks()` (`<= 512 KB` streaming chunks with mid-stream cap).
3. Updated `auto_pick_catalog_movie()` in `scraper/smm_worker.py` to exclude `ts`/`camrip`/`hdts`/`cam`/`240p`/`360p` sources while keeping legacy `NULL`-quality movies eligible.

## Changed files
- `scraper/autopilot_vision_gate.py` - Added `classify_vision_outcome()` (+20 lines)
- `scraper/low_ram_relay.py` - New low-RAM (`1-conn`) chunked relay module (+71 lines)
- `scraper/smm_worker.py` - Excluded `TS`/`CAMRip`/`240p`/`360p` from SMM auto-pick (+3 lines)
- `backend/tests/test_consensus_and_relay_slice3.py` - 3 TDD tests (RED -> GREEN)

## check output
```text
pytest backend/tests/test_consensus_and_relay_slice3.py backend/tests/test_smm_worker.py backend/tests/test_telegram_channel_parser.py -q
74 passed, 1 warning in 213.31s (0:03:33)

ruff check scraper/autopilot_vision_gate.py scraper/low_ram_relay.py scraper/smm_worker.py backend/tests/test_consensus_and_relay_slice3.py
All checks passed!
```

## Risks and unknowns
- `stream_url_to_chunks()` transfer throughput on Render Free `0.1 vCPU` is `UNKNOWN` until benchmarked on the live container.
- `classify_vision_outcome()` is pure and tested; wiring `retry_later` persistence into donor/ingest DB loops happens with Slice 4 integration.

## Concept to explain to the user
- **Tri-State Consensus Gate (Uch holatli tekshiruv):** Vision Gate da "ha" yoki "yo'q" o'rniga uchta qaror — `publish` (tasdiqlandi), `reject` (aniq boshqa film), `retry_later` (kvota/429/noaniq kadr — o'chirmasdan keyinroq qayta tekshirish). Xuddi pasport tekshiruvda xatolik bo'lsa odamni chiqarib yubormasdan, tekshiruv xonasiga vaqtincha taklif qilishdek.

## Next step
- Implement `Unified Autopilot — Slice 4`: Telegram global public channel search adapter (`noforwards=False`) + pluggable external Search API adapter (Brave/Tavily, gracefully skipping when API key unset).
