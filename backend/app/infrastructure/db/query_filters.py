"""Markazlashtirilgan SQL filtrlash yordamchilari (A3)."""
import re
from typing import Any
from sqlalchemy import Select, and_, func, or_, select
from app.infrastructure.db.models.category import CategoryModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.page import PageModel
from app.infrastructure.db.models.series import SeriesModel, SeasonModel, EpisodeModel


UZ_GENRE_ALIASES: dict[str, tuple[str, ...]] = {
    "action": ("Jangari",),
    "comedy": ("Komediya",),
    "drama": ("Drama",),
    "horror": ("Qo'rqinchli", "Dahshatli"),
    "sci-fi": ("Fantastika", "Ilmiy fantastika", "Science Fiction"),
    "scifi": ("Fantastika", "Ilmiy fantastika", "Science Fiction"),
    "fantasy": ("Fentezi", "Fantastika"),
    "animation": ("Animatsiya", "Multfilm"),
    "anime": ("Anime",),
    "adventure": ("Sarguzasht",),
    "thriller": ("Triller",),
    "crime": ("Jinoyat", "Kriminal"),
    "documentary": ("Hujjatli",),
    "romance": ("Melodrama", "Romantika"),
    "family": ("Oilaviy",),
    "mystery": ("Detektiv", "Sirli"),
    "detective": ("Detektiv", "Sirli"),
    "history": ("Tarixiy",),
    "war": ("Harbiy", "Urush"),
    "military": ("Harbiy", "Urush"),
    "music": ("Musiqa", "Musiqiy"),
    "western": ("Vestern",),
}


def build_genre_conditions(model: Any, genre: str) -> list[Any]:
    """Build genre SQL filters matching category name/slug and model.genres for UI genre IDs."""
    clean_g = (genre or "").strip()
    if not clean_g:
        return []
    terms = [clean_g]
    for alias in UZ_GENRE_ALIASES.get(clean_g.lower(), ()):
        if alias not in terms:
            terms.append(alias)
    conds: list[Any] = []
    has_genres_col = hasattr(model, "genres")
    for term in terms:
        pat = f"%{term}%"
        conds.extend(
            [
                model.categories.any(CategoryModel.name.ilike(pat)),
                model.categories.any(CategoryModel.slug.ilike(pat)),
            ]
        )
        if has_genres_col:
            conds.append(model.genres.ilike(pat))
    return conds


def anime_condition(model: Any):
    """Condition matching anime items by page (id=1), category (id=2), genre, or title."""
    clauses = [
        model.pages.any(or_(PageModel.id == 1, func.lower(PageModel.slug).contains("anime"))),
        model.categories.any(
            or_(
                CategoryModel.id == 2,
                func.lower(CategoryModel.name).contains("anime"),
                func.lower(CategoryModel.slug).contains("anime"),
            )
        ),
        model.title.ilike("%anime%"),
    ]
    if hasattr(model, "genres"):
        clauses.append(and_(model.genres.isnot(None), model.genres.ilike("%anime%")))
    return or_(*clauses)


def non_anime_condition(model: Any):
    """Condition excluding anime items cleanly with NULL-safe text checks."""
    clauses = [
        ~model.pages.any(or_(PageModel.id == 1, func.lower(PageModel.slug).contains("anime"))),
        ~model.categories.any(
            or_(
                CategoryModel.id == 2,
                func.lower(CategoryModel.name).contains("anime"),
                func.lower(CategoryModel.slug).contains("anime"),
            )
        ),
        or_(model.title.is_(None), ~model.title.ilike("%anime%")),
    ]
    if hasattr(model, "genres"):
        clauses.append(or_(model.genres.is_(None), ~model.genres.ilike("%anime%")))
    return and_(*clauses)


def exclude_anime_media(stmt: Select[Any], model: Any) -> Select[Any]:
    """Exclude anime items from SQL statements for movies and series."""
    return stmt.where(non_anime_condition(model))


ADULT_KEYWORDS = ("18+", "18-plus", "kattalar", "adult", "erotika", "erotik", "ecchi", "hentai")


