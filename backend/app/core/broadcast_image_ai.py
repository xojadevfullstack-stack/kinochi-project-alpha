"""AI image prompt builder and Cloudflare Workers AI generator for broadcast banners."""
from __future__ import annotations

import base64
import io
import logging
import re
from typing import Optional

import httpx
from PIL import Image

from app.core.config import settings
from app.core.quota_budget import check_and_consume_budget

logger = logging.getLogger(__name__)

_CF_FLUX_MODEL = "@cf/black-forest-labs/flux-2-klein-4b"
_GEMINI_TEXT_MODELS = ("gemini-flash-lite-latest", "gemini-2.0-flash-lite", "gemini-2.0-flash")
_NO_TEXT_GUARD = "no text, no letters, no words, no numbers, no watermark, no logos, widescreen 16:9 composition"
_STYLE_SUFFIX = (
    "ultra-detailed dark cinema aesthetic, moody lighting, deep obsidian background "
    "with dramatic crimson red (#E50914) rim accents, volumetric light rays, "
    f"premium streaming platform key art, {_NO_TEXT_GUARD}"
)


async def build_broadcast_image_prompt(
    message_text: str,
    custom_prompt: Optional[str] = None,
) -> str:
    """Turn an Uzbek broadcast message (plus optional hint) into a text-free cinematic English prompt."""
    clean_hint = (custom_prompt or "").strip()
    clean_msg = re.sub(r"<[^>]+>", " ", message_text or "").strip()[:800]

    api_key = (settings.GEMINI_API_KEY or "").strip()
    if api_key and (clean_msg or clean_hint):
        instruction = (
            "Write ONE concise English visual prompt (max 45 words) for an image generator "
            "matching this Telegram cinema channel post. Focus only on concrete objects, mood, "
            "and lighting (dark cinema theme, subtle red #E50914 accent). Never include text, "
            "words, letters, logos, or watermarks. Output ONLY the prompt."
        )
        user_content = f"Post:\n{clean_msg}\nHint:\n{clean_hint}" if clean_hint else f"Post:\n{clean_msg}"
        payload = {
            "contents": [{"parts": [{"text": f"{instruction}\n\n{user_content}"}]}],
            "generationConfig": {"temperature": 0.6, "maxOutputTokens": 120},
        }
        async with httpx.AsyncClient(timeout=12.0) as client:
            for model in _GEMINI_TEXT_MODELS:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
                try:
                    resp = await client.post(url, json=payload)
                    if resp.status_code != 200:
                        continue
                    text = (
                        resp.json().get("candidates", [{}])[0]
                        .get("content", {}).get("parts", [{}])[0]
                        .get("text", "")
                    ).strip().strip('"').strip("'")
                    if text and len(text) >= 12:
                        return f"{text}, {_NO_TEXT_GUARD}"
                except Exception as exc:
                    logger.debug("Gemini broadcast prompt (%s) skipped: %s", model, exc)

    if clean_hint:
        return f"{clean_hint}, {_STYLE_SUFFIX}"
    return f"Modern sleek cinema streaming interface glowing inside a dark theater room, {_STYLE_SUFFIX}"


async def generate_broadcast_image_bytes(
    prompt: str,
    width: int = 1024,
    height: int = 576,
) -> tuple[Optional[bytes], Optional[str]]:
    """Generate a 16:9 JPEG broadcast image using Cloudflare Workers AI Flux with quota guard."""
    acc_id = (settings.CLOUDFLARE_ACCOUNT_ID or "").strip()
    token = (settings.CLOUDFLARE_API_TOKEN or "").strip()
    if not acc_id or not token:
        return None, "CLOUDFLARE_ACCOUNT_ID yoki CLOUDFLARE_API_TOKEN sozlanmagan"

    cf_ok, _ = await check_and_consume_budget("cloudflare_neurons", units=400)
    if not cf_ok:
        return None, "Cloudflare AI kunlik limit (429 / budget) tugagan, keyinroq urinib ko'ring"

    url = f"https://api.cloudflare.com/client/v4/accounts/{acc_id}/ai/run/{_CF_FLUX_MODEL}"
    headers = {"Authorization": f"Bearer {token}"}
    try:
        async with httpx.AsyncClient(timeout=90.0) as client:
            resp = await client.post(
                url,
                headers=headers,
                data={
                    "prompt": prompt[:900],
                    "width": str(width),
                    "height": str(height),
                    "safety_tolerance": "5",
                },
            )
        if resp.status_code == 429:
            return None, "Cloudflare AI quota tugadi (429)"
        if resp.status_code != 200:
            return None, f"Cloudflare AI HTTP {resp.status_code}"

        ctype = (resp.headers.get("content-type") or "").lower()
        if "json" in ctype:
            payload = resp.json()
            img_b64 = (payload.get("result") or {}).get("image") or payload.get("image")
            if not img_b64:
                return None, "Cloudflare AI rasm qaytarmadi"
            raw_out = base64.b64decode(img_b64)
        else:
            raw_out = resp.content

        with Image.open(io.BytesIO(raw_out)) as im:
            jpg_buf = io.BytesIO()
            im.convert("RGB").save(jpg_buf, format="JPEG", quality=92, optimize=True)
            return jpg_buf.getvalue(), None
    except Exception as exc:
        logger.warning("Cloudflare broadcast image generation error: %s", exc)
        return None, f"AI rasm yaratishda xato: {exc}"


