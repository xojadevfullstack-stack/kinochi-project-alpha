import asyncio
from aiogram import Bot
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo, InputMediaPhoto
from aiogram.exceptions import TelegramBadRequest
from services.api_client import api_client
from typing import Optional
import html


def _bot_lang_code_and_rank(raw_lang: str) -> tuple[int, str] | None:
    low = (raw_lang or "").strip().lower()
    if any(k in low for k in ("o'zbek", "ozbek", "uzbek", "uzb")) or low == "uz":
        return 0, "UZ"
    if any(k in low for k in ("rus", "рус")) or low == "ru":
        return 1, "RU"
    if any(k in low for k in ("ingliz", "english", "eng")) or low == "en":
        return 2, "EN"
    return None


def _bot_quality_rank(raw_q: str) -> tuple[int, str]:
    low = (raw_q or "").strip().lower()
    if any(k in low for k in ("4k", "2160", "uhd")):
        return 60, "4K"
    if "1080" in low or "fhd" in low:
        return 50, "1080p"
    if "720" in low:
        return 40, "720p"
    if "480" in low or "sd" in low:
        return 30, "480p"
    if "360" in low:
        return 20, "360p"
    if "cam" in low:
        return 10, "CAMRip"
    if any(k in low for k in ("hdts", "telesync")) or low == "ts":
        return 10, "TS"
    return 0, ""


def format_media_languages_summary(translations: Optional[list]) -> str:
    """Return concise ordered language + best quality string (e.g. 'UZ · RU · EN (1080p)')."""
    if not translations:
        return ""
    langs: dict[str, int] = {}
    best_q_rank = -1
    best_q_label = ""
    for tr in translations:
        if not isinstance(tr, dict):
            continue
        lr = _bot_lang_code_and_rank(tr.get("language") or "")
        if lr is not None:
            langs[lr[1]] = min(langs.get(lr[1], lr[0]), lr[0])
        qr, ql = _bot_quality_rank(tr.get("quality") or tr.get("language") or "")
        if ql and qr > best_q_rank:
            best_q_rank, best_q_label = qr, ql
    ordered = [code for code, _ in sorted(langs.items(), key=lambda kv: kv[1])]
    if not ordered and not best_q_label:
        return ""
    parts = " · ".join(ordered)
    if parts and best_q_label:
        return f"{parts} ({best_q_label})"
    return parts or best_q_label

