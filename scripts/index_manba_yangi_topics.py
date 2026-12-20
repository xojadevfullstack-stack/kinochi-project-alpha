"""Idempotent indexer for Manba Yangi Marvel/MCU/Spider-Man topic videos."""
# ruff: noqa: E402
from __future__ import annotations

import asyncio
import html
import logging
import os
import sys
from typing import Any

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BACKEND_DIR = os.path.join(BASE_DIR, "backend")
for p in (BACKEND_DIR, BASE_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

from aiogram import Bot
from aiogram.exceptions import TelegramRetryAfter
from dotenv import load_dotenv
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

load_dotenv(os.path.join(BACKEND_DIR, ".env"))

from app.core.admission_gate import final_check
from app.core.config import settings
from app.core.franchise_canon import find_canon_match
from app.infrastructure.db.models.collection import CollectionItemModel, CollectionModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.translation import MovieTranslationModel
from app.infrastructure.db.short_code_alloc import next_global_short_code
from app.infrastructure.external.tmdb_client import tmdb_client
from app.infrastructure.external.translator import translator_service

logger = logging.getLogger("index_manba_yangi")
SOURCE_CHAT_ID = -1003847632555

TOPIC_SPECS: tuple[dict[str, Any], ...] = (
    {"topic_id": 13345, "msg_id": 13399, "tmdb_id": 617126, "title_uz": "Fantastik to'rtlik: Ilk qadamlar", "year": 2025},
    {"topic_id": 13347, "msg_id": 13396, "tmdb_id": 315635, "title_uz": "O'rgimchak odam: Uyga qaytish", "year": 2017},
    {"topic_id": 13349, "msg_id": 13400, "tmdb_id": 429617, "title_uz": "O'rgimchak odam: Uydan uzoqda", "year": 2019},
    {"topic_id": 13351, "msg_id": 13401, "tmdb_id": 634649, "title_uz": "O'rgimchak odam: Uyga yo'l yo'q", "year": 2021},
    {"topic_id": 13353, "msg_id": 13402, "tmdb_id": 774752, "title_uz": "Galaktika qo'riqchilari: Bayram maxsus soni", "year": 2022},
    {"topic_id": 13355, "msg_id": 13403, "tmdb_id": 533535, "title_uz": "Dedpul va Rosomaxa", "year": 2024},
    {"topic_id": 13357, "msg_id": 13426, "tmdb_id": 1003596, "title_uz": "Qasoskorlar: Qiyomat kuni", "year": 2026},
    {"topic_id": 13359, "msg_id": 13405, "tmdb_id": 557, "title_uz": "O'rgimchak odam", "year": 2002},
    {"topic_id": 13361, "msg_id": 13406, "tmdb_id": 558, "title_uz": "O'rgimchak odam 2", "year": 2004},
    {"topic_id": 13363, "msg_id": 13407, "tmdb_id": 559, "title_uz": "O'rgimchak odam 3", "year": 2007},
    {"topic_id": 13365, "msg_id": 13408, "tmdb_id": 1930, "title_uz": "Yangi O'rgimchak odam", "year": 2012},
    {"topic_id": 13367, "msg_id": 13409, "tmdb_id": 102382, "title_uz": "Yangi O'rgimchak odam 2", "year": 2014},
    {"topic_id": 13369, "msg_id": 13410, "tmdb_id": 324857, "title_uz": "O'rgimchak odam: Olamlar aro", "year": 2018},
    {"topic_id": 13371, "msg_id": 13411, "tmdb_id": 569094, "title_uz": "O'rgimchak odam: Koinotlar tarmog'i", "year": 2023},
    {"topic_id": 13373, "msg_id": 13412, "tmdb_id": 335983, "title_uz": "Venom", "year": 2018},
    {"topic_id": 13375, "msg_id": 13413, "tmdb_id": 526896, "title_uz": "Morbius", "year": 2022},
    {"topic_id": 13377, "msg_id": 13414, "tmdb_id": 36647, "title_uz": "Bleyd", "year": 1998},
    {"topic_id": 13379, "msg_id": 13415, "tmdb_id": 9480, "title_uz": "Qo'rqmas", "year": 2003},
    {"topic_id": 13382, "msg_id": 13416, "tmdb_id": 1927, "title_uz": "Halk", "year": 2003},
    {"topic_id": 13384, "msg_id": 13417, "tmdb_id": 7220, "title_uz": "Jazolovchi", "year": 2004},
    {"topic_id": 13386, "msg_id": 13418, "tmdb_id": 9947, "title_uz": "Elektra", "year": 2005},
    {"topic_id": 13388, "msg_id": 13422, "tmdb_id": 1250, "title_uz": "Arvoh poygachi", "year": 2007},
    {"topic_id": 13390, "msg_id": 13419, "tmdb_id": 13056, "title_uz": "Jazolovchi: Urush hududi", "year": 2008},
    {"topic_id": 13392, "msg_id": 13420, "tmdb_id": 71676, "title_uz": "Arvoh poygachi 2", "year": 2011},
    {"topic_id": 13394, "msg_id": 13421, "tmdb_id": 263115, "title_uz": "Logan", "year": 2017},
)

GENRE_UZ_MAP = {
    "боевик": "Jangari", "action": "Jangari", "фантастика": "Ilmiy fantastika", "science fiction": "Ilmiy fantastika",
    "приключения": "Sarguzasht", "adventure": "Sarguzasht", "комедия": "Komediya", "comedy": "Komediya",
    "фэнтези": "Fantastika", "fantasy": "Fantastika", "триллер": "Triller", "thriller": "Triller",
    "драма": "Drama", "drama": "Drama", "ужасы": "Qo'rqinchli", "horror": "Qo'rqinchli",
    "мультфильм": "Multfilm", "animation": "Multfilm", "криминал": "Kriminal", "crime": "Kriminal",
    "семейный": "Oilaviy", "family": "Oilaviy", "детектив": "Detektiv", "mystery": "Detektiv",
}


def normalize_uzbek_genres(genres_str: str | None) -> str:
    """Translate TMDb comma-separated genre names into Uzbek without duplicates."""
    out: list[str] = []
    for part in str(genres_str or "").split(","):
        p = part.strip()
        if not p:
            continue
        mapped = GENRE_UZ_MAP.get(p.lower(), p)
        if mapped not in out:
            out.append(mapped)
    return ", ".join(out) or "Jangari, Fantastika"


def build_storage_caption(title: str, code: str, release_year: int | None) -> str:
    """Build consistent HTML caption for Storage Channel copies."""
    yr = f" ({release_year})" if release_year else ""
    return f"🎬 <b>{html.escape(title)}</b>{yr}\n🔑 <b>Kod:</b> <code>{html.escape(code)}</code>\n🌐 <b>Til:</b> O'zbek"


def extract_media_meta(msg: Any) -> dict[str, Any]:
    """Extract Telegram file_id, duration, and file_size from video or document."""
    media = getattr(msg, "video", None) or getattr(msg, "document", None)
    if not media:
        raise ValueError("Xabarda video yoki document topilmadi")
    return {
        "telegram_file_id": getattr(media, "file_id", "") or "",
        "duration": int(getattr(media, "duration", 0) or 0),
        "file_size": int(getattr(media, "file_size", 0) or 0),
    }


async def _tg_retry(coro_fn):
    """Execute Telegram Bot API call handling FloodWait / RetryAfter cleanly."""
    for _ in range(4):
        try:
            return await coro_fn()
        except TelegramRetryAfter as exc:
            await asyncio.sleep(int(exc.retry_after) + 1)
    return await coro_fn()


async def copy_topic_video_via_bot(
    bot: Bot, chat_id: int, msg_id: int, storage_chat_id: int, caption: str, fallback_duration_sec: int = 5400
) -> dict[str, Any]:
    """Forward temporarily to extract Bot API file_id, copy cleanly without forward tag, and cleanup."""
    fwd = await _tg_retry(lambda: bot.forward_message(chat_id=storage_chat_id, from_chat_id=chat_id, message_id=msg_id, disable_notification=True))
    try:
        meta = extract_media_meta(fwd)
        copied = await _tg_retry(
            lambda: bot.copy_message(chat_id=storage_chat_id, from_chat_id=chat_id, message_id=msg_id, caption=caption, parse_mode="HTML", disable_notification=True)
        )
        duration = meta["duration"] if meta["duration"] > 0 else fallback_duration_sec
        return {**meta, "duration": duration, "storage_channel_message_id": copied.message_id}
    finally:
        try:
            await _tg_retry(lambda: bot.delete_message(chat_id=storage_chat_id, message_id=fwd.message_id))
        except Exception as exc:
            logger.warning("Vaqtinchalik forward o'chirishda xato (%s): %s", fwd.message_id, exc)


async def _sync_movie_record(session: AsyncSession, spec: dict[str, Any], details: dict[str, Any]) -> tuple[MovieModel, bool]:
    """Create or repair MovieModel from TMDb details without overwriting good existing Uzbek text."""
    tmdb_id = spec["tmdb_id"]
    movie = (await session.execute(select(MovieModel).where(MovieModel.tmdb_id == tmdb_id))).scalar_one_or_none()
    is_new = movie is None
    if movie is None:
        code = await next_global_short_code(session)
        movie = MovieModel(title=spec["title_uz"], tmdb_id=tmdb_id, code=code, short_code=code, publish_status="pending", source_type="manba_yangi")
        session.add(movie)

    movie.source_chat_id = SOURCE_CHAT_ID
    movie.source_topic_id = spec["topic_id"]
    movie.original_title = movie.original_title or details.get("original_title")
    movie.title_ru = movie.title_ru or details.get("title_ru")
    movie.title_en = movie.title_en or details.get("title_en")
    movie.release_year = movie.release_year or details.get("release_year") or spec["year"]
    movie.poster_url = movie.poster_url or details.get("poster_url")
    movie.trailer_url = movie.trailer_url or details.get("trailer_url")
    movie.director = movie.director or details.get("director")
    movie.cast = movie.cast or details.get("cast")
    movie.tmdb_rating = movie.tmdb_rating or details.get("tmdb_rating")
    if tmdb_id == 617126 and movie.title == "Fantastic Four: First Steps":
        movie.title = spec["title_uz"]
    if tmdb_id == 429617 and movie.runtime == 212 and details.get("runtime"):
        movie.runtime = details["runtime"]
    else:
        movie.runtime = movie.runtime or details.get("runtime") or 120
    if not movie.genres:
        movie.genres = normalize_uzbek_genres(details.get("genres_str"))
    broken_991 = tmdb_id == 429617 and str(movie.description or "").startswith("laridan")
    if not movie.description or len(movie.description.strip()) < 20 or broken_991:
        raw_ov = (details.get("overview") or "").strip() or f"{spec['title_uz']} ({spec['year']}) — Marvel olami filmi."
        try:
            uz_res = await translator_service.translate_to_uzbek(raw_ov)
            uz_ov = uz_res[0] if isinstance(uz_res, tuple) else uz_res
            movie.description = (str(uz_ov or raw_ov)).strip()
        except Exception as exc:
            logger.warning("Tarjima xatosi (%s): %s", tmdb_id, exc)
            movie.description = raw_ov
    await session.flush()
    return movie, is_new


async def _ensure_mcu_collection_item(session: AsyncSession, col_id: int, movie: MovieModel) -> bool:
    """Link or resync movie in MCU collection using canonical event chronology."""
    existing = (await session.execute(select(CollectionItemModel).where(CollectionItemModel.collection_id == col_id, CollectionItemModel.movie_id == movie.id))).scalar_one_or_none()
    canon = find_canon_match(movie.tmdb_id, movie.title)
    c_item = canon[1] if canon else {}
    if existing:
        if c_item:
            existing.chronological_order = int(c_item["chronological_order"])
            existing.release_order = int(c_item["release_order"])
            existing.timeline_event_desc = c_item.get("timeline_event_desc")
        return False
    used = set((await session.execute(select(CollectionItemModel.chronological_order).where(CollectionItemModel.collection_id == col_id))).scalars().all())
    order = int(c_item.get("chronological_order") or 57)
    if order in used:
        while order in used:
            order += 1
    rel = int(c_item.get("release_order") or order)
    session.add(CollectionItemModel(collection_id=col_id, movie_id=movie.id, chronological_order=order, release_order=rel, timeline_event_desc=c_item.get("timeline_event_desc"), is_locked=False))
    return True


async def run_index(dry_run: bool = False) -> None:
    """Index all 25 valid Manba Yangi topics into Postgres, Storage Channel, and MCU."""
    db_url = settings.DATABASE_URL.replace(":5432/", ":6543/")
    engine = create_async_engine(db_url, connect_args={"statement_cache_size": 0, "prepared_statement_cache_size": 0})
    maker = async_sessionmaker(engine, expire_on_commit=False)
    bot = Bot(token=settings.BOT_TOKEN)
    storage_id = int(settings.STORAGE_CHANNEL_ID)
    try:
        async with maker() as session:
            mcu = (await session.execute(select(CollectionModel).where(CollectionModel.slug == "mcu"))).scalar_one()
            for spec in TOPIC_SPECS:
                details = await tmdb_client.get_details(spec["tmdb_id"], kind="movie") or {}
                movie, is_new = await _sync_movie_record(session, spec, details)
                tr = (await session.execute(select(MovieTranslationModel).where(MovieTranslationModel.movie_id == movie.id, MovieTranslationModel.language == "O'zbek"))).scalar_one_or_none()
                if not tr or (not tr.telegram_file_id and not tr.storage_channel_message_id):
                    if dry_run:
                        logger.info("[DRY_RUN] Would copy topic=%s -> M#%s (%s)", spec["topic_id"], movie.id, movie.title)
                        await session.rollback()
                        continue
                    code = movie.short_code or movie.code
                    res = await copy_topic_video_via_bot(bot, SOURCE_CHAT_ID, spec["msg_id"], storage_id, build_storage_caption(movie.title, code, movie.release_year), (movie.runtime or 120) * 60)
                    ok, defects = final_check("movie", {"telegram_file_id": res["telegram_file_id"], "storage_channel_message_id": res["storage_channel_message_id"], "duration": res["duration"], "language": "O'zbek", "file_size": res["file_size"]})
                    if not ok:
                        raise RuntimeError(f"final_check failed M#{movie.id} ({movie.title}): {defects}")
                    if tr is None:
                        session.add(MovieTranslationModel(movie_id=movie.id, language="O'zbek", telegram_file_id=res["telegram_file_id"], storage_channel_message_id=res["storage_channel_message_id"]))
                    else:
                        tr.telegram_file_id, tr.storage_channel_message_id = res["telegram_file_id"], res["storage_channel_message_id"]
                    movie.publish_status = "published"
                    await _tg_retry(lambda: bot.send_message(chat_id=SOURCE_CHAT_ID, message_thread_id=spec["topic_id"], reply_to_message_id=spec["msg_id"], text=f"✅ Kino videosi saqlandi va indekslandi.\n🎬 <b>{html.escape(movie.title)}</b>\n🔑 Kod: <code>{code}</code>\n📦 Storage: <code>{res['storage_channel_message_id']}</code>", parse_mode="HTML"))
                await _ensure_mcu_collection_item(session, mcu.id, movie)
                await session.commit()
                logger.info("Indexed M#%s (%s) topic=%s status=%s new=%s", movie.id, movie.title, spec["topic_id"], movie.publish_status, is_new)
    finally:
        await bot.session.close()
        await engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    asyncio.run(run_index(dry_run="--dry-run" in sys.argv))
