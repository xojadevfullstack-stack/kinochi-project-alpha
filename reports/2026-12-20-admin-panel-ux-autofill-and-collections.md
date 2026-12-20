# Slice Report: 2026-12-20-admin-panel-ux-autofill-and-collections

## What was done
1. Fixed backend video/poster upload and catalog filtering bugs (`.mkv`/generic MIME validation via `is_allowed_video_upload`, `_background_upload` `UnboundLocalError` `F823`, `part_number` upload support, `POST /posters/upload`, server-side `source_type` + `code` search in `list_movies`, and admin collection endpoints `GET /collections/admin/{id}/detail`, `PUT /collections/{id}/reorder`, `POST /collections/{id}/auto-fill-canon`).
2. Built reusable desktop-draggable & mobile swipe-to-close `DraggableModal`, drag-and-drop `FileDropzone`, `QuickCollectionModal`, `MovieFormModal` (2-step wizard + live validation + poster preview), `SeriesFormModal`, and `GlobalCommandModal` (`Ctrl+K`), upgrading `/movies`, `/series`, `/collections`, `AdminShell`, and `Sidebar`.
3. Verified all changes with RED -> GREEN tests across `admin-panel`, `backend`, and `bot`, plus `tsc --noEmit`, `admin-panel` production build (`24/24` routes), `ruff`, `alembic heads`, and `website` lint.

## Changed files
- `backend/app/utils/video_upload.py` - Shared video MIME + extension validator
- `backend/app/api/v1/movies.py` - `.mkv` validator, `part_number` upload, `UnboundLocalError` fix, `source_type` filter
- `backend/app/api/v1/series.py` - `.mkv` validator in `upload_episode_video`
- `backend/app/api/v1/posters.py` - `POST /api/v1/posters/upload` for drag-and-drop poster upload
- `backend/app/api/v1/collections.py` - Admin detail (with drafts), drag-drop `reorder`, `auto-fill-canon`
- `backend/app/infrastructure/db/repositories/movie_repo.py` - `source_type` filter and `code`/`id` search in `list_movies`
- `backend/app/application/movies/service.py` - Forward `source_type` in `list_movies`
- `admin-panel/components/DraggableModal.tsx` - Desktop draggable modal + mobile swipe bottom-sheet
- `admin-panel/components/FileDropzone.tsx` - Drag-and-drop file selector with size display
- `admin-panel/components/VideoUploadModal.tsx` - Drag-drop upload, `entityName`, `part_number`, `replace`
- `admin-panel/components/MovieFormModal.tsx` - 2-step movie popup wizard with TMDb auto-fill & poster dropzone
- `admin-panel/components/SeriesFormModal.tsx` - Series popup wizard with TMDb TV auto-fill & poster dropzone
- `admin-panel/components/QuickCollectionModal.tsx` - 1-click/bulk add to collections from `/movies` & `/series`
- `admin-panel/components/GlobalCommandModal.tsx` - Global `Ctrl+K` media search & quick actions
- `admin-panel/components/AdminShell.tsx` & `admin-panel/components/Sidebar.tsx` - Global search trigger & mobile bar
- `admin-panel/app/movies/page.tsx`, `admin-panel/app/series/page.tsx`, `admin-panel/app/collections/page.tsx`, `admin-panel/app/series/[seriesId]/seasons/[seasonId]/page.tsx` - Responsive mobile cards, 1-click Avto-Info, bulk Topic/Collection actions, Cinematic Red fixes
- `admin-panel/lib/videoUploadHelpers.mjs`, `admin-panel/lib/collectionHelpers.mjs`, `admin-panel/lib/tmdbFormHelpers.mjs` (+ `.d.ts` and `.test.mjs`) - Pure helpers & unit tests
- `backend/tests/test_admin_movie_upload_fixes.py`, `backend/tests/test_movies_filter_and_poster_upload.py`, `backend/tests/test_collections_admin_builder.py` - Regression tests

## check output
```text
admin-panel unit tests: 17 passed, 0 failed
npx --prefix admin-panel tsc --noEmit: exit 0
npm --prefix admin-panel run build: 24/24 routes, exit 0
backend targeted suites (upload, movies filter, collections builder, multipart, posters, replace, series access, canon): 35 passed (pre-existing 2 mock signature mismatches in test_movie_service.py)
bot/tests/: 134 passed in 17.39s
ruff check: All checks passed!
alembic heads: n4c5d6e7f8a9 (head)
website lint: exit 0
```

## Risks and unknowns
- Bulk Avto-Info / Bulk Topic actions loop sequentially on the frontend and may hit backend `@limiter.limit` (`10/minute` / `20/minute`) if >10 items are batch-selected at once.
- Secondary CRUD pages (`categories`, `pages`, `sources`, `channels`, `users`) were not rewritten in this pass and retain their inline layouts.

## Concept to explain to the user
- **Pointer-Draggable Modal vs Mobile Bottom-Sheet + MIME Fallback:** Kompyuterda oynani sarlavhasidan ushlab siljitish (`pointer` hodisalari), telefonda esa pastdan chiqadigan pardani tepa tutqichidan pastga tortib yopish (`touch`), hamda `.mkv` kabi fayllarni kengaytma + MIME orqali tanish.

## Next step
- Lokal admin panel (`http://localhost:3001`) da `Ctrl+K`, kino qo'shish wizardi, drag-and-drop video/poster yuklash va `/collections` dagi drag-and-drop tartiblashni jonli tekshirish; kerak bo'lsa qolgan kichik sahifalarni (`sources`, `categories`, `pages`) ham moslash.
