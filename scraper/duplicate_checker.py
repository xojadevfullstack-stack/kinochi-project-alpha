"""
Duplicate Checker for Kinochi Scraper & Grabber.
Directly connects to PostgreSQL (Neon DB) to detect existing movies and series,
preventing duplicate downloads, duplicate topic creation, and duplicate indexing.
"""

import re
import time
import asyncio
import logging
from typing import Optional, List, Dict, Any, Tuple
from dataclasses import dataclass
import asyncpg

from .config import DATABASE_URL

logger = logging.getLogger(__name__)

# List of common Uzbek noise words and phrases to strip for clean comparison
NOISE_PATTERNS = [
    r'\b(?:premyera|premyera\s*\d{4})\b',
    r'\b(?:yangi\s+premyera|yangi\s+marvel|yangi\s+dc|yangi\s+fasl|yangi\s+mavsum)\b',
    r'\b(?:uzbek|o[\'ʻ`’]zbek|ozbek)\s*tilida\b',
    r'\b(?:tarjima|tarjima\s*kino|tarjima\s*film|tarjima\s*serial)\b',
    r'\b(?:koreys|hind|turk|xitoy|rus|amerika)\s*(?:filmi|kino|seriali)\b',
    r'\b(?:barcha\s*qismlar|barcha\s*fasllar)\b',
    r'\b(?:onlayn\s*ko[\'ʻ`’]rish|onlayn\s*korish)\b',
    r'\b(?:hd\s*formatda|full\s*hd|1080p|720p|480p)\b',
    r'\b(?:treyler|trailer)\b',
    r'\b(?:multfilm|multik|multfilmi)\b',
    r'\b(?:kino|film|serial)\b',
]

def uzbek_stem_word(word: str) -> str:
    """
    O'zbek tili grammatik qo'shimchalarini (kelishik, egalik, ko'plik) tozalab o'zagini ajratadi.
    Masalan:
    'iyerusalimning' -> 'iyerusalim'
    'qirolichasi' -> 'qirolicha'
    'bolalar' -> 'bola'
    'shaharda' -> 'shahar'
    """
    if not word or len(word) < 4:
        return word
    w = word.lower()
    # 1. Murakkab uzun qo'shimchalar
    w = re.sub(r'(?:larning|larimiz|laringiz|larida|laridan|lariga|larini)$', '', w)
    # 2. Standart kelishik, ko'plik va egalik qo'shimchalari
    if len(w) >= 5:
        w = re.sub(r'(?:dagi|ning|dan|lar|ga|ka|qa|da|ni|si|imiz|ingiz|miz)$', '', w)
    # 3. Yolg'iz -i yoki -si qo'shimchasi
    if len(w) >= 4 and w.endswith('i') and w[-2] not in 'aeiouy':
        w = w[:-1]
    return w if len(w) >= 3 else word

def uzbek_stem_text(text: Optional[str]) -> str:
    """Matndagi har bir so'zni o'zbekcha stem qiladi."""
    if not text:
        return ""
    words = text.split()
    return " ".join(uzbek_stem_word(w) for w in words)

CYRILLIC_TO_LATIN = {
    'ш': 'sh', 'ч': 'ch', 'ц': 'ts', 'ё': 'yo', 'ю': 'yu', 'я': 'ya',
    'ў': 'o', 'ғ': 'g', 'қ': 'q', 'ҳ': 'h', 'щ': 'sh', 'ж': 'j',
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'з': 'z',
    'и': 'i', 'й': 'y', 'к': 'k', 'л': 'l', 'м': 'm', 'н': 'n', 'о': 'o',
    'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u', 'ф': 'f', 'х': 'h',
    'ы': 'y', 'э': 'e', 'ъ': '', 'ь': ''
}

def transliterate_cyrillic_to_latin(text: str) -> str:
    """Kirill alifbosidagi (o'zbek va rus) harflarni lotinchaga transliteratsiya qiladi."""
    if not text:
        return ""
    res = text.lower()
    for cyr, lat in CYRILLIC_TO_LATIN.items():
        res = res.replace(cyr, lat)
    return res

