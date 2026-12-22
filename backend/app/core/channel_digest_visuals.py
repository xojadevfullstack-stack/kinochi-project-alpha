"""Cinematic multi-poster banner generator for batched Telegram channel digests."""
from __future__ import annotations

import asyncio
import io
import logging
from pathlib import Path
from typing import Optional

import httpx
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

logger = logging.getLogger(__name__)

_FONT_DIRS = (
    Path(__file__).resolve().parents[1] / "infrastructure" / "external" / "fonts",
    Path("/usr/share/fonts/truetype/dejavu"),
    Path("C:/Windows/Fonts"),
)
_BOLD_FONTS = ("Montserrat-Bold.ttf", "DejaVuSans-Bold.ttf", "segoeui.ttf", "arialbd.ttf")
_REG_FONTS = ("Montserrat-SemiBold.ttf", "DejaVuSans.ttf", "segoeui.ttf", "arial.ttf")


def _pick_font(size: int, *, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    names = _BOLD_FONTS if bold else _REG_FONTS
    for fname in names:
        for d in _FONT_DIRS:
            p = d / fname
            if p.is_file():
                try:
                    return ImageFont.truetype(str(p), size=size)
                except Exception:
                    continue
    return ImageFont.load_default()


async def fetch_digest_poster_entries(
    items: list[tuple[int, str, Optional[str]]],
    *,
    max_count: int = 6,
) -> list[tuple[int, str, bytes]]:
    """Download poster images concurrently while preserving each item's number and title."""
    targets = [(num, title, (url or "").strip()) for num, title, url in items if url and url.strip().startswith(("http://", "https://"))][:max_count]
    if not targets:
        return []

    async def _one(client: httpx.AsyncClient, num: int, title: str, url: str) -> Optional[tuple[int, str, bytes]]:
        try:
            r = await client.get(url)
            ctype = (r.headers.get("content-type") or "").lower()
            if r.status_code == 200 and r.content and ("image" in ctype or len(r.content) > 1024):
                return (num, title, r.content)
        except Exception as exc:
            logger.debug("Digest poster fetch skipped (%s): %s", url[:60], exc)
        return None

    async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
        results = await asyncio.gather(*(_one(client, n, t, u) for n, t, u in targets), return_exceptions=True)
    return [res for res in results if isinstance(res, tuple)]


async def fetch_digest_poster_images(urls: list[str], *, max_count: int = 6) -> list[bytes]:
    """Download up to `max_count` valid poster images concurrently."""
    rows = await fetch_digest_poster_entries([(i + 1, "", u) for i, u in enumerate(urls)], max_count=max_count)
    return [raw for _, _, raw in rows]


def _truncate_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont | ImageFont.ImageFont, max_w: int) -> str:
    clean = (text or "").strip()
    if not clean:
        return ""
    if draw.textlength(clean, font=font) <= max_w:
        return clean
    while len(clean) > 3 and draw.textlength(clean + "…", font=font) > max_w:
        clean = clean[:-1]
    return clean.rstrip() + "…"


