/**
 * Normalize a raw TMDb ID input value into a positive integer or null.
 * Prevents sending 0, negative numbers, or empty strings to the backend.
 *
 * @param {number | string | null | undefined} value
 * @returns {number | null}
 */
export function normalizeTmdbId(value) {
  if (value === null || value === undefined) return null;
  const trimmed = String(value).trim();
  if (!trimmed || !/^\d+$/.test(trimmed)) return null;
  const parsed = Number.parseInt(trimmed, 10);
  return Number.isSafeInteger(parsed) && parsed > 0 ? parsed : null;
}

/**
 * Filter out the currently edited movie/series from /content-lookup/duplicates results
 * so editing an item does not warn that it duplicates itself.
 *
 * @param {{ exact?: any[]; similar?: any[] } | null | undefined} dupRes
 * @param {number | null | undefined} editingId
 * @param {"movie" | "series"} contentType
 * @returns {{ exact: any[]; similar: any[] } | null}
 */
export function filterDuplicateResults(dupRes, editingId, contentType) {
  if (!dupRes) return null;
  const isSelf = (item) =>
    Boolean(editingId && item && item.type === contentType && item.id === editingId);
  const exact = Array.isArray(dupRes.exact) ? dupRes.exact.filter((d) => !isSelf(d)) : [];
  const similar = Array.isArray(dupRes.similar) ? dupRes.similar.filter((s) => !isSelf(s)) : [];
  if (exact.length === 0 && similar.length === 0) return null;
  return { exact, similar };
}

/**
 * Merge fetched TMDb metadata into the current movie or series form state.
 * When fillEmptyOnly is true, non-empty existing form values are preserved.
 *
 * @template {Record<string, any>} T
 * @param {T} prev
 * @param {Record<string, any>} incoming
 * @param {{ fillEmptyOnly?: boolean }} [options]
 * @returns {T}
 */
export function mergeTmdbDetails(prev, incoming, options = {}) {
  const fillEmptyOnly = Boolean(options.fillEmptyOnly);
  const next = { ...prev };

  const stringFields = [
    "title",
    "description",
    "poster_url",
    "trailer_url",
    "genres",
    "director",
    "cast",
  ];

  for (const field of stringFields) {
    if (!(field in prev)) continue;
    const prevText = String(prev[field] ?? "").trim();
    if (fillEmptyOnly && prevText.length > 0) continue;
    if (field === "title" && incoming.isTitleTranslated === false && prevText.length > 0) {
      continue;
    }
    if (
      field === "description" &&
      incoming.isDescriptionTranslated === false &&
      prevText.length > 0
    ) {
      continue;
    }
    if (incoming[field]) {
      next[field] = incoming[field];
    }
  }

  if ("release_year" in prev && incoming.release_year) {
    if (!fillEmptyOnly || !prev.release_year) {
      next.release_year = incoming.release_year;
    }
  }

  if ("duration_minutes" in prev && incoming.duration_minutes) {
    if (!fillEmptyOnly || !prev.duration_minutes) {
      next.duration_minutes = incoming.duration_minutes;
    }
  }

  if ("imdb_rating" in prev && incoming.imdb_rating !== undefined && incoming.imdb_rating !== null) {
    if (!fillEmptyOnly || !prev.imdb_rating || Number(prev.imdb_rating) <= 0) {
      next.imdb_rating = incoming.imdb_rating;
    }
  }

  if ("tmdb_id" in prev) {
    next.tmdb_id = normalizeTmdbId(incoming.tmdb_id) ?? normalizeTmdbId(prev.tmdb_id);
  }

  if ("category_ids" in prev) {
    const prevCats = Array.isArray(prev.category_ids) ? prev.category_ids : [];
    const incomingCats = Array.isArray(incoming.category_ids) ? incoming.category_ids : [];
    next.category_ids = Array.from(new Set([...prevCats, ...incomingCats]));
  }

  return next;
}

/**
 * Parse an integer input without snapping empty strings to a default value.
 * @param {string | number | null | undefined} value
 * @returns {number | null}
 */
export function parseOptionalInt(value) {
  if (value === null || value === undefined) return null;
  const trimmed = String(value).trim();
  if (!trimmed) return null;
  const parsed = Number.parseInt(trimmed, 10);
  return Number.isSafeInteger(parsed) ? parsed : null;
}

/**
 * Normalize an optional movie duration in minutes into a positive integer or null.
 * Avoids defaulting manual movies to a dummy 120-minute runtime.
 * @param {string | number | null | undefined} value
 * @returns {number | null}
 */
export function normalizeOptionalDuration(value) {
  const parsed = parseOptionalInt(value);
  return parsed !== null && parsed > 0 ? parsed : null;
}

