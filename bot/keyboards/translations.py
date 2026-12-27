from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

def format_quality_label(raw_lang: str) -> str:
    """Formats translation/quality label with clean icons."""
    lang = (raw_lang or "O'zbekcha").strip()
    l_lower = lang.lower()
    if "4k" in l_lower or "2160" in l_lower or "uhd" in l_lower:
        return f"💎 {lang}"
    elif "1080" in l_lower or "fhd" in l_lower:
        return f"🍿 {lang}"
    elif "720" in l_lower or "hd" in l_lower:
        return f"🎬 {lang}"
    elif "480" in l_lower or "sd" in l_lower:
        return f"📱 {lang}"
    elif "360" in l_lower:
        return f"⚡ {lang}"
    return f"🎙 {lang}"

def format_translation_label(t: dict) -> str:
    """Format part label if part_number is present, otherwise delegate to quality label."""
    raw_lang = (t.get("language") or "O'zbekcha").strip()
    part_num = t.get("part_number")
    if part_num is not None:
        if "qism" in raw_lang.lower():
            return f"🎞 {raw_lang}"
        return f"🎞 {part_num}-qism · {raw_lang}"
    return format_quality_label(raw_lang)


def _lang_rank(raw_lang: str) -> int:
    low = (raw_lang or "").strip().lower()
    if any(k in low for k in ("o'zbek", "ozbek", "uzbek", "uzb")) or low == "uz":
        return 0
    if any(k in low for k in ("rus", "рус")) or low == "ru":
        return 1
    if any(k in low for k in ("ingliz", "english", "eng")) or low == "en":
        return 2
    return 3


def _quality_rank(raw_q: str) -> int:
    low = (raw_q or "").strip().lower()
    if any(k in low for k in ("4k", "2160", "uhd")):
        return 60
    if "1080" in low or "fhd" in low:
        return 50
    if "720" in low:
        return 40
    if "480" in low or "sd" in low:
        return 30
    if "360" in low:
        return 20
    if any(k in low for k in ("camrip", "hdcam", "hdts", "telesync", "ts")):
        return 10
    if "240" in low:
        return 0
    return 15


def _sort_translations(translations: list) -> list:
    return sorted(
        translations,
        key=lambda t: (
            t.get("part_number") is None,
            t.get("part_number") or 0,
            _lang_rank(t.get("language") or ""),
            -_quality_rank(t.get("quality") or t.get("language") or ""),
            t.get("id") or 0,
        ),
    )


def get_translations_keyboard(item_type: str, item_code: str, translations: list) -> InlineKeyboardMarkup:
    """
    Builds a keyboard to select a translation/quality/studio or movie part.
    item_type is either 'M' for Movie or 'E' for Episode.
    callback_data format: tr_<type>_<code>_<translation_id>
    """
    builder = InlineKeyboardBuilder()

    for t in _sort_translations(translations):
        label = format_translation_label(t)
        builder.button(
            text=label,
            callback_data=f"tr_{item_type}_{item_code}_{t['id']}"
        )

    builder.adjust(1) # One button per row
    return builder.as_markup()


def build_movie_parts_nav_keyboard(item_code: str, current_tr: dict, translations: list) -> InlineKeyboardMarkup | None:
    """Build Prev/Next inline buttons when watching a multi-part movie in Telegram bot."""
    parts = [t for t in _sort_translations(translations) if t.get("part_number") is not None]
    if len(parts) < 2 or current_tr.get("part_number") is None:
        return None
    cur_idx = next((i for i, p in enumerate(parts) if p.get("id") == current_tr.get("id")), None)
    if cur_idx is None:
        return None
    row: list[InlineKeyboardButton] = []
    if cur_idx > 0:
        prev_p = parts[cur_idx - 1]
        row.append(InlineKeyboardButton(
            text=f"⏮ Oldingi ({prev_p['part_number']}-qism)",
            callback_data=f"tr_M_{item_code}_{prev_p['id']}",
        ))
    if cur_idx + 1 < len(parts):
        next_p = parts[cur_idx + 1]
        row.append(InlineKeyboardButton(
            text=f"⏭ Keyingi ({next_p['part_number']}-qism)",
            callback_data=f"tr_M_{item_code}_{next_p['id']}",
        ))
    return InlineKeyboardMarkup(inline_keyboard=[row]) if row else None