def _rounded_card(src: Image.Image, card_w: int, poster_h: int, footer_h: int, num: int, title: str, f_num, f_lbl) -> Image.Image:
    total_h = poster_h + footer_h
    card = Image.new("RGBA", (card_w, total_h), (16, 20, 30, 255))
    fitted = ImageOps.fit(src.convert("RGB"), (card_w, poster_h), method=Image.Resampling.LANCZOS).convert("RGBA")
    card.paste(fitted, (0, 0))

    draw = ImageDraw.Draw(card)
    draw.rectangle((0, poster_h, card_w, total_h), fill=(15, 19, 29, 255))
    draw.line([(0, poster_h), (card_w, poster_h)], fill=(229, 9, 20, 170), width=2)

    badge_w, badge_h = 30, 24
    bx = 10
    by = poster_h + (footer_h - badge_h) // 2
    draw.rounded_rectangle((bx, by, bx + badge_w, by + badge_h), radius=7, fill=(229, 9, 20, 255))
    draw.text((bx + badge_w // 2, by + badge_h // 2), str(num), font=f_num, anchor="mm", fill=(255, 255, 255, 255))

    label_x = bx + badge_w + 10
    avail_w = card_w - label_x - 10
    short_title = _truncate_text(draw, title, f_lbl, avail_w)
    if short_title:
        draw.text((label_x, poster_h + footer_h // 2), short_title, font=f_lbl, anchor="lm", fill=(241, 245, 249, 255))

    mask = Image.new("L", (card_w, total_h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, card_w - 1, total_h - 1), radius=14, fill=255)
    out = Image.new("RGBA", (card_w, total_h), (0, 0, 0, 0))
    out.paste(card, (0, 0), mask)
    ImageDraw.Draw(out).rounded_rectangle((0, 0, card_w - 1, total_h - 1), radius=14, outline=(46, 55, 78, 225), width=2)
    return out


def build_digest_banner_bytes(
    *,
    poster_bytes_list: list[bytes],
    titles: Optional[list[str]] = None,
    numbers: Optional[list[int]] = None,
    total_count: int,
    headline: str = "Bugungi yangi premyeralar",
    subtitle: str = "MediaPlusOfficialBot",
) -> Optional[bytes]:
    """Render a symmetric Cinema Red studio collage JPEG (1080x950 for 3x2 6-card grid)."""
    cards: list[tuple[int, str, Image.Image]] = []
    for idx, raw in enumerate(poster_bytes_list[:9]):
        try:
            with Image.open(io.BytesIO(raw)) as im:
                num = numbers[idx] if numbers and idx < len(numbers) else idx + 1
                lbl = titles[idx] if titles and idx < len(titles) else ""
                cards.append((num, lbl, im.convert("RGB")))
        except Exception:
            continue
    if not cards:
        return None

    n = len(cards)
    if n == 1:
        W, H = 1080, 720
    elif n <= 3:
        W, H = 1080, 580
    elif n <= 6:
        W, H = 1080, 950
    else:
        W, H = 1280, 820

    canvas = Image.new("RGBA", (W, H), (10, 13, 20, 255))
    draw = ImageDraw.Draw(canvas)
    for y in range(H):
        t = y / H
        draw.line([(0, y), (W, y)], fill=(int(14 - 5 * t), int(18 - 6 * t), int(28 - 8 * t), 255))

    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((-120, -140, 520, 260), fill=(229, 9, 20, 50))
    canvas = Image.alpha_composite(canvas, glow.filter(ImageFilter.GaussianBlur(radius=60)))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 0, W, 5), fill=(229, 9, 20, 255))

    draw.rounded_rectangle((46, 28, 54, 76), radius=3, fill=(229, 9, 20, 255))
    f_title = _pick_font(30, bold=True)
    f_sub = _pick_font(17, bold=False)
    f_badge = _pick_font(19, bold=True)
    f_num = _pick_font(16, bold=True)
    f_lbl = _pick_font(16, bold=True)

    draw.text((70, 24), headline.upper(), font=f_title, fill=(248, 250, 252, 255))
    draw.text((70, 62), f"@{subtitle.lstrip('@')}", font=f_sub, fill=(148, 163, 184, 255))

    badge_txt = f"{max(total_count, n)} TA MEDIA"
    bb = draw.textbbox((0, 0), badge_txt, font=f_badge)
    bw, bh = (bb[2] - bb[0]) + 36, (bb[3] - bb[1]) + 22
    bx1, by1 = W - 46 - bw, 31
    draw.rounded_rectangle((bx1, by1, bx1 + bw, by1 + bh), radius=12, fill=(229, 9, 20, 255))
    draw.text((bx1 + bw // 2, by1 + bh // 2), badge_txt, font=f_badge, anchor="mm", fill=(255, 255, 255, 255))

    area_top, area_bottom = 104, H - 28
    area_h = area_bottom - area_top
    footer_h = 42

    if n == 1:
        backdrop = ImageOps.fit(cards[0][2], (W - 92, area_h), method=Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(radius=28))
        bg_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        bg_layer.paste(backdrop.convert("RGBA"), (46, area_top))
        bg_layer.paste(Image.new("RGBA", (W - 92, area_h), (8, 10, 16, 155)), (46, area_top))
        canvas = Image.alpha_composite(canvas, bg_layer)
        rows = [cards]
        poster_h = min(500, area_h - footer_h - 24)
        card_w = int(poster_h * 2 / 3)
        gap_x, gap_y = 0, 0
    elif n <= 3:
        rows = [cards]
        gap_x, gap_y = 30, 0
        card_w = min(264, (W - 120 - gap_x * (n - 1)) // n)
        poster_h = min(area_h - footer_h - 16, int(card_w * 1.4))
    elif n <= 6:
        split = (n + 1) // 2 if n >= 5 else n
        rows = [cards[:split], cards[split:]] if n >= 5 else [cards]
        gap_x, gap_y = 32, 22
        cols = len(rows[0])
        card_w = min(272, (W - 140 - gap_x * (cols - 1)) // cols)
        poster_h = min(344, (area_h - gap_y * (len(rows) - 1)) // len(rows) - footer_h)
    else:
        split = (n + 1) // 2
        rows = [cards[:split], cards[split:]]
        gap_x, gap_y = 22, 20
        poster_h = min(266, (area_h - gap_y) // 2 - footer_h)
        card_w = int(poster_h * 2 / 3)

    card_h = poster_h + footer_h
    total_grid_h = len(rows) * card_h + max(0, len(rows) - 1) * gap_y
    start_y = area_top + (area_h - total_grid_h) // 2

    for r_idx, row in enumerate(rows):
        row_w = len(row) * card_w + max(0, len(row) - 1) * gap_x
        x = (W - row_w) // 2
        y = start_y + r_idx * (card_h + gap_y)
        for num, lbl, poster in row:
            shadow = Image.new("RGBA", (card_w + 16, card_h + 16), (0, 0, 0, 0))
            ImageDraw.Draw(shadow).rounded_rectangle((8, 10, card_w + 11, card_h + 13), radius=16, fill=(0, 0, 0, 150))
            canvas.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(radius=6)), (x - 8, y - 6))
            tile = _rounded_card(poster, card_w, poster_h, footer_h, num, lbl, f_num, f_lbl)
            canvas.alpha_composite(tile, (x, y))
            x += card_w + gap_x

    out = io.BytesIO()
    canvas.convert("RGB").save(out, format="JPEG", quality=91, optimize=True)
    return out.getvalue()
