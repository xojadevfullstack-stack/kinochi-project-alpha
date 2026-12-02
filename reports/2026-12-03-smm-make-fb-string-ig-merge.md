# Slice Report: 2026-12-03-smm-make-fb-string-ig-merge

## What was done
1. `backend/app/core/smm_stats.py` dagi `_extract_make_items` Make.com Facebook webhook qaytargan noto'g'ri `"{\"items\": {...}, {...}}"` satrini `json.JSONDecoder().raw_decode` yordamida barcha `15` ta obyektga ajratadigan qilindi (natijada Facebook'dan `2` ta real layk va `19/27` post bazaga tushdi).
2. `_match_and_apply_external_items` Instagram'ning bir post uchun `6` tadan keladigan qatorlarini (`90` qator = `15 x 6`) `max()` bilan birlashtirib keyingi `0` larning oldingi qiymatlarni o'chirib yuborishini to'xtatdi va `>= 5` postda bir xil `views=18` (hardcoded sample Post ID) chiqsa soxta ko'paytirishni rad etuvchi anti-clone himoyasi qo'shildi.
3. Jonli DB sinovida barcha 5 tarmoq ko'rsatkichlari yozildi (`4 186` ko'rish, `90` layk, `6` izoh, `10` saqlash, `112` post).

## Changed files
- `backend/app/core/smm_stats.py` - Added `raw_decode` malformed string parser and `max()` multi-bundle merge + anti-clone guard
- `backend/tests/test_smm_stats.py` - Added TDD tests for malformed Make FB string and multi-bundle IG merge
- `STATE.md`, `reports/2026-12-03-smm-make-fb-string-ig-merge.md` - Session protocol documentation updates

## check output
```text
ruff check backend/app/core/smm_stats.py backend/tests/test_smm_stats.py: All checks passed!
pytest tests/test_smm_stats.py tests/test_smm_tokens.py tests/test_smm_api.py tests/test_smm_clip_numbering.py tests/test_smm_pipeline_and_telegram_pub.py tests/test_alembic.py -v: 48 passed, 2 warnings in 11.17s
pytest bot/tests/ -q: 116 passed in 10.93s
```

## Risks and unknowns
- Instagram `Get post insights` Make senariysida hali bitta namuna ID (`18141033175642162`, `views=18`) ga bog'langanligi sababli anti-clone himoyasi soxta `15 x 18 = 270` ko'rish qo'shilishining oldini oladi; to'liq dinamik `views` uchun Zernio'dagi 2-tekin slotga Instagram ulash kifoya.
- Facebook Make `List Posts` moduli videoni ko'rish sonini (`views`) bermagani uchun FB `likes` (`2`) va `shares` keladi, `views: 0` qoladi.

## Concept to explain to the user
- **Streaming `raw_decode` Recovery + Anti-Clone Metric Guard:** Tashqi webhook noto'g'ri JSON qavssiz massiv qaytarsa ham baytma-bayt obyektlarni ajratib olish va bir nechta postga bir xil nusxa ko'rsatkich yozilib ketishini bloklash.
- **Analogy:** Pochta qopidan yirtilib tushgan alohida xatlarni ketma-ket terib olish va bitta nusxa chek barcha xatlarga yopishib qolganda soxta yig'indini hisobga qo'shmaslik kabi.

## Next step
- Render `main` deployidan keyin `/smm` sahifasini ochib **"Make (IG/FB) yangila"** bosilganda Facebook'da ham `Layk: 2` va Instagram/YouTube/TikTok/Telegram hammasi to'liq chiqishini tekshirish.
