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


async def fetch_digest_poster_images(urls: list[str], *, max_count: int = 9) -> list[bytes]:
    """Download up to `max_count` valid poster images concurrently without failing the batch."""
    targets = [u.strip() for u in urls if u and u.strip().startswith(("http://", "https://"))][:max_count]
    if not targets:
        return []

    async def _one(client: httpx.AsyncClient, url: str) -> Optional[bytes]:
        try:
            r = await client.get(url)
            ctype = (r.headers.get("content-type") or "").lower()
            if r.status_code == 200 and r.content and ("image" in ctype or len(r.content) > 1024):
                return r.content
        except Exception as exc:
            logger.debug("Digest poster fetch skipped (%s): %s", url[:60], exc)
        return None

    async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
        results = await asyncio.gather(*(_one(client, u) for u in targets), return_exceptions=True)
    return [res for res in results if isinstance(res, bytes)]


def _rounded_tile(src: Image.Image, w: int, h: int, radius: int = 14) -> Image.Image:
    fitted = ImageOps.fit(src.convert("RGB"), (w, h), method=Image.Resampling.LANCZOS).convert("RGBA")
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=255)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.paste(fitted, (0, 0), mask)
    border = ImageDraw.Draw(out)
    border.rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, outline=(46, 55, 78, 220), width=2)
    return out


def build_digest_banner_bytes(
    *,
    poster_bytes_list: list[bytes],
    total_count: int,
    headline: str = "Yangi premyeralar",
    subtitle: str = "MediaPlusOfficialBot",
) -> Optional[bytes]:
    """Render a 1280x760 Cinema Red dark studio collage JPEG from up to 9 posters."""
    imgs: list[Image.Image] = []
    for raw in poster_bytes_list[:9]:
        try:
            with Image.open(io.BytesIO(raw)) as im:
                imgs.append(im.convert("RGB"))
        except Exception:
            continue
    if not imgs:
        return None

    W, H = 1280, 760
    canvas = Image.new("RGBA", (W, H), (10, 13, 20, 255))
    draw = ImageDraw.Draw(canvas)
    for y in range(H):
        t = y / H
        r = int(14 - 5 * t)
        g = int(18 - 6 * t)
        b = int(28 - 8 * t)
        draw.line([(0, y), (W, y)], fill=(r, g, b, 255))

    # Subtle Cinema Red top bar + corner ambient glow (strictly Primary Red #E50914)
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((-120, -140, 520, 260), fill=(229, 9, 20, 48))
    canvas = Image.alpha_composite(canvas, glow.filter(ImageFilter.GaussianBlur(radius=60)))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 0, W, 5), fill=(229, 9, 20, 255))

    # Header bar
    draw.rounded_rectangle((46, 30, 54, 78), radius=3, fill=(229, 9, 20, 255))
    f_title = _pick_font(32, bold=True)
    f_sub = _pick_font(18, bold=False)
    f_badge = _pick_font(20, bold=True)
    f_idx = _pick_font(18, bold=True)

    draw.text((70, 26), headline.upper(), font=f_title, fill=(248, 250, 252, 255))
    draw.text((70, 64), f"@{subtitle.lstrip('@')}", font=f_sub, fill=(148, 163, 184, 255))

    badge_txt = f"{max(total_count, len(imgs))} TA MEDIA"
    bb = draw.textbbox((0, 0), badge_txt, font=f_badge)
    bw, bh = (bb[2] - bb[0]) + 36, (bb[3] - bb[1]) + 22
    bx1, by1 = W - 46 - bw, 33
    draw.rounded_rectangle((bx1, by1, bx1 + bw, by1 + bh), radius=12, fill=(229, 9, 20, 255))
    draw.text((bx1 + bw // 2, by1 + bh // 2), badge_txt, font=f_badge, anchor="mm", fill=(255, 255, 255, 255))

    n = len(imgs)
    area_top, area_bottom = 112, H - 30
    area_h = area_bottom - area_top

    if n == 1:
        backdrop = ImageOps.fit(imgs[0], (W - 92, area_h), method=Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(radius=28))
        bg_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        bg_layer.paste(backdrop.convert("RGBA"), (46, area_top))
        dark = Image.new("RGBA", (W - 92, area_h), (8, 10, 16, 155))
        bg_layer.paste(dark, (46, area_top), dark)
        canvas = Image.alpha_composite(canvas, bg_layer)
        rows = [[(1, imgs[0])]]
        card_h = min(560, area_h - 32)
        card_w = int(card_h * 2 / 3)
        gap_x, gap_y = 0, 0
    elif n <= 5:
        rows = [[(i + 1, im) for i, im in enumerate(imgs)]]
        gap_x, gap_y = 22, 0
        max_w = (W - 92 - gap_x * (n - 1)) // n
        card_w = min(230, max_w)
        card_h = min(area_h - 24, int(card_w * 1.5))
        card_w = int(card_h * 2 / 3)
    else:
        split = (n + 1) // 2
        rows = [
            [(i + 1, imgs[i]) for i in range(split)],
            [(i + 1, imgs[i]) for i in range(split, n)],
        ]
        gap_x, gap_y = 22, 20
        card_h = min(286, (area_h - gap_y) // 2)
        card_w = int(card_h * 2 / 3)

    total_grid_h = len(rows) * card_h + max(0, len(rows) - 1) * gap_y
    start_y = area_top + (area_h - total_grid_h) // 2

    draw = ImageDraw.Draw(canvas)
    for r_idx, row in enumerate(rows):
        row_w = len(row) * card_w + max(0, len(row) - 1) * gap_x
        x = (W - row_w) // 2
        y = start_y + r_idx * (card_h + gap_y)
        for num, poster in row:
            shadow = Image.new("RGBA", (card_w + 14, card_h + 14), (0, 0, 0, 0))
            ImageDraw.Draw(shadow).rounded_rectangle((7, 9, card_w + 10, card_h + 12), radius=16, fill=(0, 0, 0, 145))
            canvas.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(radius=6)), (x - 7, y - 5))
            tile = _rounded_tile(poster, card_w, card_h, radius=14)
            canvas.alpha_composite(tile, (x, y))
            draw = ImageDraw.Draw(canvas)
            draw.rounded_rectangle((x + 10, y + 10, x + 42, y + 36), radius=8, fill=(229, 9, 20, 235))
            draw.text((x + 26, y + 23), str(num), font=f_idx, anchor="mm", fill=(255, 255, 255, 255))
            x += card_w + gap_x

    out = io.BytesIO()
    canvas.convert("RGB").save(out, format="JPEG", quality=90, optimize=True)
    return out.getvalue()