_MODE_RULES = {
    "enhance": "Improve clarity, structure, flow, and persuasiveness while adding tasteful, relevant emojis.",
    "emojify": "Keep the meaning and facts unchanged, and add tasteful, relevant emojis for readability.",
    "fix_grammar": "Fix ONLY Uzbek Latin spelling, apostrophes (o', g'), punctuation, and grammar. Do not add emojis.",
    "style": "Rewrite strictly in the requested tone/style while preserving every fact, number, and link.",
}
_STYLE_RULES = {
    "formal": "formal, respectful, clear, and trustworthy (official MediaPlus announcement tone)",
    "friendly": "warm, friendly, and engaging community tone",
    "short": "concise, punchy, and easy to scan in 3-5 short lines",
    "promo": "energetic, motivating call-to-action tone without clickbait or false claims",
}


async def enhance_broadcast_text(
    message_text: str,
    mode: str = "enhance",
    style: str = "formal",
    max_length: int = 1024,
) -> tuple[Optional[str], Optional[str]]:
    """Enhance, emojify, proofread, or restyle Uzbek broadcast text using Gemini."""
    clean = (message_text or "").strip()
    if not clean:
        return None, "Matn bo'sh bo'lishi mumkin emas"

    api_key = (settings.GEMINI_API_KEY or "").strip()
    if not api_key:
        return None, "GEMINI_API_KEY sozlanmagan"

    mode_key = mode if mode in _MODE_RULES else "enhance"
    style_key = style if style in _STYLE_RULES else "formal"
    limit = max(200, min(4096, int(max_length or 1024)))
    instruction = (
        "You are an Uzbek copy editor for the MediaPlus cinema Telegram channel and bot.\n"
        f"Task ({mode_key}): {_MODE_RULES[mode_key]}\n"
        f"Tone/Style ({style_key}): {_STYLE_RULES[style_key]}\n"
        "Strict rules:\n"
        "1. Write ONLY in Uzbek Latin alphabet (proper o', g'). Never switch to Cyrillic or Russian.\n"
        "2. Preserve EVERY exact number, currency, percentage, @username, URL, and fact. Never invent facts.\n"
        "3. Use only Telegram-safe HTML tags (<b>, <i>, <code>) sparingly if helpful. No Markdown ** or #.\n"
        f"4. Keep total length strictly <= {limit} characters.\n"
        "5. Output ONLY the final rewritten post text, nothing else."
    )
    payload = {
        "contents": [{"parts": [{"text": f"{instruction}\n\nOriginal post:\n{clean}"}]}],
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 900},
    }
    async with httpx.AsyncClient(timeout=20.0) as client:
        for model in _GEMINI_TEXT_MODELS:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            try:
                resp = await client.post(url, json=payload)
                if resp.status_code != 200:
                    continue
                out = (
                    resp.json().get("candidates", [{}])[0]
                    .get("content", {}).get("parts", [{}])[0]
                    .get("text", "")
                ).strip()
                if out:
                    return out[:limit], None
            except Exception as exc:
                logger.debug("Gemini enhance text (%s) skipped: %s", model, exc)
    return None, "Gemini AI matnni qayta ishlay olmadi, birozdan so'ng urinib ko'ring"
