import html
import logging
import os
from aiogram import Router, F
from aiogram.filters import CommandStart, CommandObject, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, LabeledPrice, Message, PreCheckoutQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder
from services.api_client import api_client
from utils.info_sender import send_movie_info, send_series_info
from aiogram.exceptions import TelegramBadRequest
from config import settings
from keyboards.inline import get_main_menu_inline
from middlewares.subscription_check import is_user_registered_cached

logger = logging.getLogger(__name__)

router = Router()


class DonateStates(StatesGroup):
    waiting_receipt = State()


def _get_donate_admin_ids() -> list[int]:
    raw = ",".join(
        part
        for part in (os.getenv("SMM_ADMIN_TELEGRAM_ID", ""), os.getenv("ADMIN_IDS", ""))
        if part.strip()
    )
    ids: list[int] = []
    for chunk in raw.split(","):
        cleaned = chunk.strip()
        if cleaned.lstrip("-").isdigit():
            val = int(cleaned)
            if val not in ids:
                ids.append(val)
    return ids


@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject, state: FSMContext | None = None):
    # Skip redundant POST /users/register when SubscriptionMiddleware already synced this user recently
    if not is_user_registered_cached(message.from_user.id):
        reg = await api_client.register_user(
            telegram_id=message.from_user.id,
            username=message.from_user.username,
            first_name=message.from_user.first_name,
            last_name=message.from_user.last_name
        )
        if reg and reg.get("is_banned"):
            await message.answer(
                "⛔️ <b>Sizning hisobingiz ma'muriyat tomonidan bloklangan.</b>\n\n"
                "Agar bu xatolik deb hisoblasangiz, ma'muriyatga murojaat qiling.",
                parse_mode="HTML"
            )
            return

    args = command.args
    if args and args.strip():
        raw_code = args.strip()
        
        # Check if it's login
        if raw_code.lower() == "login":
            return await cmd_login(message)

        # Telegram Stars donation flow
        if raw_code.lower() == "stars":
            stars_kb = InlineKeyboardBuilder()
            for amount in (25, 50, 100, 250):
                stars_kb.button(text=f"⭐ {amount} Stars", callback_data=f"donate_stars:{amount}")
            stars_kb.adjust(2)
            return await message.answer(
                "🌟 <b>Telegram Stars bilan qo'llab-quvvatlash</b>\n\n"
                "MediaPlus rivoji va Yangi yil sovg'asi uchun miqdorni tanlang:",
                parse_mode="HTML",
                reply_markup=stars_kb.as_markup(),
            )

        # Receipt / card donation prompt
        if raw_code.lower() == "donate":
            if state is not None:
                await state.set_state(DonateStates.waiting_receipt)
            cancel_kb = InlineKeyboardBuilder()
            cancel_kb.button(text="Bekor qilish", callback_data="cancel_donate_receipt")
            return await message.answer(
                "🎁 <b>Qo'llab-quvvatlaganingiz uchun rahmat!</b>\n\n"
                "Chek rasmini shu yerga yuborishingiz yoki /start stars orqali Telegram Stars bilan hissa qo'shishingiz mumkin.",
                parse_mode="HTML",
                reply_markup=cancel_kb.as_markup(),
            )

        # Check if it's series subscription from web
        if raw_code.startswith("sub_series_"):
            try:
                series_id = int(raw_code.replace("sub_series_", ""))
                is_sub = await api_client.check_series_subscription(series_id, message.from_user.id)
                if not is_sub:
                    await api_client.toggle_series_subscription(series_id, message.from_user.id)
                series = await api_client.get_series_by_id(series_id)
                s_title = series.get("title", "Serial") if series else "Serial"
                await message.answer(
                    f"🔔 <b>\"{s_title}\" serialiga muvaffaqiyatli obuna bo'ldingiz!</b>\n\n"
                    f"Yangi qism chiqishi bilanoq sizga birinchilardan bo'lib poster va video havolasi bilan xabar beramiz.",
                    parse_mode="HTML"
                )
                if series:
                    await send_series_info(message.bot, message.from_user.id, series)
                return
            except Exception as e:
                logger.warning(f"Error handling start sub_series_: {e}")

        # Check if it's collection / franchise subscription from web
        if raw_code.startswith("sub_col_"):
            try:
                col_id = int(raw_code.replace("sub_col_", ""))
                is_sub = await api_client.check_collection_subscription(col_id, message.from_user.id)
                if not is_sub:
                    await api_client.toggle_collection_subscription(col_id, message.from_user.id)
                col = await api_client.get_collection(col_id)
                c_name = col.get("name", "Franshiza") if col else "Franshiza"
                await message.answer(
                    f"🔔 <b>\"{c_name}\" franshizasiga muvaffaqiyatli obuna bo'ldingiz!</b>\n\n"
                    f"Yangi qism yoki film qo'shilishi bilanoq sizga birinchilardan bo'lib xabar beramiz.",
                    parse_mode="HTML"
                )
                from utils.info_sender import send_collection_info
                if col:
                    await send_collection_info(message.bot, message.from_user.id, col)
                return
            except Exception as e:
                logger.warning(f"Error handling start sub_col_: {e}")
        
        from utils.code_resolver import resolve_and_send_content
        found = await resolve_and_send_content(message.bot, message.from_user.id, raw_code)
        if not found:
            fallback_kb = InlineKeyboardBuilder()
            fallback_kb.button(text="🔍 Qidirish", switch_inline_query_current_chat="")
            fallback_kb.button(text="📂 Katalog", callback_data="menu_catalog")
            fallback_kb.adjust(2)
            await message.answer(
                "❌ <b>Hech narsa topilmadi!</b>\n\n"
                "Siz yuborgan kod bo'yicha ma'lumot topilmadi. Kodni qayta tekshiring yoki quyidagi tugmalar orqali nomi bilan qidiring 👇",
                parse_mode="HTML",
                reply_markup=fallback_kb.as_markup(),
            )
        return
    else:
        welcome_text = (
            "👋 <b>MediaPlus botiga xush kelibsiz!</b>\n\n"
            "🎬 Eng sara kinolar va seriallar aynan shu yerda.\n"
            "🎥 Kinoni ko'rish uchun menyudan tanlang yoki izlang!\n\n"
            "🔍 <i>Qidirish uchun '🔍 Qidirish' tugmasini bosing yoki kino kodini yuboring.</i>\n"
            "📢 Yangi premyeralar va 2-qismlar kanali: @MediaPlusOfficial"
        )
        
        webapp_url = getattr(settings, "WEBSITE_URL", "https://kinochi-project-alpha.vercel.app/").rstrip("/") + "/"
            
        await message.answer(welcome_text, parse_mode="HTML", reply_markup=get_main_menu_inline(webapp_url))


