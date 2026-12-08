"""Sync movies/series for a given year directly via Telegram bot inline queries.

Usage:
    python scripts/sync_inline_year.py --year 2026 --bot both --limit 100
"""

import argparse
import asyncio
import hashlib
import logging
import os
import sys
from typing import List, Tuple

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from telethon.errors import FloodWaitError

from scraper.duplicate_checker import DuplicateChecker
from scraper.queue_manager import QueueItem, QueueManager
from scraper.telethon_moderator_pipeline import TelethonModeratorPipeline

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("sync_inline_year")


BOT_QUERY_FORMATS = {
    "asilmediabot": ("asilmedia", lambda y: str(y)),
    "UzmovieTV_Bot": ("uzmovi", lambda y: f"year:{y}"),
}


async def fetch_inline_year(client, bot: str, year: int, limit: int) -> List[Tuple[str, str]]:
    """Fetch (title, description) pairs from a bot's inline query for the given year."""
    _, query_fn = BOT_QUERY_FORMATS[bot]
    query = query_fn(year)
    items: List[Tuple[str, str]] = []
    offset = ""
    seen_offsets = set()

    while len(items) < limit:
        try:
            results = await client.inline_query(bot, query, offset=offset)
        except FloodWaitError as e:
            logger.warning(f"FloodWait ({bot}): {e.seconds}s kutilmoqda...")
            await asyncio.sleep(e.seconds + 1)
            continue
        except Exception as e:
            logger.error(f"Inline query xatosi ({bot}, query={query!r}): {e}")
            break

        if not results:
            break

        for r in results:
            title = (getattr(r, "title", None) or "").strip()
            desc = (getattr(r, "description", None) or "").strip()
            if title:
                items.append((title, desc))
            if len(items) >= limit:
                break

        next_offset = getattr(results, "next_offset", None) or ""
        if not next_offset or next_offset in seen_offsets:
            break
        seen_offsets.add(next_offset)
        offset = next_offset
        await asyncio.sleep(1.5)

    return items


async def main() -> None:
    parser = argparse.ArgumentParser(description="Inline yil filtri orqali navbatga qo'shish")
    parser.add_argument("--year", type=int, default=2026, help="Qaysi yil (masalan: 2026)")
    parser.add_argument("--bot", choices=["asilmediabot", "UzmovieTV_Bot", "both"], default="both")
    parser.add_argument("--limit", type=int, default=100, help="Har bir botdan maksimal natija soni")
    parser.add_argument("--dry-run", action="store_true", help="Navbatga qo'shmasdan faqat ko'rsatish")
    args = parser.parse_args()

    bots = list(BOT_QUERY_FORMATS.keys()) if args.bot == "both" else [args.bot]
    pipeline = TelethonModeratorPipeline()
    await pipeline.ensure_connected()
    dup = DuplicateChecker()
    qm = QueueManager()

    total_found = 0
    total_queued = 0
    total_skipped = 0

    try:
        for bot in bots:
            source_name, _ = BOT_QUERY_FORMATS[bot]
            logger.info(f"🔍 @{bot} dan {args.year}-yil natijalari olinmoqda...")
            rows = await fetch_inline_year(pipeline.client, bot, args.year, args.limit)
            logger.info(f"📦 @{bot}: {len(rows)} ta natija topildi.")
            total_found += len(rows)

            for title, desc in rows:
                if dup.is_duplicate(title=title, year=args.year):
                    total_skipped += 1
                    continue

                if args.dry_run:
                    print(f"[DRY-RUN] [{source_name}] {title} ({args.year})")
                    total_queued += 1
                    continue

                slug = hashlib.md5(f"{source_name}:{title}:{args.year}".encode("utf-8")).hexdigest()[:10]
                item = QueueItem(
                    id=f"{source_name}_inline_{args.year}_{slug}",
                    title=title,
                    year=args.year,
                    source=source_name,
                    media_type="movie",
                    status="pending",
                )
                qm.add_item(item)
                total_queued += 1
    finally:
        await pipeline.disconnect()

    logger.info(f"✅ Tugadi: topildi={total_found}, navbatga_qoshildi={total_queued}, dublikat_otkazildi={total_skipped}")


if __name__ == "__main__":
    asyncio.run(main())
