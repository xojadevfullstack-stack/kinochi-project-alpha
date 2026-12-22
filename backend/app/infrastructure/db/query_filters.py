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


def build_multilingual_title_conditions(model: Any, query_text: str) -> list[Any]:
    """Build ILIKE conditions across title, original_title, title_ru, title_en, and search_aliases."""
    clean_q = str(query_text or "").strip()
    if not clean_q:
        return []
    words = [w for w in re.split(r"[\s\-_:]+", clean_q) if w]
    word_wildcard = f"%{'%'.join(words)}%" if words else f"%{clean_q}%"
    patterns = [f"%{clean_q}%"]
    if word_wildcard != patterns[0]:
        patterns.append(word_wildcard)

    stripped_q = re.sub(r"['ʻ’`´\u02bb\u02bc]", "", clean_q)
    stripped_words = [w for w in re.split(r"[\s\-_:]+", stripped_q) if w]
    stripped_patterns = [f"%{stripped_q}%"]
    if stripped_words:
        sw = f"%{'%'.join(stripped_words)}%"
        if sw not in stripped_patterns:
            stripped_patterns.append(sw)

    conditions: list[Any] = []
    for attr in ("title", "original_title", "title_ru", "title_en", "search_aliases"):
        col = getattr(model, attr, None)
        if col is not None:
            for pat in patterns:
                conditions.append(col.ilike(pat))
            norm_col = func.replace(
                func.replace(func.replace(func.replace(col, "'", ""), "ʻ", ""), "’", ""),
                "`",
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
    """Return SQLAlchemy ORDER BY clauses defaulting to newest release_year first."""
    sort_key = (sort or "").strip().lower()
    updated_col = func.coalesce(model.updated_at, model.created_at) if hasattr(model, "updated_at") else model.created_at
    year_expr = func.coalesce(func.nullif(model.release_year, 0), 0)
    if sort_key == "rating":
        return (model.imdb_rating.desc().nullslast(), year_expr.desc(), model.id.desc())
    if sort_key == "latest":
        return (updated_col.desc().nullslast(), model.id.desc())
    if sort_key in ("popular", "views"):
        return (model.view_count.desc().nullslast(), model.id.desc())
    if sort_key == "az":
        return (model.title.asc(), model.id.asc())
    return (year_expr.desc(), updated_col.desc().nullslast(), model.id.desc())