def normalize_uzbek_text(text: Optional[str]) -> str:
    """
    O'zbekcha matnni solishtirish uchun normalizatsiya qiladi:
    - Kichik harflarga o'tkazadi
    - Kirill yozuvidagi belgilarni lotinchaga transliteratsiya qiladi
    - Barcha apostrof turlarini (', ʻ, ’, `, ´) birxillashtiradi yoki olib tashlaydi
    - Belgilar, tinish belgilari va ortiqcha so'zlarni tozalaydi
    """
    if not text:
        return ""
    
    t = text.lower().strip()
    
    # Kirill yozuvini lotinchaga o'tkazish
    t = transliterate_cyrillic_to_latin(t)
    
    # Apostroflarni standartlashtirish
    t = re.sub(r'[\u02bb\u02bc\u2018\u2019\u0060\u00b4\']', "'", t)
    
    # Shovqin iboralarni tozalash
    for pat in NOISE_PATTERNS:
        t = re.sub(pat, " ", t, flags=re.IGNORECASE)
        
    # Tinish belgilari va keraksiz belgilarni bo'shliq bilan almashtirish
    t = re.sub(r'[\.,:;!\?_\-\[\]\(\)\{\}\"\'\\\/~@#\$%\^&\*\+=]', " ", t)
    
    # Ortiqcha bo'shliqlarni qisqartirish
    t = re.sub(r'\s+', " ", t).strip()
    return t

def to_slug(text: Optional[str]) -> str:
    """
    Faqat harf va raqamlarni qoldiradi (barcha bo'shliq va belgilarsiz).
    Masalan: "O'rgimchak-Odam" -> "orgimchakodam"
    x va h harflari o'zbek tilida tez-tez adashtirilgani sababli birxillashtiriladi:
    "Ruxshunos" -> "ruhshunos", "Ruhshunos" -> "ruhshunos"
    (sh va ch harf birikmalari buzilmaydi)
    """
    if not text:
        return ""
    norm = normalize_uzbek_text(text)
    norm = re.sub(r'(?<![sc])x', 'h', norm)
    return re.sub(r'[^a-z0-9]', '', norm)

def to_stem_slug(text: Optional[str]) -> str:
    """
    Grammatik qo'shimchalardan tozalangan o'zak slug hosil qiladi:
    'Iyerusalimning go\'zallik qirolichasi' -> 'iyerusalimgozallikqirolicha'
    'Iyerusalim go\'zallik qirolichasi' -> 'iyerusalimgozallikqirolicha'
    """
    if not text:
        return ""
    norm = normalize_uzbek_text(text)
    stemmed = uzbek_stem_text(norm)
    stemmed = re.sub(r'(?<![sc])x', 'h', stemmed)
    return re.sub(r'[^a-z0-9]', '', stemmed)

def extract_title_variants(raw_title: str) -> List[str]:
    """
    Sarlavhadan bir nechta variantlarni ajratib oladi:
    Masalan:
    'Odisseya / Odisey' -> ['Odisseya', 'Odisey', 'Odisseya / Odisey']
    'Shelbilar oilasi (Peaky Blinders)' -> ['Shelbilar oilasi', 'Peaky Blinders']
    'Akulalar orasida / Qo\'rquv changalida' -> ['Akulalar orasida', 'Qo\'rquv changalida']
    'Ruxshunos' -> ['Ruxshunos', 'Ruhshunos']
    """
    variants = set()
    cleaned_raw = raw_title.strip()
    variants.add(cleaned_raw)

    # x va h harflarini almashtirish varianti (sh va ch digraphlariga tegmasdan)
    if 'x' in cleaned_raw.lower() or 'h' in cleaned_raw.lower():
        v_h = re.sub(r'(?<![scSC])[xX]', lambda m: 'H' if m.group(0).isupper() else 'h', cleaned_raw)
        v_x = re.sub(r'(?<![scSC])[hH]', lambda m: 'X' if m.group(0).isupper() else 'x', cleaned_raw)
        variants.add(v_h)
        variants.add(v_x)

    try:
        from scraper.title_cleaner import clean_scraped_title
        smart_clean = clean_scraped_title(raw_title)
        if smart_clean.get("title"):
            variants.add(smart_clean["title"])
            if 'x' in smart_clean["title"].lower() or 'h' in smart_clean["title"].lower():
                variants.add(smart_clean["title"].replace('x', 'h').replace('X', 'H'))
                variants.add(smart_clean["title"].replace('h', 'x').replace('H', 'X'))
        for v in smart_clean.get("variants", []):
            if v and len(v) >= 2:
                variants.add(v)
    except Exception:
        pass
    
    # Qavs ichidagi nomni ajratib olish (masalan, original nom)
    bracket_match = re.findall(r'\((.*?)\)', cleaned_raw)
    for b in bracket_match:
        b_clean = b.strip()
        # Agar qism/mavsum ko'rsatkichi bo'lmasa
        if not re.search(r'\b(?:\d+[\s\-_]*(?:qism|seriya|mavsum))\b', b_clean, re.I):
            variants.add(b_clean)
            
    # Qavssiz qism
    without_brackets = re.sub(r'\(.*?\)', ' ', cleaned_raw).strip()
    if without_brackets:
        variants.add(without_brackets)
        
    # / yoki | bo'yicha bo'lish
    # / yoki | bo'yicha bo'lish
    for part in re.split(r'[/|]', cleaned_raw):
        part_clean = part.strip()
        if part_clean and len(part_clean) >= 2:
            variants.add(part_clean)

    return [v for v in variants if len(v) >= 2]