/**
 * Parse a decimal number (supports comma or dot) cleanly; returns null if empty.
 * @param {string | number | null | undefined} value
 * @returns {number | null}
 */
export function parseOptionalFloat(value) {
  if (value === null || value === undefined) return null;
  const trimmed = String(value).replace(",", ".").trim();
  if (!trimmed) return null;
  const parsed = Number.parseFloat(trimmed);
  return Number.isFinite(parsed) ? parsed : null;
}

/**
 * Client-side mirror of backend Admission Gate pre_check for movies.
 * @param {{
 *   title?: string;
 *   description?: string;
 *   poster_url?: string;
 *   genres?: string;
 *   category_ids?: number[];
 *   release_year?: number | string | null;
 * }} form
 * @returns {{ valid: boolean; errors: Record<string, string>; firstError: string | null }}
 */
export function validateMovieFormClient(form) {
  const errors = {};
  const title = String(form?.title || "").trim();
  if (title.length < 2) {
    errors.title = "Sarlavha kamida 2 ta belgidan iborat bo'lishi kerak.";
  }

  const desc = String(form?.description || "").trim();
  if (desc.length < 15) {
    errors.description = `Tavsif kamida 15 ta belgidan iborat bo'lishi kerak (hozir ${desc.length} ta).`;
  }

  const poster = String(form?.poster_url || "").trim();
  if (!poster || !(poster.startsWith("http://") || poster.startsWith("https://"))) {
    errors.poster_url = "Poster URL http:// yoki https:// bilan boshlanishi shart.";
  }

  const genres = String(form?.genres || "").trim();
  const catCount = Array.isArray(form?.category_ids) ? form.category_ids.length : 0;
  if (!genres && catCount === 0) {
    errors.genres = "Kamida bitta janr yozing yoki ro'yxatdan tanlang.";
  }

  const maxYear = new Date().getFullYear() + 5;
  const year = parseOptionalInt(form?.release_year);
  if (year !== null && (year < 1880 || year > maxYear)) {
    errors.release_year = `Yil 1880 va ${maxYear} oralig'ida bo'lishi kerak.`;
  }

  const keys = Object.keys(errors);
  return {
    valid: keys.length === 0,
    errors,
    firstError: keys.length > 0 ? errors[keys[0]] : null,
  };
}

/**
 * Format a TMDb search hit for admin dropdowns so admins see English/Latin title first
 * instead of Russian-only titles, keeping the Russian title as a muted secondary subtitle.
 *
 * @param {{ title?: string; name?: string; title_en?: string | null; original_title?: string | null }} item
 * @returns {{ primary: string; secondary: string | null }}
 */
export function formatTmdbSearchDisplay(item) {
  const title = String(item?.title || item?.name || "").trim();
  const titleEn = String(item?.title_en || "").trim();
  const orig = String(item?.original_title || "").trim();
  const isLatin = (s) => /[A-Za-z]/.test(s) && !/[\u0400-\u04FF\u3040-\u30FF\u4E00-\u9FFF\uAC00-\uD7AF]/.test(s);

  const primary =
    titleEn || (orig && isLatin(orig) ? orig : "") || title || orig || "Noma'lum";

  let secondary = null;
  if (title && title.toLowerCase() !== primary.toLowerCase()) {
    secondary = title;
  } else if (orig && orig.toLowerCase() !== primary.toLowerCase()) {
    secondary = orig;
  }
  return { primary, secondary };
}

/**
 * Check whether a TMDb search item matches the modal's expected content type.
 * Returns a clear Uzbek guidance message when e.g. a movie ID is searched in the Series modal.
 *
 * @param {{ id?: number; tmdb_id?: number; content_type?: string | null }} item
 * @param {"movie" | "series" | "tv"} expectedType
 * @returns {{ mismatched: boolean; actualType: "movie" | "series" | null; message: string | null }}
 */
export function checkTmdbTypeMismatch(item, expectedType) {
  const norm = (t) => {
    const v = String(t || "").trim().toLowerCase();
    if (v === "tv" || v === "series") return "series";
    if (v === "movie") return "movie";
    return null;
  };
  const expected = norm(expectedType);
  const actualType = norm(item?.content_type);
  if (!expected || !actualType || expected === actualType) {
    return { mismatched: false, actualType, message: null };
  }
  const tmdbId = item?.tmdb_id ?? item?.id ?? "";
  const message =
    actualType === "movie"
      ? `Bu TMDb ID (${tmdbId}) kino ekan — Kinolar bo'limidan qo'shing.`
      : `Bu TMDb ID (${tmdbId}) serial ekan — Seriallar bo'limidan qo'shing.`;
  return { mismatched: true, actualType, message };
}