async def send_movie_info(bot: Bot, chat_id: int, movie: dict, edit_message_id: Optional[int] = None):
    """Sends movie info card with 'Ko'rish' button."""
    title = html.escape(movie.get("title", "Nomsiz kino"))
    desc = html.escape(movie.get("description") or "Ma'lumot mavjud emas.")
    year = movie.get("release_year")
    rating = movie.get("imdb_rating")
    kinochi_rating = movie.get("kinochi_rating")
    kinochi_votes = movie.get("kinochi_votes_count", 0)
    poster_url = movie.get("poster_url")
    code = movie.get("code")
    display_code = movie.get("short_code") or code
    
    is_18 = bool(movie.get("is_18_plus"))
    caption = ""
    if is_18:
        caption += "🔞 <b>18+ Kattalar uchun</b>\n\n"
    caption += f"🎬 <b>{title}</b>\n\n"
    if display_code: caption += f"🔑 <b>Kino kodi:</b> <code>{display_code}</code>\n"
    if year: caption += f"📅 <b>Yil:</b> {year}\n"
    if rating: 
        caption += f"⭐ <b>IMDb:</b> {rating} / 10\n"
    else:
        caption += f"⭐ <b>IMDb:</b> N/A\n"

    if kinochi_rating:
        caption += f"💜 <b>Kinochi:</b> {kinochi_rating:.1f} / 10 ({kinochi_votes} ta ovoz)\n"
    else:
        caption += f"💜 <b>Kinochi:</b> Yangi\n"

    lang_summary = format_media_languages_summary(movie.get("translations"))
    if lang_summary:
        caption += f"🌐 <b>Til:</b> {html.escape(lang_summary)}\n"

    caption += f"\n📝 <b>Tavsif:</b> {desc}"
    
    # Cap description length to avoid Telegram limits
    if len(caption) > 1000:
        caption = caption[:997] + "..."
    
    trailer_url = movie.get("trailer_url")
    
    # Franshizaning boshqa qismlarini tekshirish
    franchise = None
    if code:
        try:
            franchise = await api_client.get_movie_franchise_context(code)
        except Exception:
            franchise = None

    buttons = [
        [InlineKeyboardButton(text="▶ Ko'rish", callback_data=f"watch_m_{code}")],
    ]

    if franchise and franchise.get("timeline_items") and len(franchise["timeline_items"]) > 1:
        total_parts = len(franchise["timeline_items"])
        col_id = franchise.get("collection_id")
        col_name = franchise.get("collection_name", "Franshiza")
        buttons.append([
            InlineKeyboardButton(
                text=f"📚 {col_name} ({total_parts} ta qism)",
                callback_data=f"franchise_m_{code}"
            )
        ])
        if col_id:
            try:
                is_sub = await api_client.check_collection_subscription(col_id, chat_id)
            except Exception:
                is_sub = False
            sub_icon = "🔕" if is_sub else "🔔"
            sub_text = "Obunani bekor qilish" if is_sub else f"Obuna: {col_name[:15]}"
            buttons.append([
                InlineKeyboardButton(
                    text=f"{sub_icon} {sub_text}",
                    callback_data=f"sub_col_{col_id}_{code}"
                )
            ])

    buttons.append([
        InlineKeyboardButton(text="⭐ Baholash", callback_data=f"rate_m_{code}"),
        InlineKeyboardButton(text="💬 Fikrlar", callback_data=f"reviews_m_{code}")
    ])
    
    if trailer_url:
        buttons.append([InlineKeyboardButton(text="🎬 Treyler", callback_data=f"trailer_m_{code}")])
        
    buttons.append([InlineKeyboardButton(text="⚠️ Xatolikni bildirish", callback_data=f"report_m_{code}")])
    buttons.append([
        InlineKeyboardButton(text="◀️ Ortga", callback_data="menu_catalog"),
        InlineKeyboardButton(text="❌ Yopish", callback_data="delete_msg")
    ])
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)
    
    try:
        if edit_message_id:
            if poster_url:
                try:
                    await bot.edit_message_media(
                        chat_id=chat_id,
                        message_id=edit_message_id,
                        media=InputMediaPhoto(media=poster_url, caption=caption, parse_mode="HTML"),
                        reply_markup=keyboard
                    )
                except TelegramBadRequest:
                    # Fallback if poster is invalid or media cannot be edited
                    await bot.edit_message_text(
                        chat_id=chat_id,
                        message_id=edit_message_id,
                        text=caption,
                        parse_mode="HTML",
                        reply_markup=keyboard
                    )
            else:
                await bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=edit_message_id,
                    text=caption,
                    parse_mode="HTML",
                    reply_markup=keyboard
                )
        else:
            if poster_url:
                try:
                    await bot.send_photo(chat_id=chat_id, photo=poster_url, caption=caption, parse_mode="HTML", reply_markup=keyboard)
                except TelegramBadRequest:
                    # Fallback if poster is invalid
                    await bot.send_message(chat_id=chat_id, text=caption, parse_mode="HTML", reply_markup=keyboard)
            else:
                await bot.send_message(chat_id=chat_id, text=caption, parse_mode="HTML", reply_markup=keyboard)
        return True
    except TelegramBadRequest as e:
        print(f"Error sending movie info: {e}")
        return False