def extract_part_number(title: Optional[str]) -> Optional[int]:
    """
    5e: Filmlardagi qism raqamini aniqlaydi — FAQAT aniq sequel belgilari bilan:
    - "2-qism", "part 2", "2-film", "film 2", "chast 2"
    - Rim raqamlari ("II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X")
    - So'z bilan yozilgan tartib raqami + qism/film ("ikkinchi qism", "uchinchi film")
    "13-hudud", "7 hayot" kabi oddiy raqamli nomlar sequel EMAS (None qaytaradi).
    """
    if not title:
        return None
    t = str(title).lower().strip()

    # 0. So'z bilan yozilgan qism/tartib raqamlari (faqat qism/fasl/part/chast/film bilan)
    word_ordinals = {
        'birinchi': 1, 'ikkinchi': 2, 'uchinchi': 3, 'to\'rtinchi': 4, 'tortinchi': 4,
        'beshinchi': 5, 'oltinchi': 6, 'yettinchi': 7, 'sakkizinchi': 8, 'to\'qqizinchi': 9, 'toqqizinchi': 9,
        'o\'ninchi': 10, 'oninchi': 10
    }
    for w, num in word_ordinals.items():
        if re.search(rf'\b{w}\s*(?:qism|fasl|part|chast|film|kino)\b', t):
            return num

    # 1. '2-qism', '3 qism', 'qism 4', 'part 2', 'chast 3', '2-film', 'film 2'
    m_part = re.search(r'\b(?:qism|part|chast|film)\s*[-_]?\s*(\d+)\b', t)
    if m_part:
        return int(m_part.group(1))
    m_part2 = re.search(r'\b(\d+)\s*[-_]?\s*(?:qism|part|chast|film)\b', t)
    if m_part2:
        return int(m_part2.group(1))

    # 2. Rim raqamlari (X, IX, VIII, VII, VI, V, IV, III, II)
    roman_map = {'x': 10, 'ix': 9, 'viii': 8, 'vii': 7, 'vi': 6, 'v': 5, 'iv': 4, 'iii': 3, 'ii': 2}
    for rom, val in sorted(roman_map.items(), key=lambda x: -len(x[0])):
        if re.search(rf'(?:\b|\s|_|-){rom}(?:\b|\s|_|-|$|[^\w])', t):
            return val
    # 'I' rim raqami faqat aniq qism kontekstida
    if re.search(r'\b(?:part|qism|chast|film)\s*[-_]?\s*i\b', t) or re.search(r'\b1-(?:qism|film)\b', t):
        return 1

    return None


@dataclass
class DuplicateCheckResult:
    is_duplicate: bool
    match_type: str = "none"  # "exact_slug", "title_variant", "original_title", "token_overlap", "none"
    matched_id: Optional[int] = None
    matched_title: Optional[str] = None
    matched_year: Optional[int] = None
    matched_type: Optional[str] = None  # "movie" or "series"
    matched_code: Optional[str] = None
    reason: str = ""
    is_incomplete: bool = False