def non_adult_condition(model: Any):
    """18+ flag, kategoriya yoki janrga ega bo'lmagan xavfsiz media sharti."""
    cat_adult_filters = []
    for kw in ADULT_KEYWORDS:
        cat_adult_filters.append(func.lower(CategoryModel.name).contains(kw))
        cat_adult_filters.append(func.lower(CategoryModel.slug).contains(kw))

    clauses = [
        model.is_18_plus.is_(False),
        ~model.categories.any(or_(*cat_adult_filters)),
    ]
    if hasattr(model, "genres"):
        clauses.append(
            or_(
                model.genres.is_(None),
                and_(*(~func.lower(model.genres).contains(kw) for kw in ADULT_KEYWORDS)),
            )
        )
    return and_(*clauses)


def exclude_adult_media(stmt: Select[Any], model: Any) -> Select[Any]:
    """18+ mediayani SQL darajasida chiqarib tashlaydi."""
    return stmt.where(non_adult_condition(model))


_CYR_TO_LAT_SEARCH: dict[str, str] = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "j",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "x", "ц": "s",
    "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "", "ы": "i", "ь": "", "э": "e", "ю": "yu",
    "я": "ya", "ў": "o'", "қ": "q", "ғ": "g'", "ҳ": "h",
}
_LAT_TO_CYR_PAIRS: tuple[tuple[str, str], ...] = (
    ("sh", "ш"), ("ch", "ч"), ("yo", "ё"), ("yu", "ю"), ("ya", "я"), ("ts", "ц"),
    ("a", "а"), ("b", "б"), ("v", "в"), ("g", "г"), ("d", "д"), ("e", "е"),
    ("j", "ж"), ("z", "з"), ("i", "и"), ("y", "й"), ("k", "к"), ("l", "л"),
    ("m", "м"), ("n", "н"), ("o", "о"), ("p", "п"), ("r", "р"), ("s", "с"),
    ("t", "т"), ("u", "у"), ("f", "ф"), ("x", "х"), ("h", "х"), ("q", "к"),
)


def _translit_search_variants(text: str) -> list[str]:
    """Generate Cyrillic<->Latin phonetic variants for cross-script DB search."""
    if not text:
        return []
    preserve_cap = text[0].isupper()
    low = text.lower()
    if any("\u0400" <= ch <= "\u04FF" for ch in low):
        lat = "".join(_CYR_TO_LAT_SEARCH.get(ch, ch) for ch in low)
        if lat == low:
            return []
        return [lat[0].upper() + lat[1:] if preserve_cap else lat]
    if re.search(r"[a-z]", low):
        cyr = low
        for lat_tok, cyr_tok in _LAT_TO_CYR_PAIRS:
            cyr = cyr.replace(lat_tok, cyr_tok)
        if cyr == low:
            return []
        return [cyr[0].upper() + cyr[1:] if preserve_cap else cyr]
    return []


_KNOWN_SEARCH_GENRES: frozenset[str] = frozenset(
    {k.lower() for k in UZ_GENRE_ALIASES}
    | {v.lower() for vals in UZ_GENRE_ALIASES.values() for v in vals}
    | {"dorama", "doramalar", "serial", "kino", "multfilm", "anime", "kriminal", "komediya", "jangari", "fantastika"}
)


def build_genre_search_conditions(model: Any, query_text: str) -> list[Any]:
    """Match category/genre columns when the search query is a known genre/category keyword."""
    clean_q = str(query_text or "").strip().lower()
    if clean_q not in _KNOWN_SEARCH_GENRES:
        return []
    return build_genre_conditions(model, clean_q)