async def send_series_info(bot: Bot, chat_id: int, series: dict, edit_message_id: Optional[int] = None):
    """Sends series info card with seasons buttons."""
    title = html.escape(series.get("title", "Nomsiz serial"))
    desc = html.escape(series.get("description") or "Ma'lumot mavjud emas.")
    year = series.get("release_year")
    rating = series.get("imdb_rating")
    kinochi_rating = series.get("kinochi_rating")
    kinochi_votes = series.get("kinochi_votes_count", 0)
    poster_url = series.get("poster_url")
    series_id = series.get("id")
    
    seasons = series.get("seasons", [])
    
    is_18 = bool(series.get("is_18_plus"))
    caption = ""
    if is_18:
        caption += "🔞 <b>18+ Kattalar uchun</b>\n\n"
    caption += f"🎬 <b>{title}</b>\n\n"
    if series_id: caption += f"🔑 <b>Serial kodi:</b> <code>s_{series_id}</code>\n"
    if year: caption += f"📅 <b>Yil:</b> {year}\n"
    if rating: 
        caption += f"⭐ <b>IMDb:</b> {rating} / 10\n"
    else:
        caption += f"⭐ <b>IMDb:</b> N/A\n"

    if kinochi_rating:
        caption += f"💜 <b>Kinochi:</b> {kinochi_rating:.1f} / 10 ({kinochi_votes} ta ovoz)\n"
    else:
        caption += f"💜 <b>Kinochi:</b> Yangi\n"

    caption += f"\n📝 <b>Tavsif:</b> {desc}\n\n📚 <b>Fasllar:</b> Quyidan faslni tanlang:"
    
    if len(caption) > 1000:
        caption = caption[:997] + "..."
    
    # Build seasons keyboard
    rows = []
    current_row = []
    
    # Sort seasons by number
    seasons = sorted(seasons, key=lambda s: s.get("season_number", 0))
    
    for s in seasons:
        s_id = s.get("id")
        s_num = s.get("season_number")
        current_row.append(InlineKeyboardButton(text=f"{s_num}-Mavsum", callback_data=f"show_season_{series_id}_{s_id}"))
        if len(current_row) == 2: # 2 buttons per row
            rows.append(current_row)
            current_row = []
            
    if current_row:
        rows.append(current_row)

    async def _fetch_watch_status() -> dict:
        try:
            from app.core.watch_history import get_series_watch_status
            return await get_series_watch_status(chat_id, series_id)
        except Exception:
            return {}

    async def _fetch_sub_status() -> bool:
        try:
            return await api_client.check_series_subscription(series_id, chat_id)
        except Exception:
            return False

    status_info, is_sub = await asyncio.gather(_fetch_watch_status(), _fetch_sub_status())
    if isinstance(status_info, dict) and status_info.get("is_fully_completed"):
        rows.append([InlineKeyboardButton(text="✅ To'liq ko'rilgan", callback_data="ignore_history")])
    else:
        rows.append([InlineKeyboardButton(text="✅ Ko'rib bo'ldim", callback_data=f"history_complete_series_{series_id}")])

    sub_text = "🔕 Obunani bekor qilish" if is_sub else "🔔 Yangi qismlarga obuna bo'lish"
    rows.append([InlineKeyboardButton(text=sub_text, callback_data=f"sub_series_{series_id}")])

    rows.append([
        InlineKeyboardButton(text="⭐ Baholash", callback_data=f"rate_s_{series_id}"),
        InlineKeyboardButton(text="💬 Fikrlar", callback_data=f"reviews_s_{series_id}")
    ])

    trailer_url = series.get("trailer_url")
    
    if trailer_url:
        rows.append([InlineKeyboardButton(text="🎬 Treyler", callback_data=f"trailer_s_{series_id}")])
        
    rows.append([InlineKeyboardButton(text="⚠️ Xatolikni bildirish", callback_data=f"report_s_{series_id}")])
    rows.append([
        InlineKeyboardButton(text="◀️ Ortga", callback_data="menu_catalog"),
        InlineKeyboardButton(text="❌ Yopish", callback_data="delete_msg")
    ])
        
    keyboard = InlineKeyboardMarkup(inline_keyboard=rows)
    
    try:
        if edit_message_id:
            if poster_url:
                try:
                    await bot.edit_message_media(
                        chat_id=chat_id,
                        message_id=edit_message_id,
                        media=InputMediaPhoto(media=poster_url, caption=caption, parse_mode="HTML"),
                        reply_markup=keyboard
                    )
                except TelegramBadRequest:
                    await bot.edit_message_text(
                        chat_id=chat_id,
                        message_id=edit_message_id,
                        text=caption,
                        parse_mode="HTML",
                        reply_markup=keyboard
                    )
            else:
                await bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=edit_message_id,
                    text=caption,
                    parse_mode="HTML",
                    reply_markup=keyboard
                )
        else:
            if poster_url:
                try:
                    await bot.send_photo(chat_id=chat_id, photo=poster_url, caption=caption, parse_mode="HTML", reply_markup=keyboard)
                except TelegramBadRequest:
                    await bot.send_message(chat_id=chat_id, text=caption, parse_mode="HTML", reply_markup=keyboard)
            else:
                await bot.send_message(chat_id=chat_id, text=caption, parse_mode="HTML", reply_markup=keyboard)
        return True
    except TelegramBadRequest as e:
        print(f"Error sending series info: {e}")
        return False
        
