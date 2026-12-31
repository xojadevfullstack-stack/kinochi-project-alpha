/**
 * Pure helpers enforcing strict separation between regular Kinolar/Seriallar
 * and Anime / dedicated section pages across website routes, filters, and pagination.
 */

const SECTION_ROUTE_MAP = {
  movie: "/movies",
  movies: "/movies",
  series: "/series",
  anime: "/anime",
  dorama: "/doramas",
  doramas: "/doramas",
  cartoon: "/cartoons",
  cartoons: "/cartoons",
  animation: "/cartoons",
};

const DEDICATED_BASE_PATHS = new Set([
  "/movies",
  "/series",
  "/anime",
  "/doramas",
  "/cartoons",
]);

const EXACT_SECTION_SLUGS = {
  kinolar: "/movies",
  kino: "/movies",
  movie: "/movies",
  movies: "/movies",
  seriallar: "/series",
  serial: "/series",
  series: "/series",
  anime: "/anime",
  animelar: "/anime",
  dorama: "/doramas",
  doramalar: "/doramas",
  multfilm: "/cartoons",
  multfilmlar: "/cartoons",
  cartoon: "/cartoons",
  cartoons: "/cartoons",
  animatsiya: "/cartoons",
};

export function resolveDynamicPageHref(slug, title = "") {
  const rawSlug = String(slug || "").trim();
  const slugNorm = rawSlug.toLowerCase();
  const titleNorm = String(title || "").trim().toLowerCase();
  if (EXACT_SECTION_SLUGS[slugNorm]) return EXACT_SECTION_SLUGS[slugNorm];
  if (EXACT_SECTION_SLUGS[titleNorm]) return EXACT_SECTION_SLUGS[titleNorm];
  const hay = `${slugNorm} ${titleNorm}`;
  if (hay.includes("anime")) return "/anime";
  if (hay.includes("dorama")) return "/doramas";
  if (hay.includes("multfilm") || hay.includes("cartoon") || hay.includes("animatsiya")) return "/cartoons";
  return `/p/${rawSlug}`;
}

function matchesSectionMetadata(item, { categoryIds = [], pageIds = [], keywords = [], includeTitle = false }) {
  if (!item || typeof item !== "object") return false;
  if (
    Array.isArray(item.categories) &&
    item.categories.some((c) => {
      const cid = Number(c?.id);
      const cname = String(c?.name || "").toLowerCase();
      const cslug = String(c?.slug || "").toLowerCase();
      return (
        categoryIds.includes(cid) ||
        keywords.some((kw) => cname.includes(kw) || cslug.includes(kw))
      );
    })
  ) {
    return true;
  }
  if (
    Array.isArray(item.pages) &&
    item.pages.some((p) => {
      const pid = Number(p?.id);
      const pslug = String(p?.slug || "").toLowerCase();
      return (
        pageIds.includes(pid) ||
        keywords.some((kw) => pslug.includes(kw))
      );
    })
  ) {
    return true;
  }
  const pageSlug = String(item.page_slug || "").toLowerCase();
  if (keywords.some((kw) => pageSlug.includes(kw))) return true;
  const genres = String(item.genres || "").toLowerCase();
  if (keywords.some((kw) => genres.includes(kw))) return true;
  if (includeTitle) {
    const title = String(item.title || "").toLowerCase();
    if (keywords.some((kw) => title.includes(kw))) return true;
  }
  return false;
}

export function isAnimeItem(item) {
  return matchesSectionMetadata(item, {
    categoryIds: [2],
    pageIds: [1],
    keywords: ["anime"],
    includeTitle: true,
  });
}

export function isDoramaItem(item) {
  if (isAnimeItem(item)) return false;
  return matchesSectionMetadata(item, {
    categoryIds: [40],
    pageIds: [5],
    keywords: ["dorama"],
  });
}

export function isCartoonItem(item) {
  if (isAnimeItem(item)) return false;
  return matchesSectionMetadata(item, {
    categoryIds: [22],
    pageIds: [8],
    keywords: ["animatsiya", "multfilm", "cartoon"],
  });
}

export function isDedicatedPagedItem(item) {
  if (!item || typeof item !== "object") return false;
  if (isAnimeItem(item) || isDoramaItem(item) || isCartoonItem(item)) return true;
  if (Array.isArray(item.pages) && item.pages.length > 0) return true;
  return false;
}

export function filterTop10Items(items, filterType = "all") {
  if (!Array.isArray(items) || items.length === 0) return [];
  if (filterType === "all" || !filterType) return items;
  return items.filter((item) => {
    const isSeries = Boolean(item?.is_series) || !item?.code;
    if (filterType === "movie") return !isSeries && !isDedicatedPagedItem(item);
    if (filterType === "series") return isSeries && !isDedicatedPagedItem(item);
    if (filterType === "anime") return isAnimeItem(item);
    if (filterType === "dorama") return isDoramaItem(item);
    if (filterType === "cartoon") return isCartoonItem(item);
    return true;
  });
}

