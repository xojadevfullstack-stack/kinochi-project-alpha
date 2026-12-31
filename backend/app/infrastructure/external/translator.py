"""
Translation Service using Gemini API with Google Translate fallback.
Translates movie and series descriptions into natural, engaging Uzbek (Latin script).
"""
import hashlib
import logging
import re
from typing import Tuple
import httpx
from app.core.config import settings
from app.core.cache import get_cache, set_cache

logger = logging.getLogger(__name__)

CYRILLIC_TO_LATIN_MAP = {
    'А': 'A', 'а': 'a', 'Б': 'B', 'б': 'b', 'В': 'V', 'в': 'v', 'Г': 'G', 'г': 'g',
    'Д': 'D', 'д': 'd', 'Е': 'E', 'е': 'e', 'Ё': 'Yo', 'ё': 'yo', 'Ж': 'J', 'ж': 'j',
    'З': 'Z', 'з': 'z', 'И': 'I', 'и': 'i', 'Й': 'Y', 'й': 'y', 'К': 'K', 'к': 'k',
    'Л': 'L', 'л': 'l', 'М': 'M', 'м': 'm', 'Н': 'N', 'н': 'n', 'О': 'O', 'о': 'o',
    'П': 'P', 'п': 'p', 'Р': 'R', 'р': 'r', 'С': 'S', 'с': 's', 'Т': 'T', 'т': 't',
    'У': 'U', 'у': 'u', 'Ф': 'F', 'ф': 'f', 'Х': 'X', 'х': 'x', 'Ц': 'Ts', 'ц': 'ts',
    'Ч': 'Ch', 'ch': 'ch', 'Ш': 'Sh', 'ш': 'sh', 'Щ': 'Sh', 'щ': 'sh', 'Ъ': '', 'ъ': '',
    'Ы': 'I', 'ы': 'i', 'Ь': '', 'ь': '', 'Э': 'E', 'э': 'e', 'Ю': 'Yu', 'ю': 'yu',
    'Я': 'Ya', 'я': 'ya', 'Ў': 'O\'', 'ў': 'o\'', 'Қ': 'Q', 'қ': 'q', 'Ғ': 'G\'', 'ғ': 'g\'',
    'Ҳ': 'H', 'ҳ': 'h'
}


def cyrillic_to_latin(text: str) -> str:
    """Russian / Uzbek Cyrillic matnni o'zbek lotin alifbosiga o'giradi."""
    if not text:
        return ""
    return "".join(CYRILLIC_TO_LATIN_MAP.get(c, c) for c in text)


def _is_latin_text(text: str) -> bool:
    """Return True if text contains Latin letters and no CJK/Cyrillic/Hangul scripts."""
    if not text:
        return False
    has_latin = any(("a" <= ch.lower() <= "z") for ch in text)
    has_non_latin_script = any(
        ("\u0400" <= ch <= "\u04FF")
        or ("\u4E00" <= ch <= "\u9FFF")
        or ("\u3040" <= ch <= "\u30FF")
        or ("\uAC00" <= ch <= "\uD7AF")
        for ch in text
    )
    return has_latin and not has_non_latin_script


def _is_uzbek_cyrillic(text: str) -> bool:
    """Heuristic: Uzbek Cyrillic uses specific letters (ў, қ, ғ, ҳ) rarely found in Russian."""
    if not text:
        return False
    return any(ch in "ўқғҳЎҚҒҲ" for ch in text)


def _detect_source_lang(text: str) -> str:
    if any("\u0400" <= ch <= "\u04FF" for ch in text):
        return "ru"
    if _is_latin_text(text):
        return "en"
    return "auto"