class DuplicateChecker:
    """
    PostgreSQL bazasiga ulanib filmlar va seriallar dublikatini tekshiruvchi sinf.
    Operativ xotirada tezkor kesh tutadi va bir necha bosqichli aniq filtrlashni amalga oshiradi.
    """
    def __init__(self, db_url: str = DATABASE_URL, cache_ttl: int = 300):
        self.raw_db_url = db_url
        self.db_url = db_url.replace("postgresql+asyncpg://", "postgresql://") if db_url else ""
        self.cache_ttl = cache_ttl
        self._last_cache_time = 0.0
        
        # Keshlangan ma'lumotlar
        self._movies: List[Dict[str, Any]] = []
        self._series: List[Dict[str, Any]] = []
        self._blacklist: List[Dict[str, Any]] = []
        
        # Tezkor qidiruv xaritalari (slug -> item)
        self._movie_slug_map: Dict[str, Dict[str, Any]] = {}
        self._series_slug_map: Dict[str, Dict[str, Any]] = {}

    async def get_connection(self) -> Optional[asyncpg.Connection]:
        if not self.db_url or not (self.db_url.startswith("postgresql://") or self.db_url.startswith("postgres://")):
            logger.warning("[DUPLICATE_CHECKER] DATABASE_URL sozlanmagan yoki PostgreSQL emas!")
            return None
        for attempt in range(3):
            try:
                return await asyncpg.connect(self.db_url, timeout=45.0, command_timeout=60.0)
            except Exception as e:
                if attempt < 2:
                    logger.warning(f"[DUPLICATE_CHECKER] Bazaga ulanishda xatolik ({attempt+1}/3): {e}. Qayta urinilmoqda...")
                    await asyncio.sleep(1.0 * (attempt + 1))
                else:
                    logger.error(f"[DUPLICATE_CHECKER] Bazaga ulanishda xatolik: {e}")
                    return None

    async def refresh_cache(self, force: bool = False):
        """
        Bazadagi mavjud barcha kino va seriallar ro'yxatini xotiraga yuklaydi.
        """
        now = time.time()
        if not force and (now - self._last_cache_time < self.cache_ttl) and self._movies:
            return  # Kesh hali yangi

        conn = await self.get_connection()
        if not conn:
            return

        try:
            try:
                raw_bl = await conn.fetch("SELECT id, title, url, reason FROM blacklist")
                self._blacklist = [dict(b) for b in raw_bl]
            except Exception as bl_err:
                logger.warning(f"[DUPLICATE_CHECKER] Blacklist o'qishda xato: {bl_err}")
                self._blacklist = []

            raw_movies = await conn.fetch(
                """
                SELECT m.id, m.title, m.original_title, m.release_year, m.code, m.tmdb_id 
                FROM movies m
                """
            )
            raw_series = await conn.fetch(
                """
                SELECT s.id, s.title, s.release_year, s.tmdb_id, s.status,
                       COALESCE(ep_stats.ep_count, 0) AS episode_count,
                       COALESCE(ep_stats.trans_count, 0) AS translation_count
                FROM series s
                LEFT JOIN (
                    SELECT sn.series_id,
                           COUNT(e.id) AS ep_count,
                           COUNT(et.id) AS trans_count
                    FROM seasons sn
                    JOIN episodes e ON e.season_id = sn.id
                    LEFT JOIN episode_translations et ON et.episode_id = e.id 
                         AND (et.storage_channel_message_id IS NOT NULL OR et.telegram_file_id IS NOT NULL)
                    GROUP BY sn.series_id
                ) ep_stats ON ep_stats.series_id = s.id
                """
            )

            self._movies = []
            self._movie_slug_map = {}
            for m in raw_movies:
                m_dict = dict(m)
                m_dict["type"] = "movie"
                m_dict["is_incomplete"] = False
                slug = to_slug(m_dict["title"])
                stem_slug = to_stem_slug(m_dict["title"])
                m_dict["slug"] = slug
                m_dict["stem_slug"] = stem_slug
                v_slugs = set()
                for v in extract_title_variants(m_dict["title"]):
                    s1 = to_slug(v)
                    if s1:
                        v_slugs.add(s1)
                    s2 = to_stem_slug(v)
                    if s2:
                        v_slugs.add(s2)
                m_dict["variants_slugs"] = list(v_slugs)
                if m_dict.get("original_title"):
                    m_dict["orig_slug"] = to_slug(m_dict["original_title"])
                
                self._movies.append(m_dict)
                if slug:
                    self._movie_slug_map[slug] = m_dict
                if stem_slug and stem_slug not in self._movie_slug_map:
                    self._movie_slug_map[stem_slug] = m_dict

            self._series = []
            self._series_slug_map = {}
            for s in raw_series:
                s_dict = dict(s)
                s_dict["type"] = "series"
                s_dict["is_incomplete"] = (s_dict.get("episode_count", 0) == 0 or s_dict.get("translation_count", 0) == 0)
                slug = to_slug(s_dict["title"])
                stem_slug = to_stem_slug(s_dict["title"])
                s_dict["slug"] = slug
                s_dict["stem_slug"] = stem_slug
                v_slugs = set()
                for v in extract_title_variants(s_dict["title"]):
                    s1 = to_slug(v)
                    if s1:
                        v_slugs.add(s1)
                    s2 = to_stem_slug(v)
                    if s2:
                        v_slugs.add(s2)
                s_dict["variants_slugs"] = list(v_slugs)
                
                self._series.append(s_dict)
                if slug:
                    self._series_slug_map[slug] = s_dict
                if stem_slug and stem_slug not in self._series_slug_map:
                    self._series_slug_map[stem_slug] = s_dict

            self._last_cache_time = now
            logger.info(
                f"[DUPLICATE_CHECKER] Kesh yangilandi: {len(self._movies)} filmlar, {len(self._series)} seriallar."
            )
        except Exception as e:
            logger.error(f"[DUPLICATE_CHECKER] Keshni yuklashda xatolik: {e}")
        finally:
            await conn.close()

    def _make_result(self, item: Dict[str, Any], match_type: str, reason: str, candidate_ep_count: Optional[int] = None) -> DuplicateCheckResult:
        is_incomplete = bool(item.get("is_incomplete", False))
        if item.get("type") == "series":
            db_eps = item.get("episode_count", 0)
            if db_eps == 0 or item.get("translation_count", 0) == 0:
                is_incomplete = True
            elif candidate_ep_count and db_eps < candidate_ep_count:
                is_incomplete = True
            elif not candidate_ep_count and (item.get("status") in ("ongoing", "returning series") or db_eps <= 3):
                is_incomplete = True
        return DuplicateCheckResult(
            is_duplicate=not is_incomplete,
            match_type=match_type,
            matched_id=item["id"],
            matched_title=item["title"],
            matched_year=item.get("release_year"),
            matched_type=item["type"],
            matched_code=item.get("code"),
            reason=f"Serial bazada mavjud ammo qismlari to'liq emas ({item.get('episode_count', 0)}/{candidate_ep_count or '?'}) (ID: {item['id']})" if is_incomplete else reason,
            is_incomplete=is_incomplete
        )

    async def check(
        self,
        title: str,
        year: Optional[int] = None,
        original_title: Optional[str] = None,
        media_type: Optional[str] = None,
        tmdb_id: Optional[int] = None,
        episodes_count: Optional[int] = None,
        **kwargs
    ) -> DuplicateCheckResult:
        """
        Berilgan kino yoki serial bazada mavjudligini tekshiradi.
        """
        await self.refresh_cache()

        if not self._movies and not self._series:
            # Agar kesh bo'sh bo'lsa (masalan baza ulanmagan bo'lsa)
            return DuplicateCheckResult(is_duplicate=False)

        candidate_variants = extract_title_variants(title)
        c_slugs = set()
        for v in candidate_variants:
            s1 = to_slug(v)
            if s1:
                c_slugs.add(s1)
            s2 = to_stem_slug(v)
            if s2:
                c_slugs.add(s2)
        c_stem = to_stem_slug(title)
        if c_stem:
            c_slugs.add(c_stem)
        candidate_slugs = list(c_slugs)
        cand_orig_slug = to_slug(original_title) if original_title else ""

        # Qaysi ro'yxatlarni tekshiramiz? media_type berilgan bo'lsa, qat'iy o'z turi bo'yicha tekshiriladi
        is_candidate_series = (
            media_type in ("series", "serial", "tv")
            or (episodes_count is not None and episodes_count > 1)
            or bool(re.search(r"\b(s\d+|fasl|mavsum|sezon|series)\b", title, re.IGNORECASE))
        )
        db_items: List[Dict[str, Any]] = []
        if media_type == "movie" and not is_candidate_series:
            db_items = self._movies
        elif is_candidate_series:
            db_items = self._series
        elif media_type == "series":
            db_items = self._series
        else:
            db_items = self._movies + self._series

        cand_part = extract_part_number(title)

        # ── 00. Qora ro'yxat (Blacklist) tekshiruvi ──
        url = kwargs.get("url") or ""
        cand_slug = to_slug(title)
        cand_lower = title.lower().strip()
        for b in (self._blacklist or []):
            b_title = b.get("title")
            b_url = b.get("url")
            if b_title:
                b_slug = to_slug(b_title)
                b_t_lower = b_title.lower().strip()
                if (b_slug and b_slug == cand_slug) or (b_t_lower and (b_t_lower == cand_lower or b_t_lower in cand_lower or cand_lower in b_t_lower)):
                    return DuplicateCheckResult(
                        is_duplicate=True,
                        match_type="blacklist",
                        reason=f"Qora ro'yxatda (Sabab: {b.get('reason') or 'Taqiqlangan'})"
                    )
            if b_url and url:
                b_u_clean = b_url.strip().lower()
                u_clean = url.strip().lower()
                if b_u_clean == u_clean:
                    return DuplicateCheckResult(
                        is_duplicate=True,
                        match_type="blacklist",
                        reason="Qora ro'yxatda (URL taqiqlangan)"
                    )
                if b_u_clean.isdigit() or re.match(r'^[a-z0-9_]+:\d+$', b_u_clean):
                    raw_bid = b_u_clean.split(":")[-1]
                    if re.search(rf'(?:^|/|=){re.escape(raw_bid)}(?:-|\.html|/|$|\?|\&)', u_clean):
                        return DuplicateCheckResult(
                            is_duplicate=True,
                            match_type="blacklist",
                            reason="Qora ro'yxatda (URL ID taqiqlangan)"
                        )
                elif len(b_u_clean) > 6 and b_u_clean in u_clean:
                    return DuplicateCheckResult(
                        is_duplicate=True,
                        match_type="blacklist",
                        reason="Qora ro'yxatda (URL taqiqlangan)"
                    )

        # ── 0. TMDb ID bo'yicha tekshirish (100% aniq moslik) ──
        if tmdb_id:
            try:
                target_tmdb = int(tmdb_id)
                for item in db_items:
                    db_tmdb = item.get("tmdb_id")
                    if db_tmdb and int(db_tmdb) == target_tmdb:
                        return self._make_result(
                            item=item,
                            match_type="tmdb_id",
                            reason=f"TMDb ID to'liq mos keldi (ID: {tmdb_id})",
                            candidate_ep_count=episodes_count
                        )
            except (ValueError, TypeError):
                pass

        # ── 1. To'g'ridan-to'g'ri Slug bo'yicha tekshirish (Variantlar va Stem bilan) ──
        for cand_slug in candidate_slugs:
            for item in db_items:
                db_part = extract_part_number(item.get("title"))
                # Qism raqamlari bo'yicha qat'iy himoya:
                if cand_part is not None and db_part is not None and cand_part != db_part:
                    continue
                if cand_part is not None and cand_part > 1 and (db_part is None or db_part == 1):
                    continue
                if db_part is not None and db_part > 1 and (cand_part is None or cand_part == 1):
                    continue

                # Agar itemning asosiy slugi, stem slugi yoki variantlaridan biriga to'liq teng bo'lsa
                is_slug_match = (
                    cand_slug == item.get("slug") or
                    cand_slug == item.get("stem_slug") or
                    cand_slug in item.get("variants_slugs", [])
                )

                if is_slug_match:
                    # Yil tekshiruvi:
                    db_year = item.get("release_year")
                    is_series = (item.get("type") == "series" or media_type == "series")
                    if not is_series and year and db_year:
                        # Yillari 1 yildan ko'p farq qilsa, turli xil film (masalan 1972 vs 1974)
                        if abs(year - db_year) > 1:
                            continue
                    
                    return self._make_result(
                        item=item,
                        match_type="exact_slug",
                        reason=f"Nomi to'liq mos keldi ('{item['title']}', Yili: {db_year})",
                        candidate_ep_count=episodes_count
                    )

        # ── 2. Original title (Inglizcha/Ruscha nomi) bo'yicha tekshirish ──
        if cand_orig_slug:
            for item in db_items:
                db_part = extract_part_number(item.get("title"))
                if cand_part is not None and db_part is not None and cand_part != db_part:
                    continue
                if cand_part is not None and cand_part > 1 and (db_part is None or db_part == 1):
                    continue
                if db_part is not None and db_part > 1 and (cand_part is None or cand_part == 1):
                    continue

                db_orig_slug = item.get("orig_slug")
                if db_orig_slug and cand_orig_slug == db_orig_slug:
                    db_year = item.get("release_year")
                    is_series = (item.get("type") == "series" or media_type == "series")
                    if not is_series and year and db_year and abs(year - db_year) > 1:
                        continue
                    return self._make_result(
                        item=item,
                        match_type="original_title",
                        reason=f"Original nomi mos keldi ('{item.get('original_title')}')",
                        candidate_ep_count=episodes_count
                    )

        # ── 3. So'zlar to'plami (Stemmed Token Overlap) bo'yicha tekshirish ──
        cand_norm = normalize_uzbek_text(title)
        cand_words = set(uzbek_stem_word(w) for w in cand_norm.split() if len(w) > 2)

        if len(cand_words) >= 2:
            for item in db_items:
                db_part = extract_part_number(item.get("title"))
                if cand_part is not None and db_part is not None and cand_part != db_part:
                    continue
                if cand_part is not None and cand_part > 1 and (db_part is None or db_part == 1):
                    continue
                if db_part is not None and db_part > 1 and (cand_part is None or cand_part == 1):
                    continue

                db_norm = normalize_uzbek_text(item["title"])
                db_words = set(uzbek_stem_word(w) for w in db_norm.split() if len(w) > 2)
                if not db_words:
                    continue

                intersection = cand_words.intersection(db_words)
                overlap_ratio = len(intersection) / max(len(cand_words), len(db_words))

                # Kamida 75% moslik (yoki 2 ta so'zdan iborat bo'lsa 100% moslik)
                min_ratio = 1.0 if len(cand_words) == 2 else 0.75
                if overlap_ratio >= min_ratio:
                    db_year = item.get("release_year")
                    is_series = (item.get("type") == "series" or media_type == "series")
                    if not is_series:
                        if not year or not db_year:
                            # 5e: Year yo'q bo'lsa fuzzy match o'tkazib yuborilmasin: yil'siz token-overlap bo'lsa needs_review ("possible_duplicate")
                            return DuplicateCheckResult(
                                is_duplicate=False,
                                match_type="possible_duplicate",
                                matched_id=item["id"],
                                matched_title=item["title"],
                                matched_year=db_year,
                                matched_type=item["type"],
                                matched_code=item.get("code"),
                                reason="possible_duplicate",
                            )
                        if abs(year - db_year) > 1:
                            continue
                    return self._make_result(
                        item=item,
                        match_type="token_overlap",
                        reason=f"Nomi o'xshash ({int(overlap_ratio * 100)}% mos keldi: '{item['title']}')",
                        candidate_ep_count=episodes_count
                    )

        # ── 4. Containment / Prefix match (Aralash tilli sarlavhalar uchun) ──
        for item in db_items:
            item_slug = item.get("slug")
            if not item_slug or len(item_slug) < 3:
                continue

            db_part = extract_part_number(item.get("title"))
            if cand_part is not None and db_part is not None and cand_part != db_part:
                continue
            if cand_part is not None and cand_part > 1 and (db_part is None or db_part == 1):
                continue
            if db_part is not None and db_part > 1 and (cand_part is None or cand_part == 1):
                continue

            for cand_slug in candidate_slugs:
                if not cand_slug:
                    continue

                # Oxirgi raqamlar mos kelmasa (masalan 1 vs 2 yoki 2 vs bo'sh)
                cand_trailing_digit = re.search(r'\d+$', cand_slug)
                item_trailing_digit = re.search(r'\d+$', item_slug)
                if cand_trailing_digit or item_trailing_digit:
                    c_d = cand_trailing_digit.group(0) if cand_trailing_digit else ""
                    i_d = item_trailing_digit.group(0) if item_trailing_digit else ""
                    if c_d != i_d:
                        continue

                is_match = False
                if cand_slug == item_slug:
                    is_match = True
                elif cand_slug.startswith(item_slug) and (len(cand_slug) - len(item_slug) <= 3) and not cand_slug[len(item_slug):].isdigit():
                    is_match = True
                elif item_slug.startswith(cand_slug) and (len(item_slug) - len(cand_slug) <= 3) and not item_slug[len(cand_slug):].isdigit():
                    is_match = True

                if is_match:
                    db_year = item.get("release_year")
                    is_series = (item.get("type") == "series" or media_type == "series")
                    if not is_series:
                        if not year or not db_year:
                            return DuplicateCheckResult(
                                is_duplicate=False,
                                match_type="possible_duplicate",
                                matched_id=item["id"],
                                matched_title=item["title"],
                                matched_year=db_year,
                                matched_type=item["type"],
                                matched_code=item.get("code"),
                                reason="possible_duplicate",
                            )
                        if abs(year - db_year) > 1:
                            continue
                    return self._make_result(
                        item=item,
                        match_type="prefix_match",
                        reason=f"Nomi mos keldi ('{item['title']}', Yili: {db_year})",
                        candidate_ep_count=episodes_count
                    )

        return DuplicateCheckResult(is_duplicate=False)

    def record_added(
        self,
        item_id: int,
        title: str,
        original_title: Optional[str] = None,
        year: Optional[int] = None,
        media_type: str = "movie",
        code: Optional[str] = None,
        tmdb_id: Optional[int] = None,
        url: Optional[str] = None,
        episode_count: int = 1,
        translation_count: int = 1,
    ) -> None:
        """
        5f: Batch ichida yangi yozilgan item darhol xotiradagi dedup keshiga qo'shiladi
        (cache TTL tugashini kutmasdan).
        """
        m_type = "series" if media_type in ("series", "dorama") else "movie"
        slug = to_slug(title)
        stem_slug = to_stem_slug(title)
        v_slugs = set()
        for v in extract_title_variants(title):
            s1 = to_slug(v)
            if s1:
                v_slugs.add(s1)
            s2 = to_stem_slug(v)
            if s2:
                v_slugs.add(s2)

        entry: Dict[str, Any] = {
            "id": item_id,
            "title": title,
            "original_title": original_title,
            "release_year": year,
            "code": code,
            "tmdb_id": tmdb_id,
            "url": url,
            "type": m_type,
            "is_incomplete": False,
            "slug": slug,
            "stem_slug": stem_slug,
            "variants_slugs": list(v_slugs),
            "episode_count": episode_count,
            "translation_count": translation_count,
        }
        if original_title:
            entry["orig_slug"] = to_slug(original_title)

        if m_type == "series":
            self._series.append(entry)
            if slug:
                self._series_slug_map[slug] = entry
            if stem_slug and stem_slug not in self._series_slug_map:
                self._series_slug_map[stem_slug] = entry
        else:
            self._movies.append(entry)
            if slug:
                self._movie_slug_map[slug] = entry
            if stem_slug and stem_slug not in self._movie_slug_map:
                self._movie_slug_map[stem_slug] = entry
        if self._last_cache_time == 0.0:
            self._last_cache_time = time.time()

    async def check_series_episode_exists(
        self,
        series_id: int,
        season_number: int,
        episode_number: int
    ) -> bool:
        """
        Bazada ushbu serialning mavsumi va qismi allaqachon mavjudligini tekshiradi.
        """
        conn = await self.get_connection()
        if not conn:
            return False

        try:
            query = """
                SELECT e.id
                FROM episodes e
                JOIN seasons s ON s.id = e.season_id
                WHERE s.series_id = $1 AND s.season_number = $2 AND e.episode_number = $3
                LIMIT 1
            """
            row = await conn.fetchrow(query, series_id, season_number, episode_number)
            return row is not None
        except Exception as e:
            logger.error(f"[DUPLICATE_CHECKER] Qismni tekshirishda xatolik: {e}")
            return False
        finally:
            await conn.close()