export function getDedicatedTypeRedirectPath(baseUrl, selectedType, searchParams = {}) {
  if (!DEDICATED_BASE_PATHS.has(baseUrl)) return null;
  const normalizedType = String(selectedType || "").trim().toLowerCase();
  if (!normalizedType || normalizedType === "all") return null;

  const targetBase = SECTION_ROUTE_MAP[normalizedType];
  if (!targetBase || targetBase === baseUrl) return null;

  const nextParams = new URLSearchParams();
  for (const key of ["genre", "year", "sort", "search"]) {
    const val = searchParams?.[key];
    if (val === undefined || val === null || val === "") continue;
    // Drop anime genre when switching dedicated sections (redundant on /anime, empty on /movies|/series)
    if (
      key === "genre" &&
      (targetBase === "/movies" || targetBase === "/series" || targetBase === "/anime") &&
      String(val).trim().toLowerCase() === "anime"
    ) {
      continue;
    }
    nextParams.set(key, String(val));
  }
  const qs = nextParams.toString();
  return qs ? `${targetBase}?${qs}` : targetBase;
}

export function buildCatalogListQuery(endpoint, opts = {}) {
  const params = new URLSearchParams();
  if (opts.skip !== undefined && opts.skip !== null) {
    params.set("skip", String(opts.skip));
  }
  if (opts.limit !== undefined && opts.limit !== null) {
    params.set("limit", String(opts.limit));
  }
  if (opts.pageId) {
    params.set("page_id", String(opts.pageId));
  }
  if (opts.categoryId) {
    params.set("category_id", String(opts.categoryId));
  }
  if (opts.genre) {
    params.set("genre", String(opts.genre));
  }
  if (opts.year) {
    params.set("year", String(opts.year));
  }
  if (opts.search) {
    params.set("search", String(opts.search));
  }
  if (opts.sort && opts.sort !== "all") {
    params.set("sort", String(opts.sort));
  }
  if (opts.excludePaged) {
    params.set("exclude_paged", "true");
  }
  if (opts.excludeAnime) {
    params.set("exclude_anime", "true");
  }
  const qs = params.toString();
  return qs ? `${endpoint}?${qs}` : endpoint;
}

export function dedupeCatalogItems(items) {
  const seen = new Set();
  const out = [];
  for (const item of items || []) {
    if (!item) continue;
    const key = item.is_series ? `series-${item.id}` : `movie-${item.code || item.id}`;
    if (!seen.has(key)) {
      seen.add(key);
      out.push(item);
    }
  }
  return out;
}

const UZ_MONTHS_SHORT = [
  "yan",
  "fev",
  "mar",
  "apr",
  "may",
  "iyn",
  "iyl",
  "avg",
  "sen",
  "okt",
  "noy",
  "dek",
];

function normalizeIsoDatePrefix(raw) {
  if (!raw || typeof raw !== "string") return "";
  const prefix = raw.trim().slice(0, 10);
  return /^\d{4}-\d{2}-\d{2}$/.test(prefix) ? prefix : "";
}

/**
 * @param {string | null | undefined} rawDate
 * @param {number | string | null | undefined} [fallbackYear]
 * @returns {string}
 */
export function formatReleaseDateUz(rawDate, fallbackYear = null) {
  const iso = normalizeIsoDatePrefix(rawDate);
  if (iso) {
    const [year, monthStr, dayStr] = iso.split("-");
    const monthIdx = Number(monthStr) - 1;
    const day = Number(dayStr);
    if (
      Number.isInteger(monthIdx) &&
      monthIdx >= 0 &&
      monthIdx <= 11 &&
      Number.isInteger(day) &&
      day >= 1 &&
      day <= 31
    ) {
      return `${day} ${UZ_MONTHS_SHORT[monthIdx]} ${year}`;
    }
  }
  if (fallbackYear !== null && fallbackYear !== undefined && String(fallbackYear).trim() !== "" && Number(fallbackYear) > 0) {
    return String(fallbackYear);
  }
  return "";
}

function compareReleaseDateDesc(a, b) {
  const dA = normalizeIsoDatePrefix(a?.release_date);
  const dB = normalizeIsoDatePrefix(b?.release_date);
  if (dA === dB) return 0;
  if (!dA) return 1;
  if (!dB) return -1;
  return dB.localeCompare(dA);
}

export function sortCombinedCatalogItems(items, sort) {
  const list = Array.isArray(items) ? [...items] : [];
  if (sort === "rating" || sort === "imdb") {
    return list.sort((a, b) => {
      const rA = Number(a?.imdb_rating ?? a?.rating ?? 0);
      const rB = Number(b?.imdb_rating ?? b?.rating ?? 0);
      if (rB !== rA) return rB - rA;
      const yA = Number(a?.release_year ?? 0);
      const yB = Number(b?.release_year ?? 0);
      if (yB !== yA) return yB - yA;
      const dCmp = compareReleaseDateDesc(a, b);
      if (dCmp !== 0) return dCmp;
      return Number(b?.id || 0) - Number(a?.id || 0);
    });
  }
  if (sort === "latest") {
    return list.sort((a, b) => {
      const tA = new Date(a?.updated_at || a?.created_at || 0).getTime();
      const tB = new Date(b?.updated_at || b?.created_at || 0).getTime();
      if (tB !== tA) return tB - tA;
      return Number(b?.id || 0) - Number(a?.id || 0);
    });
  }
  return list.sort((a, b) => {
    const yA = Number(a?.release_year || 0);
    const yB = Number(b?.release_year || 0);
    if (yB !== yA) return yB - yA;
    const dCmp = compareReleaseDateDesc(a, b);
    if (dCmp !== 0) return dCmp;
    const tA = new Date(a?.updated_at || a?.created_at || 0).getTime();
    const tB = new Date(b?.updated_at || b?.created_at || 0).getTime();
    if (tB !== tA) return tB - tA;
    return Number(b?.id || 0) - Number(a?.id || 0);
  });
}