def build_multilingual_title_conditions(model: Any, query_text: str) -> list[Any]:
    """Build compact ILIKE conditions across title, original_title, title_ru, title_en, and search_aliases."""
    clean_q = re.sub(r"\s+", " ", str(query_text or "").strip())
    if not clean_q:
        return []
    query_variants = [clean_q]
    for tv in _translit_search_variants(clean_q):
        if tv.lower() not in {v.lower() for v in query_variants}:
            query_variants.append(tv)

    # %word1%word2% is a strict superset of %word1 word2% for OR-ed ILIKE clauses.
    patterns: list[str] = []
    stripped_patterns: list[str] = []
    for idx, qv in enumerate(query_variants):
        words = [w for w in re.split(r"[\s\-_:]+", qv) if w]
        pat = f"%{'%'.join(words)}%" if words else f"%{qv}%"
        if pat not in patterns:
            patterns.append(pat)

        stripped_q = re.sub(r"['ʻ’`´\u2018\u02bb\u02bc]", "", qv)
        stripped_words = [w for w in re.split(r"[\s\-_:]+", stripped_q) if w]
        spat = f"%{'%'.join(stripped_words)}%" if stripped_words else f"%{stripped_q}%"
        # Keep apostrophe-stripped column scan for primary query, or translit variants that introduced apostrophes.
        if (idx == 0 or spat != pat) and spat not in stripped_patterns:
            stripped_patterns.append(spat)

    conditions: list[Any] = []
    for attr in ("title", "original_title", "title_ru", "title_en", "search_aliases"):
        col = getattr(model, attr, None)
        if col is not None:
            for pat in patterns:
                conditions.append(col.ilike(pat))
            if stripped_patterns:
                norm_col = func.replace(
                    func.replace(
                        func.replace(
                            func.replace(
                                func.replace(
                                    func.replace(func.replace(col, "'", ""), "ʻ", ""),
                                    "’",
                                    "",
                                ),
                                "`",
                                "",
                            ),
                            "\u2018",
                            "",
                        ),
                        "\u02bc",
                        "",
                    ),
                    "´",
                    "",
                )
                for pat in stripped_patterns:
                    conditions.append(norm_col.ilike(pat))
    return conditions


def published_only(stmt: Select[Any], model: Any = None) -> Select[Any]:
    """
    Ommaviy o'qish yo'llari uchun faqat 'published' holatdagi media va ularning
    bog'liq qismlarini (seasons, episodes) filtrlaydi.
    
    Qoidalar:
    - MovieModel: MovieModel.publish_status == 'published'
    - SeriesModel: SeriesModel.publish_status == 'published'
    - SeasonModel: tegishli ota SeriesModel.publish_status == 'published'
    - EpisodeModel: tegishli ota SeriesModel.publish_status == 'published'
    """
    if model is MovieModel:
        return stmt.where(MovieModel.publish_status == "published")
    elif model is SeriesModel:
        return stmt.where(SeriesModel.publish_status == "published")
    elif model is SeasonModel:
        return stmt.join(SeriesModel, SeasonModel.series_id == SeriesModel.id).where(
            SeriesModel.publish_status == "published"
        )
    elif model is EpisodeModel:
        return (
            stmt.join(SeasonModel, EpisodeModel.season_id == SeasonModel.id)
            .join(SeriesModel, SeasonModel.series_id == SeriesModel.id)
            .where(SeriesModel.publish_status == "published")
        )
    elif model is not None and hasattr(model, "publish_status"):
        return stmt.where(model.publish_status == "published")

    return stmt


CATALOG_MEDIA_TARGETS: dict[str, tuple[str, float]] = {
    "movie": ("Kinolar", 0.35),
    "series": ("Seriallar", 0.25),
    "dorama": ("Doramalar", 0.15),
    "multfilm": ("Multfilmlar", 0.15),
    "anime": ("Animelar", 0.10),
}
DORAMA_KEYWORDS: tuple[str, ...] = ("dorama", "korey", "xitoy")
MULTFILM_KEYWORDS: tuple[str, ...] = ("multfilm", "multik", "animatsi")