EPISODES_PER_PAGE = 40


def build_season_episodes_markup(
    series_id: int,
    season_id: int,
    episodes: list[dict],
    page: int = 1,
    page_size: int = EPISODES_PER_PAGE,
) -> tuple[InlineKeyboardMarkup, int, int, list[dict]]:
    """Build paginated episode inline keyboard safely under Telegram's 100-button limit."""
    sorted_episodes = sorted(episodes, key=lambda e: e.get("episode_number", 0))
    total = len(sorted_episodes)
    safe_page_size = max(1, min(page_size, 80))
    total_pages = max(1, (total + safe_page_size - 1) // safe_page_size)
    page = max(1, min(page, total_pages))

    start = (page - 1) * safe_page_size
    page_eps = sorted_episodes[start : start + safe_page_size]

    rows: list[list[InlineKeyboardButton]] = []
    current_row: list[InlineKeyboardButton] = []
    for e in page_eps:
        e_num = e.get("episode_number")
        e_code = e.get("code")
        current_row.append(InlineKeyboardButton(text=f"{e_num}-qism", callback_data=f"watch_e_{e_code}"))
        if len(current_row) == 4:
            rows.append(current_row)
            current_row = []
    if current_row:
        rows.append(current_row)

    if total_pages > 1:
        info_btn = InlineKeyboardButton(
            text=f"📄 {page}/{total_pages}",
            callback_data=f"cat_info:{page}:{total_pages}:{total}",
        )
        prev_btn = (
            InlineKeyboardButton(
                text="◀️ Oldingi" if total_pages == 2 else "◀️",
                callback_data=f"show_season_{series_id}_{season_id}_{page - 1}",
            )
            if page > 1
            else InlineKeyboardButton(text="▪️", callback_data="cat_noop")
        )
        next_btn = (
            InlineKeyboardButton(
                text="Keyingi ▶️" if total_pages == 2 else "▶️",
                callback_data=f"show_season_{series_id}_{season_id}_{page + 1}",
            )
            if page < total_pages
            else InlineKeyboardButton(text="▪️", callback_data="cat_noop")
        )
        if total_pages == 2:
            rows.append([prev_btn, info_btn, next_btn])
        else:
            first_btn = (
                InlineKeyboardButton(
                    text="⏪",
                    callback_data=f"show_season_{series_id}_{season_id}_1",
                )
                if page > 1
                else InlineKeyboardButton(text="▪️", callback_data="cat_noop")
            )
            last_btn = (
                InlineKeyboardButton(
                    text="⏩",
                    callback_data=f"show_season_{series_id}_{season_id}_{total_pages}",
                )
                if page < total_pages
                else InlineKeyboardButton(text="▪️", callback_data="cat_noop")
            )
            rows.append([first_btn, prev_btn, info_btn, next_btn, last_btn])

    rows.append([
        InlineKeyboardButton(text="◀️ Serialga qaytish", callback_data=f"back_to_series:{series_id}"),
        InlineKeyboardButton(text="📂 Katalog", callback_data="menu_catalog"),
    ])
    rows.append([
        InlineKeyboardButton(text="❌ Yopish", callback_data="delete_msg"),
    ])

    return InlineKeyboardMarkup(inline_keyboard=rows), page, total_pages, page_eps


async def send_season_info(
    bot: Bot,
    chat_id: int,
    season: dict,
    edit_message_id: Optional[int] = None,
    series_poster: str = None,
    page: int = 1,
    is_page_turn: bool = False,
):
    """Sends season info card with paginated episodes buttons."""
    s_num = season.get("season_number", 0)
    title = html.escape(season.get("title") or f"{s_num}-Mavsum")
    desc = html.escape(season.get("description") or "")
    poster_url = season.get("poster_url") or series_poster
    season_id = season.get("id")
    series_id = season.get("series_id")

    episodes = season.get("episodes", [])
    keyboard, page, total_pages, page_eps = build_season_episodes_markup(
        series_id=series_id,
        season_id=season_id,
        episodes=episodes,
        page=page,
    )

    caption = f"📚 <b>{title}</b>\n\n"
    if desc:
        caption += f"📝 <i>{desc}</i>\n\n"
    if total_pages > 1 and page_eps:
        first_num = page_eps[0].get("episode_number")
        last_num = page_eps[-1].get("episode_number")
        caption += f"▶️ <b>Qismni tanlang:</b> ({first_num}–{last_num} / Jami: {len(episodes)} ta, Sahifa {page}/{total_pages})"
    else:
        caption += "▶️ <b>Qismni tanlang:</b>"

    if len(caption) > 1000:
        caption = caption[:997] + "..."

    try:
        if edit_message_id:
            if is_page_turn:
                try:
                    await bot.edit_message_caption(
                        chat_id=chat_id,
                        message_id=edit_message_id,
                        caption=caption,
                        parse_mode="HTML",
                        reply_markup=keyboard,
                    )
                    return True
                except TelegramBadRequest as exc:
                    if "message is not modified" in str(exc).lower():
                        return True
                    await bot.edit_message_text(
                        chat_id=chat_id,
                        message_id=edit_message_id,
                        text=caption,
                        parse_mode="HTML",
                        reply_markup=keyboard,
                    )
                    return True
            if poster_url:
                try:
                    await bot.edit_message_media(
                        chat_id=chat_id,
                        message_id=edit_message_id,
                        media=InputMediaPhoto(media=poster_url, caption=caption, parse_mode="HTML"),
                        reply_markup=keyboard
                    )
                except TelegramBadRequest as exc:
                    if "message is not modified" in str(exc).lower():
                        return True
                    await bot.edit_message_text(
                        chat_id=chat_id,
                        message_id=edit_message_id,
                        text=caption,
                        parse_mode="HTML",
                        reply_markup=keyboard
                    )
            else:
                await bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=edit_message_id,
                    text=caption,
                    parse_mode="HTML",
                    reply_markup=keyboard
                )
        else:
            if poster_url:
                try:
                    await bot.send_photo(chat_id=chat_id, photo=poster_url, caption=caption, parse_mode="HTML", reply_markup=keyboard)
                except TelegramBadRequest:
                    await bot.send_message(chat_id=chat_id, text=caption, parse_mode="HTML", reply_markup=keyboard)
            else:
                await bot.send_message(chat_id=chat_id, text=caption, parse_mode="HTML", reply_markup=keyboard)
        return True
    except TelegramBadRequest as e:
        print(f"Error sending season info: {e}")
        return False