def extract_gemini_text(data: dict) -> str:
    """Return final non-thought text part from Gemini or Gemma 4 JSON responses."""
    candidates = data.get("candidates") or []
    if not candidates:
        return ""
    parts = (candidates[0].get("content") or {}).get("parts") or []
    non_thought = [
        str(p.get("text") or "").strip()
        for p in parts
        if isinstance(p, dict) and not p.get("thought") and str(p.get("text") or "").strip()
    ]
    if non_thought:
        return non_thought[-1]
    for p in reversed(parts):
        if isinstance(p, dict) and str(p.get("text") or "").strip():
            return str(p.get("text") or "").strip()
    return ""


def contains_cyrillic_prose(text: str) -> bool:
    """Return True if text contains a contiguous Cyrillic word/phrase (4+ Cyrillic letters)."""
    return bool(re.search(r"[\u0400-\u04FF]{4,}", text or ""))


def normalize_uzbek_title_orthography(title: str) -> str:
    """Standardize Uzbek apostrophes, common hyphenation, franchise typos/names, and whitespace."""
    if not title:
        return ""
    norm = title.replace("’", "'").replace("‘", "'").replace("ʻ", "'").replace("ʼ", "'").replace("`", "'")
    norm = re.sub(r"\baka\s+uka\b", "aka-uka", norm, flags=re.IGNORECASE)
    norm = re.sub(r"\bformasaj\b", "Forsaj", norm, flags=re.IGNORECASE)
    norm = re.sub(r"\bbeshinchi\s+forsaj\b", "Forsaj 5", norm, flags=re.IGNORECASE)
    norm = re.sub(r"\bfast\s*&\s*furious\s+(\d+)\b", r"Forsaj \1", norm, flags=re.IGNORECASE)
    norm = re.sub(r"\bfast\s+five\b", "Forsaj 5", norm, flags=re.IGNORECASE)
    norm = re.sub(r"\bfast\s+x\b", "Forsaj 10", norm, flags=re.IGNORECASE)
    norm = re.sub(r"\bo'yinlar\s+ochko'zi\b", "Hayot-mamot o'yinlari", norm, flags=re.IGNORECASE)
    norm = re.sub(r"\b(?:the\s+)?hunger\s+games\b", "Hayot-mamot o'yinlari", norm, flags=re.IGNORECASE)
    norm = re.sub(r"\bruhlar\s+dengizida\s+yo'qolganlar\b", "Ruhlar olami", norm, flags=re.IGNORECASE)
    norm = re.sub(r"\bspirited\s+away\b", "Ruhlar olami", norm, flags=re.IGNORECASE)
    norm = re.sub(r"\bit's\s+what's\s+inside\b", "Ichimizdagi sir", norm, flags=re.IGNORECASE)
    norm = re.sub(r"\s+", " ", norm).strip()
    if re.fullmatch(r"thor", norm, flags=re.IGNORECASE):
        return "Tor"
    return norm


def clean_translated_title_output(raw_text: str, fallback: str = "") -> str:
    """Strips AI explanatory chatter/preambles and returns a clean, concise title."""
    if not raw_text:
        return fallback
    lines = [ln.strip().strip('\'"`* .:') for ln in raw_text.splitlines() if ln.strip()]
    if not lines:
        return fallback
    candidate = lines[-1]
    chatter_markers = (
        "xalqaro bozor",
        "ushbu film",
        "tarjima qilinadi",
        "inglizcha nomi",
        "o'zbek tilida",
        "original nomi",
    )
    if any(m in candidate.lower() for m in chatter_markers):
        parts = [p.strip().strip('\'"`* .:') for p in candidate.split(".") if p.strip()]
        if parts and len(parts[-1]) <= 60 and not any(m in parts[-1].lower() for m in chatter_markers):
            candidate = parts[-1]
        elif fallback:
            return fallback
    if len(candidate) > 85 and fallback:
        return fallback
    return candidate



GEMINI_MODELS = [
    "gemini-flash-lite-latest",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-flash-latest",
    "gemini-3.5-flash",
    "gemini-3-flash-preview",
    "gemma-4-26b-a4b-it",
    "gemma-4-31b-it",
]