def _media_keyword_condition(model: Any, words: tuple[str, ...]) -> Any:
    clauses = []
    has_genres = hasattr(model, "genres")
    for kw in words:
        if has_genres:
            clauses.append(func.lower(func.coalesce(model.genres, "")).contains(kw))
        clauses.append(
            model.categories.any(
                or_(func.lower(CategoryModel.name).contains(kw), func.lower(CategoryModel.slug).contains(kw))
            )
        )
        if hasattr(model, "pages"):
            clauses.append(model.pages.any(func.lower(PageModel.slug).contains(kw)))
    return or_(*clauses)


async def count_published_media_breakdown(session: Any) -> dict[str, int]:
    """Count published catalog items across the 5 mutually exclusive media buckets."""
    m_pub = MovieModel.publish_status == "published"
    s_pub = SeriesModel.publish_status == "published"

    tot_m = int(await session.scalar(select(func.count(MovieModel.id)).where(m_pub)) or 0)
    ani_m = int(await session.scalar(select(func.count(MovieModel.id)).where(m_pub, anime_condition(MovieModel))) or 0)
    mul_m = int(
        await session.scalar(
            select(func.count(MovieModel.id)).where(m_pub, ~anime_condition(MovieModel), _media_keyword_condition(MovieModel, MULTFILM_KEYWORDS))
        )
        or 0
    )

    tot_s = int(await session.scalar(select(func.count(SeriesModel.id)).where(s_pub)) or 0)
    ani_s = int(await session.scalar(select(func.count(SeriesModel.id)).where(s_pub, anime_condition(SeriesModel))) or 0)
    dor_s = int(
        await session.scalar(
            select(func.count(SeriesModel.id)).where(s_pub, ~anime_condition(SeriesModel), _media_keyword_condition(SeriesModel, DORAMA_KEYWORDS))
        )
        or 0
    )
    mul_s = int(
        await session.scalar(
            select(func.count(SeriesModel.id)).where(
                s_pub,
                ~anime_condition(SeriesModel),
                ~_media_keyword_condition(SeriesModel, DORAMA_KEYWORDS),
                _media_keyword_condition(SeriesModel, MULTFILM_KEYWORDS),
            )
        )
        or 0
    )

    return {
        "movie": max(0, tot_m - ani_m - mul_m),
        "series": max(0, tot_s - ani_s - dor_s - mul_s),
        "dorama": dor_s,
        "multfilm": mul_m + mul_s,
        "anime": ani_m + ani_s,
    }


def build_media_breakdown(counts: dict[str, int]) -> list[dict[str, Any]]:
    """Build ordered UI breakdown rows with exact counts and share percentages."""
    total = sum(max(0, int(counts.get(k, 0) or 0)) for k in CATALOG_MEDIA_TARGETS)
    rows: list[dict[str, Any]] = []
    for key, (label, target_share) in CATALOG_MEDIA_TARGETS.items():
        cnt = max(0, int(counts.get(key, 0) or 0))
        share_pct = round((cnt / total) * 100.0, 1) if total > 0 else 0.0
        rows.append({
            "key": key,
            "label": label,
            "count": cnt,
            "share_pct": share_pct,
            "target_pct": round(target_share * 100.0, 1),
        })
    return rows


def build_catalog_order_by(model: Any, sort: str | None = None) -> tuple[Any, ...]:
    """Return SQLAlchemy ORDER BY clauses defaulting to newest release_year and release_date first."""
    sort_key = (sort or "").strip().lower()
    updated_col = func.coalesce(model.updated_at, model.created_at) if hasattr(model, "updated_at") else model.created_at
    year_expr = func.coalesce(func.nullif(model.release_year, 0), 0)
    date_expr = model.release_date.desc().nullslast() if hasattr(model, "release_date") else updated_col.desc().nullslast()
    if sort_key == "rating":
        return (model.imdb_rating.desc().nullslast(), year_expr.desc(), date_expr, model.id.desc())
    if sort_key == "latest":
        return (updated_col.desc().nullslast(), model.id.desc())
    if sort_key in ("popular", "views"):
        return (model.view_count.desc().nullslast(), model.id.desc())
    if sort_key == "az":
        return (model.title.asc(), model.id.asc())
    return (year_expr.desc(), date_expr, updated_col.desc().nullslast(), model.id.desc())