async def send_collection_info(bot: Bot, chat_id: int, collection: dict, edit_message_id: Optional[int] = None) -> bool:
    """Sends collection / franchise info card with all its timeline parts."""
    col_id = collection.get("id")
    name = html.escape(collection.get("name", "To'plam"))
    desc = html.escape(collection.get("description") or "Kinokoinotning barcha qismlarini to'liq ketma-ketlikda tomosha qiling.")
    poster_url = collection.get("poster_url") or collection.get("banner_url")
    items = collection.get("items", [])
    total = len(items)

    try:
        is_sub = await api_client.check_collection_subscription(col_id, chat_id)
    except Exception:
        is_sub = False

    sub_icon = "🔕" if is_sub else "🔔"
    sub_text = "Obunani bekor qilish" if is_sub else "Yangi qismlarga obuna bo'lish"

    caption = (
        f"🌌 <b>{name}</b> (Franshiza Xronologiyasi)\n\n"
        f"📚 Kinokoinotning barcha qismlarini to'liq voqealar ketma-ketligi bo'yicha tomosha qiling!\n\n"
        f"📝 <b>Tavsif:</b> {desc}\n\n"
        f"🔢 Jami qismlar: <b>{total} ta</b>\n"
        f"<i>Kerakli film ustiga bosib tomosha qilishingiz mumkin:</i>"
    )

    if len(caption) > 1000:
        caption = caption[:997] + "..."

    # Sort items by chronological order
    sorted_items = sorted(items, key=lambda x: x.get("chronological_order") or 0)
    buttons = []
    for idx, it in enumerate(sorted_items, 1):
        m = it.get("movie")
        s = it.get("series")
        if m:
            m_title = m.get("title", "")
            m_year = f" ({m.get('release_year')})" if m.get("release_year") else ""
            m_code = m.get("code")
            buttons.append([
                InlineKeyboardButton(
                    text=f"#{idx}-qism: {m_title}{m_year}",
                    callback_data=f"select_m_{m_code}"
                )
            ])
        elif s:
            s_title = s.get("title", "")
            s_year = f" ({s.get('release_year')})" if s.get("release_year") else ""
            buttons.append([
                InlineKeyboardButton(
                    text=f"#{idx}-qism: {s_title}{s_year}",
                    callback_data=f"search_series_{s.get('id')}"
                )
            ])

    if col_id:
        buttons.append([
            InlineKeyboardButton(
                text=f"{sub_icon} {sub_text}",
                callback_data=f"sub_col_{col_id}"
            )
        ])

    from config import settings
    base_site = getattr(settings, "WEBSITE_URL", "https://kinochi-project-alpha.vercel.app").rstrip('/')
    slug = collection.get("slug") or col_id
    buttons.append([
        InlineKeyboardButton(text="🌐 Saytda to'liq ko'rish", web_app=WebAppInfo(url=f"{base_site}/collections/{slug}")),
        InlineKeyboardButton(text="❌ Yopish", callback_data="delete_msg")
    ])

    keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)

    try:
        if edit_message_id:
            if poster_url:
                try:
                    await bot.edit_message_media(
                        chat_id=chat_id,
                        message_id=edit_message_id,
                        media=InputMediaPhoto(media=poster_url, caption=caption, parse_mode="HTML"),
                        reply_markup=keyboard
                    )
                except TelegramBadRequest:
                    await bot.edit_message_text(
                        chat_id=chat_id,
                        message_id=edit_message_id,
                        text=caption,
                        parse_mode="HTML",
                        reply_markup=keyboard
                    )
            else:
                await bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=edit_message_id,
                    text=caption,
                    parse_mode="HTML",
                    reply_markup=keyboard
                )
        else:
            if poster_url:
                try:
                    await bot.send_photo(chat_id=chat_id, photo=poster_url, caption=caption, parse_mode="HTML", reply_markup=keyboard)
                except TelegramBadRequest:
                    await bot.send_message(chat_id=chat_id, text=caption, parse_mode="HTML", reply_markup=keyboard)
            else:
                await bot.send_message(chat_id=chat_id, text=caption, parse_mode="HTML", reply_markup=keyboard)
        return True
    except TelegramBadRequest as e:
        print(f"Error sending collection info: {e}")
        return False
