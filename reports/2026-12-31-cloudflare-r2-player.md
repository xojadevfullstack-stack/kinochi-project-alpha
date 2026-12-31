# Slice Report: 2026-12-31-cloudflare-r2-player

## What was done
1. Added nullable `external_stream_url VARCHAR(1024)` column to `movie_translations` and `episode_translations` (`z6c7d8e9f0a1`, revising `y5b6c7d8e9f0`), updated `GET /api/v1/stream/url` to return HTTPS R2 URLs directly without requiring `STREAM_SERVICE_URL` (preserving VPS HMAC fallback and analytics), and added admin-only `PATCH /api/v1/stream/translations/{movie|episode}/{id}`.
2. Updated website `getStreamableTranslations(list, { allowVps })`, `WebVideoPlayerModal.tsx` types, `movie/[code]/page.tsx`, `series/[id]/page.tsx`, and `SeasonEpisodesSection.tsx` so items with HTTPS R2 URLs unlock the existing HTML5 player immediately.
3. Added reusable Primary Red (`#E50914`) `R2UrlInlineButton.tsx` in Admin Panel movies and series episode pages, plus `scripts/colab_r2_upload.py` for zero-local-bandwidth Google Colab -> R2 uploads.

## Changed files
- `backend/alembic/versions/z6c7d8e9f0a1_add_external_stream_url_columns.py` - Adds/drops `external_stream_url`.
- `backend/app/infrastructure/db/models/translation.py` - ORM column on both translation models.
- `backend/app/domain/movies/entities.py`, `backend/app/domain/series/entities.py`, `backend/app/api/v1/movies.py` - Schema exposure.
- `backend/app/api/v1/stream.py` - External R2 URL priority + admin `PATCH` endpoint with HTTPS validation and cache invalidation.
- `backend/tests/test_external_stream_r2.py` - Migration, `stream/url` R2 fallback, and admin `PATCH` validation tests.
- `website/lib/streamHelpers.mjs`, `website/components/media/{WebVideoPlayerModal,SeasonEpisodesSection}.tsx`, `website/app/{movie/[code],series/[id]}/page.tsx`, `website/tests/streamHelpers.test.mjs` - Player gating and tests.
- `admin-panel/components/R2UrlInlineButton.tsx`, `admin-panel/app/movies/page.tsx`, `admin-panel/app/series/[seriesId]/seasons/[seasonId]/page.tsx` - Inline `R2` link modal.
- `scripts/colab_r2_upload.py` - Google Colab HTTP/Telegram -> Cloudflare R2 multipart uploader.

## check output
```text
Backend RED:  3 failed, 2 warnings in 2.45s
Backend GREEN: 5 passed, 1 warning in 4.52s (PYTEST_EC=0)
Alembic heads: z6c7d8e9f0a1 (head) (ALEMBIC_EC=0)
Ruff: 0 new errors (5 pre-existing in series/entities.py and translation.py)
Website: 8/8 pass (NODE_EC=0), tsc --noEmit (TSC_EC=0)
Admin Panel: tsc --noEmit (ADMIN_TSC_EC=0)
Colab uploader: py_compile (COLAB_PY_EC=0)
```

## Risks and unknowns
- Browser HTML5 `<video>` requires MP4 (H.264/AAC); MKV/HEVC files trigger the codec fallback to Telegram bot.
- Public `r2.dev` URLs can be hotlinked until Cloudflare WAF/Referer rules or signed URLs are configured.
- Migrations `y5b6c7d8e9f0` and `z6c7d8e9f0a1` must be pushed and applied to live Postgres before the Admin Panel `R2` button persists URLs.

## Concept to explain to the user
- **Hybrid Storage (Cloudflare R2 + Telegram):** Premyera va ko'p ko'riladigan kinolar tez va `$0` trafik bilan ochiladigan Cloudflare R2 da turadi (mehmonxonadagi tayyor TV), qolgan yuzlab eski kinolar esa bepul va limitsiz Telegram Storage arxivida saqlanadi (ombordagi arxiv).

## Next step
- Commit & push (`y5b6c7d8e9f0` + `z6c7d8e9f0a1` + website/admin changes), apply migrations on live Postgres, test 1 real MP4 via `scripts/colab_r2_upload.py` -> Admin `R2` button -> website player; then fix `website/lib/api.ts` SSR `cookies()` to drop `SITE /` from `2.5–5.7s` to `~200ms`.
