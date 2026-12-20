# Slice Report: 2026-12-21-movie-video-caption-limit

## What was done
1. Diagnosed why Movie `#1037` (*Kapitan Amerika: Fuqarolar urushi*, `3319.3 MB`, indexed cleanly to Storage `#8062`) failed to send on `▶️ Ko'rish` (`⚠️ Videoni yuborishda xatolik yuz berdi`): `movies.description` is `1120` chars (`3` movies in DB exceed `950` chars); `info_sender.py` capped the poster caption at `1000` chars, while `movie_sender.py` and `translation_callback.py` sent untruncated `>1024`-char captions, causing both `bot.send_video` and `bot.copy_message` to fail with `TelegramBadRequest: message caption is too long`.
2. Added `format_movie_video_caption(title, description, max_len=1000)` in `bot/utils/movie_sender.py` (HTML-entity-safe truncation + `html.escape`) and wired it into both `send_movie_to_user` and `translation_callback.py::process_translation_selection` (`+27/-4` prod diff).
3. Added RED->GREEN regression tests in `bot/tests/test_movie_caption_limit.py` simulating Telegram's strict `1024`-char caption error and updated `STATE.md` and `docs/learned.md`.

## Changed files
- `bot/utils/movie_sender.py` - Added entity-safe `format_movie_video_caption` (`max_len=1000`) and used it in `send_movie_to_user`.
- `bot/handlers/translation_callback.py` - Reused `format_movie_video_caption` and fixed unescaped movie HTML caption.
- `bot/tests/test_movie_caption_limit.py` - Added 2 RED->GREEN tests for `>1024`-char descriptions and HTML escaping.
- `STATE.md`, `docs/learned.md`, `reports/2026-12-21-movie-video-caption-limit.md` - Tracking and report updates.

## check output
```text
bot/tests/: 141 passed in 9.21s
ruff check bot/utils/movie_sender.py bot/handlers/translation_callback.py bot/tests/test_movie_caption_limit.py --select F821,E9,F823: All checks passed!
alembic heads: o5d6e7f8a9b0 (head)
```

## Risks and unknowns
- Render A requires `~2–3` minutes to build and deploy this commit before `#1037` (`▶️ Ko'rish`) starts delivering the video cleanly.
- `episode_sender.py::format_episode_caption` already caps `season_description` at `150` chars, though extremely long `series_title` values (>900 chars) are not capped separately.

## Concept to explain to the user
- **Telegram `1024` Belgilik Media Caption Chegarasi:** Video va rasm xabarlarida Telegram caption uzunligini `1024` belgi bilan cheklaydi; matnni HTML teg va `&amp;` larni buzmasdan oldindan `1000` belgidan oshirmaslik `send_video` va `copy_message` xatolarini bartaraf etadi.
- **Analogy:** Pochta qutisiga sig‘adigan etiketka qirqish — qog‘oz sig‘masa, ichidagi katta posilka (`3.3 GB` video) umuman jo‘natilmay qaytib keladi.

## Next step
- Wait `~2–3` minutes for Render A deploy and retry pressing `▶️ Ko'rish` on `#1037 Kapitan Amerika: Fuqarolar urushi` (`5108`).
