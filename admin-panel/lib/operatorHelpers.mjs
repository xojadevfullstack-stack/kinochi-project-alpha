export const SIMPLE_NAV_HREFS = new Set([
  "/",
  "/featured",
  "/movies",
  "/series",
  "/collections",
  "/requests",
  "/reports",
]);

/**
 * Filter grouped sidebar sections down to daily operator pages when simpleMode is enabled.
 * @template {{ href: string }} TItem
 * @template {{ title: string | null, items: TItem[] }} TSection
 * @param {TSection[]} sections
 * @param {boolean} simpleMode
 * @returns {TSection[]}
 */
export function filterNavSectionsForMode(sections, simpleMode) {
  if (!Array.isArray(sections) || !simpleMode) return Array.isArray(sections) ? sections : [];
  return sections
    .map((sec) => ({
      ...sec,
      items: (sec.items || []).filter((item) => SIMPLE_NAV_HREFS.has(item.href)),
    }))
    .filter((sec) => sec.items.length > 0);
}

function _findByKeyword(list, field, keywords) {
  if (!Array.isArray(list)) return null;
  for (const kw of keywords) {
    const found = list.find((item) => String(item?.[field] || "").toLowerCase().includes(kw));
    if (found) return found.id;
  }
  return null;
}

/**
 * Infer default categories and website pages from TMDb details so operators don't have to guess.
 * @param {Record<string, any>} details
 * @param {{ id: number, name: string }[]} categories
 * @param {{ id: number, title: string, slug?: string }[]} pages
 * @param {"movie" | "tv"} mediaKind
 * @returns {{ category_ids: number[], page_ids: number[], reason: string }}
 */
export function inferAutoTaxonomy(details, categories = [], pages = [], mediaKind = "movie") {
  const catIds = new Set(
    Array.isArray(details?.suggested_category_ids)
      ? details.suggested_category_ids.filter((id) => categories.some((c) => c.id === id))
      : []
  );

  const origLang = String(details?.original_language || "").trim().toLowerCase();
  const countryCodes = new Set(
    [
      ...(Array.isArray(details?.production_country_codes) ? details.production_country_codes : []),
      ...(Array.isArray(details?.origin_country) ? details.origin_country : []),
    ]
      .filter(Boolean)
      .map((c) => String(c).trim().toUpperCase())
  );
  const genreIds = Array.isArray(details?.tmdb_genre_ids) ? details.tmdb_genre_ids.map(Number) : [];
  const genresText = String(details?.genres || "").toLowerCase();
  const isAnim = genreIds.includes(16) || genresText.includes("animat") || genresText.includes("mult");
  const isTurkish = origLang === "tr" || countryCodes.has("TR");
  const indianLangs = new Set(["hi", "ta", "te", "ml", "kn", "pa", "bn", "mr", "ur"]);
  const isIndian = indianLangs.has(origLang) || countryCodes.has("IN");

  const pageIds = new Set();
  let reason = "";

  if (isAnim && origLang === "ja") {
    const animeCat = _findByKeyword(categories, "name", ["anime"]);
    if (animeCat) catIds.add(animeCat);
    const animePage = _findByKeyword(pages, "title", ["anime"]) || _findByKeyword(pages, "slug", ["anime"]);
    if (animePage) pageIds.add(animePage);
    reason = "Anime (Yaponiya)";
  } else if (isAnim) {
    const cartoonCat = _findByKeyword(categories, "name", ["animatsiya", "multfilm"]);
    if (cartoonCat) catIds.add(cartoonCat);
    const cartoonPage =
      _findByKeyword(pages, "title", ["multfilm"]) || _findByKeyword(pages, "slug", ["mult", "cartoon"]);
    if (cartoonPage) pageIds.add(cartoonPage);
    reason = "Multfilm / Animatsiya";
  } else if (origLang === "ko" || countryCodes.has("KR")) {
    const doramaCat = _findByKeyword(categories, "name", ["dorama", "koreya"]);
    if (doramaCat) catIds.add(doramaCat);
    const doramaPage =
      _findByKeyword(pages, "title", ["dorama"]) || _findByKeyword(pages, "slug", ["dorama"]);
    if (doramaPage) pageIds.add(doramaPage);
    reason = "Dorama (Koreya)";
  } else if (isTurkish) {
    if (mediaKind === "tv") {
      const turkSeriesCat = _findByKeyword(categories, "name", ["turk serial"]);
      if (turkSeriesCat) catIds.add(turkSeriesCat);
      reason = "Turk seriali";
    } else {
      const turkMovieCat = _findByKeyword(categories, "name", ["turk kino"]);
      if (turkMovieCat) catIds.add(turkMovieCat);
      reason = "Turk kinosi";
    }
  } else if (isIndian && mediaKind !== "tv") {
    const hindMovieCat = _findByKeyword(categories, "name", ["hind kino"]);
    if (hindMovieCat) catIds.add(hindMovieCat);
    reason = "Hind kinosi";
  } else if (mediaKind === "tv") {
    const seriesPage =
      _findByKeyword(pages, "title", ["serial"]) || _findByKeyword(pages, "slug", ["series", "serial"]);
    if (seriesPage) pageIds.add(seriesPage);
    reason = "Serial";
  } else {
    const moviePage =
      _findByKeyword(pages, "title", ["kino"]) || _findByKeyword(pages, "slug", ["kino", "movie"]);
    if (moviePage) pageIds.add(moviePage);
    reason = "Kino";
  }

  return {
    category_ids: Array.from(catIds),
    page_ids: Array.from(pageIds),
    reason,
  };
}

/**
 * Determine the single clearest next step for an item in operator lists.
 * @param {{ has_video?: boolean | null, source_topic_id?: number | null, publish_status?: string | null }} item
 * @returns {{ action: "upload_video" | "open_topic" | "ready", label: string }}
 */
export function resolveMovieNextStep(item) {
  if (!item?.has_video) {
    return { action: "upload_video", label: "Video yuklash kerak" };
  }
  if (!item?.source_topic_id) {
    return { action: "open_topic", label: "Topic ochish kerak" };
  }
  return { action: "ready", label: "Tayyor" };
}

/**
 * Compute missing episode numbers in [start..end], clamped safely up to 200 per batch.
 * @param {number} startNum
 * @param {number} endNum
 * @param {number[]} existingNumbers
 * @returns {number[]}
 */
export function buildBatchEpisodeNumbers(startNum, endNum, existingNumbers = []) {
  const start = Math.max(1, Math.floor(Number(startNum) || 0));
  const end = Math.min(start + 199, Math.floor(Number(endNum) || 0));
  if (end < start) return [];
  const existing = new Set((existingNumbers || []).map(Number));
  const result = [];
  for (let n = start; n <= end; n += 1) {
    if (!existing.has(n)) result.push(n);
  }
  return result;
}