def _chunk_text_for_mymemory(text: str, max_len: int = 420) -> list[str]:
    clean = re.sub(r"\s+", " ", (text or "").strip())
    if len(clean) <= max_len:
        return [clean] if clean else []
    sentences = re.split(r"(?<=[.!?])\s+", clean)
    chunks: list[str] = []
    cur = ""
    for sent in sentences:
        if len(sent) > max_len:
            if cur:
                chunks.append(cur)
                cur = ""
            for i in range(0, len(sent), max_len):
                chunks.append(sent[i:i + max_len])
        elif cur and len(cur) + 1 + len(sent) > max_len:
            chunks.append(cur)
            cur = sent
        else:
            cur = f"{cur} {sent}".strip() if cur else sent
    if cur:
        chunks.append(cur)
    return chunks


class TranslatorService:
    def __init__(self, api_key: str | None = None):
        self._custom_key = api_key

    @property
    def api_key(self) -> str:
        keys = self._resolve_keys()
        return keys[0] if keys else ""

    def _resolve_keys(self) -> list[str]:
        from app.core.gemini_keys import resolve_gemini_keys

        return resolve_gemini_keys("enrich", api_key=self._custom_key, fallback_key=settings.GEMINI_API_KEY)

    def _get_cache_key(self, text: str) -> str:
        text_hash = hashlib.sha256(text.strip().encode("utf-8")).hexdigest()[:16]
        return f"cache:translate:uz:{text_hash}"

    def _get_title_cache_key(self, title: str, original_title: str | None = None) -> str:
        combined = f"{title.strip()}::{(original_title or '').strip()}"
        text_hash = hashlib.sha256(combined.encode("utf-8")).hexdigest()[:16]
        return f"cache:translate:title:uz:{text_hash}"

    async def _translate_via_free_fallbacks(self, text: str) -> str | None:
        """Try multiple free machine-translation endpoints before giving up."""
        source_lang = _detect_source_lang(text)
        headers = {"User-Agent": "Mozilla/5.0"}

        # 1. Google Translate GTX
        try:
            gtx_url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl={source_lang}&tl=uz&dt=t"
            async with httpx.AsyncClient(timeout=7.0, headers=headers) as client:
                resp = await client.post(gtx_url, data={"q": text})
                if resp.status_code == 200:
                    data = resp.json()
                    res_parts = [item[0] for item in data[0] if item and item[0]]
                    gtx_text = "".join(res_parts).strip()
                    if gtx_text:
                        return gtx_text
        except Exception as e:
            logger.warning(f"Google Translate fallback error: {e}")

        # 2. Google Translate dict-chrome-ex mirror
        try:
            async with httpx.AsyncClient(timeout=7.0, headers=headers) as client:
                resp = await client.get(
                    "https://clients5.google.com/translate_a/t",
                    params={"client": "dict-chrome-ex", "sl": source_lang, "tl": "uz", "q": text},
                )
                if resp.status_code == 200:
                    data = resp.json()
                    if isinstance(data, list) and data:
                        first = data[0]
                        if isinstance(first, str) and first.strip():
                            return first.strip()
                        if isinstance(first, list) and first and isinstance(first[0], str):
                            return first[0].strip()
        except Exception as e:
            logger.warning(f"Google clients5 fallback error: {e}")

        # 3. MyMemory API (chunked for long texts when needed)
        if source_lang in ("ru", "en"):
            try:
                chunks = _chunk_text_for_mymemory(text, max_len=420)
                out_parts: list[str] = []
                async with httpx.AsyncClient(timeout=7.0, headers=headers) as client:
                    for ch in chunks:
                        resp = await client.get(
                            "https://api.mymemory.translated.net/get",
                            params={"q": ch, "langpair": f"{source_lang}|uz"},
                        )
                        if resp.status_code != 200:
                            out_parts = []
                            break
                        data = resp.json()
                        translated = (data.get("responseData") or {}).get("translatedText") or ""
                        if not translated.strip() or "MYMEMORY WARNING" in translated.upper():
                            out_parts = []
                            break
                        out_parts.append(translated.strip())
                if out_parts:
                    return " ".join(out_parts).strip()
            except Exception as e:
                logger.warning(f"MyMemory fallback error: {e}")

        return None

    async def translate_title_to_uzbek(
        self,
        title: str,
        original_title: str | None = None,
        en_title: str | None = None,
        media_type: str | None = None,
        genres: str | None = None,
        release_year: int | None = None,
    ) -> Tuple[str, bool]:
        """
        Translates movie/series title into Uzbek (Latin script).
        """
        clean_title = (title or "").strip()
        clean_orig = (original_title or "").strip()
        clean_en = (en_title or "").strip()
        if not clean_title and not clean_orig and not clean_en:
            return "", False

        target_title = clean_title or clean_en or clean_orig
        latin_fallback = (
            clean_en
            if _is_latin_text(clean_en)
            else (clean_orig if _is_latin_text(clean_orig) else "")
        )

        # 1. Check Redis Cache
        cache_key = self._get_title_cache_key(target_title, clean_orig)
        cached = await get_cache(cache_key)
        if cached:
            cleaned_cached = clean_translated_title_output(cached, fallback=latin_fallback or clean_title)
            if cleaned_cached and (_is_latin_text(cleaned_cached) or not latin_fallback):
                return cleaned_cached, True

        # 2. Try Gemini API
        if self.api_key:
            ctx_parts = []
            if media_type:
                ctx_parts.append(f"Turi: {media_type}")
            if genres:
                ctx_parts.append(f"Janri: {genres}")
            if release_year:
                ctx_parts.append(f"Yili: {release_year}")
            ctx_line = ("Kontekst: " + ", ".join(ctx_parts) + "\n") if ctx_parts else ""
            prompt = (
                "Quyidagi film yoki serial sarlavhasini (nomini) o'zbek tiliga (lotin alifbosida) eng to'g'ri, adabiy va o'zbek tomoshabinlariga tanish tarzda tarjima qil.\n"
                "Qoidalar:\n"
                "1. Agar film/serial O'zbekistonda ma'lum bir o'zbekcha nom bilan mashhur bo'lsa "
                "(masalan: 'Один дома' -> 'Uyda yolg'iz', 'Истребитель демонов' -> 'Iblislar qotili', "
                "'Стальной алхимик: Братство' / 'Fullmetal Alchemist: Brotherhood' -> 'Po'lat alximik: Birodarlik', "
                "'Человек-паук' -> 'O'rgimchak odam', 'Побег из Шоушенка' -> 'Shoushenkdan qochish', "
                "'Голодные игры' / 'Hunger Games' -> 'Hayot-mamot o'yinlari', "
                "'Унесённые призраками' / 'Spirited Away' -> 'Ruhlar olami', "
                "'Тор' / 'Thor' -> 'Tor'), aynan o'sha o'zbekcha nomini qaytar.\n"
                "2. So'zma-so'z robot kalka tarjima qilma! Ma'nosiga qarab tabiiy o'zbekcha nom tuz "
                "(masalan: 'Дорогая, я увеличил ребёнка' / 'Honey, I Blew Up the Kid' -> 'Azizam, bolani katta qilib qo'ydim' ['kattalashtirdim' emas]; "
                "'Блуждающая Земля' / 'The Wandering Earth' -> 'Darbadar Yer' ['Qochgan Yer' emas]; "
                "'То, что внутри' / 'It's What's Inside' -> 'Ichimizdagi sir').\n"
                "3. Agar bu O'zbekistonda mashhur franshiza bo'lsa, hamma qismlarini bir xil standartda tarjima qil "
                "(masalan: 'Форсаж 4' / 'Fast & Furious 4' -> 'Forsaj 4', 'Форсаж 5' / 'Fast Five' -> 'Forsaj 5', "
                "'Тройной форсаж: Токийский Дрифт' -> 'Forsaj 3: Tokio drifti', 'Форсаж 10' / 'Fast X' -> 'Forsaj 10'). "
                "Faqat xos ism yoki yakka brend nomlarini (masalan: 'Avatar', 'Batman', 'Interstellar', 'Naruto', 'Oppenheimer', 'Vox Lux') lotincha asl shaklda qoldir.\n"
                "4. Faqat lotin yozuvida bo'lsin (kirill yozuvi mutlaqo bo'lmasin) va imlo qoidalariga (o', g', ch, sh, -uka) rioya qil.\n"
                "5. Hech qanday tirnoq, nuqta yoki ortiqcha izoh yozma. FAQAT bitta nomning o'zini qaytar:\n\n"
                f"{ctx_line}"
                f"Nomi: {target_title}\n"
                f"{f'Inglizcha nomi: {clean_en}' if clean_en and clean_en != target_title else ''}\n"
                f"{f'Original nomi: {clean_orig}' if clean_orig and clean_orig not in (target_title, clean_en) else ''}"
            )
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.1},
            }

            from app.core.gemini_keys import is_key_model_cooled_down, mark_key_model_cooldown

            for model in GEMINI_MODELS:
                for api_key in self._resolve_keys():
                    if is_key_model_cooled_down(api_key, model):
                        continue
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
                    try:
                        async with httpx.AsyncClient(timeout=10.0) as client:
                            resp = await client.post(url, json=payload)
                            if resp.status_code == 200:
                                data = resp.json()
                                res_text = extract_gemini_text(data)
                                res_text = clean_translated_title_output(
                                    res_text, fallback=latin_fallback or clean_title
                                )
                                if res_text:
                                    if any("\u0400" <= c <= "\u04FF" for c in res_text):
                                        res_text = cyrillic_to_latin(res_text)
                                    res_text = normalize_uzbek_title_orthography(res_text)
                                    await set_cache(cache_key, res_text, ttl_seconds=2592000)
                                    return res_text, True
                            else:
                                if resp.status_code in (401, 403, 404, 429, 503):
                                    mark_key_model_cooldown(api_key, model, resp.status_code)
                                logger.warning(f"Gemini {model} title translation status {resp.status_code}")
                    except Exception as e:
                        logger.warning(f"Gemini {model} title translation error: {e}")

        # 3. Fallback: Free translators (marked is_translated=False & NOT cached 30d so calques don't stick)
        fallback_raw = await self._translate_via_free_fallbacks(clean_en or target_title)
        if fallback_raw:
            fb_text = fallback_raw.strip().strip('\'"`* .').strip()
            if fb_text:
                if any("\u0400" <= c <= "\u04FF" for c in fb_text):
                    fb_text = cyrillic_to_latin(fb_text)
                return fb_text, False

        # 4. Safe fallback: prefer Latin/English title over CJK or untranslated Russian Cyrillic
        if latin_fallback:
            return latin_fallback, False
        if any("\u0400" <= c <= "\u04FF" for c in target_title):
            return cyrillic_to_latin(target_title), False

        return target_title, False

    async def translate_to_uzbek(self, text: str) -> Tuple[str, bool]:
        """
        Translates text to Uzbek (Latin).
        Returns: (translated_text, is_translated_flag)
        """
        clean_text = (text or "").strip()
        if not clean_text:
            return "", False

        # 1. Check Redis Cache
        cache_key = self._get_cache_key(clean_text)
        cached = await get_cache(cache_key)
        if cached:
            # Agar keshda tasodifan kirill yozuvli eski matn saqlangan bo'lsa, lotinga o'giramiz
            if any('\u0400' <= c <= '\u04FF' for c in cached):
                cached = cyrillic_to_latin(cached)
            return cached, True

        # 2. Try Gemini API
        if self.api_key:
            prompt = (
                "Quyidagi film/serial tavsifini o'zbek tiliga (lotin alifbosida) ravon, qiziqarli va tabiiy qilib tarjima qil. "
                "Qahramonlar va aktyorlar ismlarini to'g'ri saqlab qol. "
                "Faqat lotin alifbosida yoz (kirill harflari mutlaqo bo'lmasin). "
                "Hech qanday qo'shimcha izoh, tushuntirish yoki kirish so'z yozma, FAQAT tarjima qilingan matnning o'zini qaytar:\n\n"
                f"{clean_text}"
            )
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.2},
            }

            from app.core.gemini_keys import is_key_model_cooled_down, mark_key_model_cooldown

            for model in GEMINI_MODELS:
                for api_key in self._resolve_keys():
                    if is_key_model_cooled_down(api_key, model):
                        continue
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
                    try:
                        async with httpx.AsyncClient(timeout=12.0) as client:
                            resp = await client.post(url, json=payload)
                            if resp.status_code == 200:
                                data = resp.json()
                                res_text = extract_gemini_text(data)
                                if res_text:
                                    if any('\u0400' <= c <= '\u04FF' for c in res_text):
                                        res_text = cyrillic_to_latin(res_text)
                                    # Cache for 30 days
                                    await set_cache(cache_key, res_text, ttl_seconds=2592000)
                                    return res_text, True
                            else:
                                if resp.status_code in (401, 403, 404, 429, 503):
                                    mark_key_model_cooldown(api_key, model, resp.status_code)
                                logger.warning(f"Gemini {model} returned status {resp.status_code}: {resp.text[:100]}")
                    except Exception as e:
                        logger.warning(f"Gemini {model} translation error: {e}")

        # 3. Fallback: Free translators (short 5-min cache so machine fallback never sticks for 30 days)
        fb_text = await self._translate_via_free_fallbacks(clean_text)
        if fb_text:
            if any("\u0400" <= c <= "\u04FF" for c in fb_text):
                fb_text = cyrillic_to_latin(fb_text)
            await set_cache(cache_key, fb_text, ttl_seconds=300)
            return fb_text, True

        # 4. Only transliterate actual Uzbek Cyrillic; never turn Russian prose into fake Latin
        if _is_uzbek_cyrillic(clean_text):
            return cyrillic_to_latin(clean_text), True

        return clean_text, False

    async def _translate_query_via_gtx(self, text: str, target_lang: str, source_lang: str = "auto") -> str | None:
        """Translate a short search query using free Google Translate GTX endpoint."""
        clean = (text or "").strip()
        if not clean:
            return None
        try:
            url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl={source_lang}&tl={target_lang}&dt=t"
            async with httpx.AsyncClient(timeout=5.0, headers={"User-Agent": "Mozilla/5.0"}) as client:
                resp = await client.post(url, data={"q": clean})
                if resp.status_code == 200:
                    data = resp.json()
                    res = "".join(item[0] for item in data[0] if item and item[0]).strip()
                    return res or None
        except Exception as e:
            logger.debug("GTX query translation error (%s->%s): %s", source_lang, target_lang, e)
        return None

    async def translate_search_queries_for_tmdb(self, query: str) -> list[str]:
        """Expand an Uzbek/Cyrillic/translit movie or series query into EN/RU TMDb queries."""
        import asyncio
        import json

        clean = (query or "").strip()
        if len(clean) < 2 or clean.isdigit():
            return []

        q_hash = hashlib.sha256(clean.lower().encode("utf-8")).hexdigest()[:16]
        cache_key = f"cache:tmdb:q_expand:v2:{q_hash}"
        cached = await get_cache(cache_key)
        if isinstance(cached, list):
            return cached

        candidates: list[str] = []
        if self.api_key:
            from app.core.gemini_keys import is_key_model_cooled_down, mark_key_model_cooldown

            prompt = (
                "Foydalanuvchi TMDb dan kino yoki serial qidirmoqda. "
                "So'rovni (o'zbek lotin, o'zbek kirill yoki translit bo'lishi mumkin) "
                "eng mashhur inglizcha ('en') va ruscha ('ru') asl film/serial nomiga o'gir. "
                'FAQAT JSON qaytar: {"en": "...", "ru": "..."}. Izoh yozma.\n'
                f"So'rov: {clean}"
            )
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
            }
            for model in GEMINI_MODELS[:3]:
                for api_key in self._resolve_keys()[:2]:
                    if is_key_model_cooled_down(api_key, model):
                        continue
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
                    try:
                        async with httpx.AsyncClient(timeout=5.0) as client:
                            resp = await client.post(url, json=payload)
                        if resp.status_code == 200:
                            raw = extract_gemini_text(resp.json()).strip().strip("`")
                            if raw.lower().startswith("json"):
                                raw = raw[4:].strip()
                            parsed = json.loads(raw)
                            if isinstance(parsed, dict):
                                for key in ("en", "ru"):
                                    val = str(parsed.get(key) or "").strip()
                                    if val and val.lower() != clean.lower() and val not in candidates:
                                        candidates.append(val)
                            if candidates:
                                break
                        elif resp.status_code in (401, 403, 404, 429, 503):
                            mark_key_model_cooldown(api_key, model, resp.status_code)
                    except Exception as e:
                        logger.debug("Gemini query expand error (%s): %s", model, e)
                if candidates:
                    break

        if not candidates:
            src_lang = "uz" if any(ch in "ўқғҳЎҚҒҲ'’‘ʻʼ" for ch in clean) else "auto"
            en_res, ru_res = await asyncio.gather(
                self._translate_query_via_gtx(clean, "en", source_lang=src_lang),
                self._translate_query_via_gtx(clean, "ru", source_lang=src_lang),
                return_exceptions=True,
            )
            for item in (en_res, ru_res):
                if isinstance(item, str):
                    val = item.strip()
                    if val and val.lower() != clean.lower() and val not in candidates:
                        candidates.append(val)

        if candidates:
            await set_cache(cache_key, candidates, ttl_seconds=2592000)
        return candidates

    async def translate_titles_batch_to_uzbek(self, items: list[dict]) -> dict[str, str]:
        """Translate a batch of TMDB movie/series titles into natural Uzbek (Latin) in one Gemini call."""
        import ast
        import asyncio
        import json

        def _unwrap_title(raw_val: object) -> str:
            if isinstance(raw_val, dict):
                raw_val = raw_val.get("title") or raw_val.get("uz") or raw_val.get("name") or ""
            text = str(raw_val or "").strip()
            if text.startswith("{") and text.endswith("}"):
                parsed_obj = None
                try:
                    parsed_obj = json.loads(text)
                except Exception:
                    try:
                        parsed_obj = ast.literal_eval(text)
                    except Exception:
                        return ""
                if isinstance(parsed_obj, dict):
                    return _unwrap_title(parsed_obj)
                return ""
            if "{" in text or "}" in text:
                return ""
            return text

        if not items:
            return {}

        results: dict[str, str] = {}
        pending: list[dict] = []
        cache_keys: dict[str, str] = {}

        for it in items:
            key = str(it.get("key") or "")
            title = str(it.get("title") or "").strip()
            orig = str(it.get("original_title") or "").strip()
            if not key or (not title and not orig):
                continue
            target = title or orig
            ck = self._get_title_cache_key(target, orig)
            cache_keys[key] = ck
            cached = await get_cache(ck)
            cached_clean = _unwrap_title(cached) if isinstance(cached, str) else ""
            if cached_clean and not (cached.strip().startswith("{") and cached.strip().endswith("}")):
                results[key] = normalize_uzbek_title_orthography(
                    clean_translated_title_output(cached_clean, fallback=orig or title)
                )
            else:
                pending.append({"key": key, "title": target, "orig": orig})

        if not pending:
            return results

        # 1. Single batch Gemini JSON call using a flat {key: title} string map
        if self.api_key:
            from app.core.gemini_keys import is_key_model_cooled_down, mark_key_model_cooldown

            payload_map = {
                p["key"]: (
                    f"{p['title']} ({p['orig']})"
                    if p["orig"] and p["orig"] != p["title"]
                    else p["title"]
                )
                for p in pending
            }
            prompt = (
                "Quyidagi kino/serial nomlarini o'zbek tiliga (lotin alifbosida) tabiiy va "
                "O'zbekistonda mashhur bo'lgan shaklda tarjima qil.\n"
                "Misollar: 'Мстители' / 'The Avengers' -> 'Qasoskorlar', "
                "'Игра в кальмара' / 'Squid Game' -> 'Kalmar o'yini', "
                "'Человек-паук' / 'Spider-Man' -> 'O'rgimchak odam', "
                "'Один дома' / 'Home Alone' -> 'Uyda yolg'iz', "
                "'Форсаж' / 'Fast & Furious' -> 'Forsaj'. "
                "Xos ism/brend nomlarini (Avatar, Naruto, Batman) lotincha asl holda qoldir. "
                "Kirill harflari mutlaqo bo'lmasin. "
                'FAQAT oddiy JSON obyekt qaytar (ichma-ich obyekt ISHLATMA): {"<key>": "<o\'zbekcha nom>", ...}.\n'
                f"{json.dumps(payload_map, ensure_ascii=False)}"
            )
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
            }
            for model in GEMINI_MODELS[:3]:
                for api_key in self._resolve_keys()[:2]:
                    if is_key_model_cooled_down(api_key, model):
                        continue
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
                    try:
                        async with httpx.AsyncClient(timeout=6.0) as client:
                            resp = await client.post(url, json=payload)
                        if resp.status_code == 200:
                            raw = extract_gemini_text(resp.json()).strip().strip("`")
                            if raw.lower().startswith("json"):
                                raw = raw[4:].strip()
                            parsed = json.loads(raw)
                            if isinstance(parsed, dict):
                                for p in pending:
                                    k = p["key"]
                                    val = _unwrap_title(parsed.get(k))
                                    if not val:
                                        continue
                                    if any("\u0400" <= c <= "\u04FF" for c in val):
                                        val = cyrillic_to_latin(val)
                                    cleaned = normalize_uzbek_title_orthography(
                                        clean_translated_title_output(val, fallback=p["orig"] or p["title"])
                                    )
                                    if cleaned and "{" not in cleaned and "}" not in cleaned:
                                        results[k] = cleaned
                                        await set_cache(cache_keys[k], cleaned, ttl_seconds=2592000)
                                break
                        elif resp.status_code in (401, 403, 404, 429, 503):
                            mark_key_model_cooldown(api_key, model, resp.status_code)
                    except Exception as e:
                        logger.debug("Gemini batch title translate error (%s): %s", model, e)
                if any(p["key"] in results for p in pending):
                    break

        # 2. Fast parallel GTX fallback for any titles still untranslated (short 5-min cache)
        missing = [p for p in pending if p["key"] not in results]
        if missing:
            gtx_outs = await asyncio.gather(
                *(
                    self._translate_query_via_gtx(p["title"], "uz", source_lang=_detect_source_lang(p["title"]))
                    for p in missing
                ),
                return_exceptions=True,
            )
            for p, raw in zip(missing, gtx_outs):
                if isinstance(raw, str) and raw.strip():
                    val = _unwrap_title(raw.strip().strip('\'"`* .').strip())
                    if not val:
                        continue
                    if any("\u0400" <= c <= "\u04FF" for c in val):
                        val = cyrillic_to_latin(val)
                    cleaned = normalize_uzbek_title_orthography(val)
                    if cleaned and "{" not in cleaned and "}" not in cleaned:
                        results[p["key"]] = cleaned
                        await set_cache(cache_keys[p["key"]], cleaned, ttl_seconds=300)

        return results


translator_service = TranslatorService()