@router.message(Command("login"))
async def cmd_login(message: Message):
    """Generates an instant 1-click magic login URL for the website."""
    try:
        await api_client.register_user(
            telegram_id=message.from_user.id,
            username=message.from_user.username,
            first_name=message.from_user.first_name,
            last_name=message.from_user.last_name
        )
    except Exception as reg_err:
        import logging
        logging.getLogger(__name__).warning("register_user in cmd_login failed: %s", reg_err)

    try:
        token = await api_client.generate_login_token(
            telegram_id=message.from_user.id,
            first_name=message.from_user.first_name,
            username=message.from_user.username
        )
        
        # Ensure base_site is valid public HTTPS url (Telegram rejects localhost inline buttons)
        base_site = getattr(settings, "WEBSITE_URL", "https://kinochi-project-alpha.vercel.app").rstrip("/")
        if not base_site or "localhost" in base_site or "127.0.0.1" in base_site:
            base_site = "https://kinochi-project-alpha.vercel.app"

        if not token:
            await message.answer("❌ Profilga kirish havolasini tayyorlashda xatolik yuz berdi. Iltimos, birozdan so'ng qayta urinib ko'ring.")
            return

        login_url = f"{base_site}/?auth_token={token}"
        builder = InlineKeyboardBuilder()
        builder.button(text="🌐 Saytga kirish (Avtomatik)", url=login_url)
        await message.answer(
            "✅ <b>Saytga kirish tayyor!</b>\n\n"
            "Quyidagi tugmani bosing va darhol shaxsiy profilingizga kiring:",
            parse_mode="HTML",
            reply_markup=builder.as_markup()
        )
    except Exception as e:
        import logging
        logging.getLogger(__name__).exception("cmd_login ichida xatolik yuz berdi: %s", e)
        await message.answer("Xatolik yuz berdi, iltimos qayta urinib ko'ring.")


@router.callback_query(F.data.startswith("donate_stars:"))
async def handle_donate_stars_callback(callback: CallbackQuery):
    """Send a Telegram Stars (XTR) invoice for creator support."""
    try:
        try:
            amount = int((callback.data or "").split(":", 1)[1])
        except (ValueError, IndexError):
            await callback.answer("Noto'g'ri miqdor", show_alert=True)
            return
        if amount <= 0 or amount > 10000:
            await callback.answer("Noto'g'ri miqdor", show_alert=True)
            return

        await callback.message.answer_invoice(
            title="MediaPlus Yangi yil sovg'asi",
            description=f"Loyiha rivoji uchun {amount} Telegram Stars sovg'a qilish",
            payload=f"support_stars_{callback.from_user.id}_{amount}",
            provider_token="",
            currency="XTR",
            prices=[LabeledPrice(label=f"{amount} Stars", amount=amount)],
        )
    finally:
        await callback.answer()


@router.pre_checkout_query()
async def handle_stars_pre_checkout(pre_checkout_query: PreCheckoutQuery):
    """Approve Telegram Stars checkout queries."""
    await pre_checkout_query.answer(ok=True)


@router.callback_query(F.data == "cancel_donate_receipt")
async def handle_cancel_donate_receipt(callback: CallbackQuery, state: FSMContext):
    """Cancel waiting for donation receipt photo."""
    await state.clear()
    await callback.answer("Bekor qilindi")
    if callback.message:
        await callback.message.answer("Chek yuborish bekor qilindi.")


@router.message(DonateStates.waiting_receipt, F.photo | F.document)
async def handle_donate_receipt_photo(message: Message, state: FSMContext):
    """Forward donation receipt image to configured admin Telegram IDs."""
    file_id: str | None = None
    is_document = False
    if message.photo:
        file_id = message.photo[-1].file_id
    elif message.document:
        mime = (getattr(message.document, "mime_type", None) or "").lower()
        if not mime.startswith("image/"):
            await message.answer("Iltimos, faqat chek rasmini (JPG/PNG) yuboring.")
            return
        file_id = message.document.file_id
        is_document = True

    if not file_id:
        await message.answer("Iltimos, chek rasmini yuboring.")
        return

    admin_ids = _get_donate_admin_ids()
    if not admin_ids:
        await state.clear()
        logger.warning("Donation receipt received from user %s but no ADMIN_IDS/SMM_ADMIN_TELEGRAM_ID configured", message.from_user.id)
        await message.answer(
            "Admin qabul qiluvchi ID hozircha sozlanmagan, chekni avtomatik yuborib bo'lmadi. Iltimos, birozdan so'ng qayta urinib ko'ring."
        )
        return

    full_name = " ".join(p for p in (message.from_user.first_name, message.from_user.last_name) if p).strip()
    username = f"@{message.from_user.username}" if message.from_user.username else "yo'q"
    note = html.escape((message.caption or "").strip()[:300])
    caption = (
        "🧾 <b>Yangi qo'llab-quvvatlash cheki!</b>\n\n"
        f"👤 <b>Foydalanuvchi:</b> {html.escape(full_name or 'Nomalum')}\n"
        f"🔗 <b>Username:</b> {html.escape(username)}\n"
        f"🆔 <b>ID:</b> <code>{message.from_user.id}</code>"
    )
    if note:
        caption += f"\n💬 <b>Izoh:</b> {note}"

    delivered = 0
    for admin_id in admin_ids:
        try:
            if is_document:
                await message.bot.send_document(chat_id=admin_id, document=file_id, caption=caption, parse_mode="HTML")
            else:
                await message.bot.send_photo(chat_id=admin_id, photo=file_id, caption=caption, parse_mode="HTML")
            delivered += 1
        except Exception as exc:
            logger.warning("Failed to forward donation receipt to admin %s: %s", admin_id, exc)

    await state.clear()
    if delivered == 0:
        await message.answer("Chekni adminga yuborib bo'lmadi. Iltimos, birozdan so'ng qayta urinib ko'ring.")
        return

    await message.answer(
        "✅ <b>Chekingiz qabul qilindi va ma'muriyatga yuborildi!</b>\n"
        "Qo'llab-quvvatlaganingiz uchun katta rahmat.",
        parse_mode="HTML",
    )


@router.message(F.successful_payment)
async def handle_stars_successful_payment(message: Message):
    """Thank donor after a successful Telegram Stars payment."""
    payment = message.successful_payment
    await message.answer(
        f"🎉 <b>{payment.total_amount} Telegram Stars sovg'angiz uchun katta rahmat!</b>\n"
        "MediaPlus rivojiga qo'shgan hissangiz juda qadrlanadi.",
        parse_mode="HTML",
    )


