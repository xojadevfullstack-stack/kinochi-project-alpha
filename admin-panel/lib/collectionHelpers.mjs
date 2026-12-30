/**
 * Generate a clean URL slug from a collection/franchise title.
 * @param {string} name
 * @returns {string}
 */
export function slugifyCollectionName(name) {
  return String(name || "")
    .normalize("NFKD")
    .replace(/['’ʻ`"]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

/**
 * Return a new array with the item at fromIndex moved to toIndex.
 * @template T
 * @param {T[]} items
 * @param {number} fromIndex
 * @param {number} toIndex
 * @returns {T[]}
 */
export function reorderItemsByDrag(items, fromIndex, toIndex) {
  if (
    !Array.isArray(items) ||
    fromIndex === toIndex ||
    fromIndex < 0 ||
    toIndex < 0 ||
    fromIndex >= items.length ||
    toIndex >= items.length
  ) {
    return Array.isArray(items) ? [...items] : [];
  }
  const next = [...items];
  const [moved] = next.splice(fromIndex, 1);
  next.splice(toIndex, 0, moved);
  return next;
}

/**
 * Resolve normalized admin UI mode from backend fields.
 * @param {string | null | undefined} categoryType
 * @param {boolean | null | undefined} isFranchise
 * @returns {"theme" | "franchise" | "chronology" | "actor" | "director" | "composer" | "writer" | "studio"}
 */
export function resolveCollectionMode(categoryType, isFranchise) {
  const raw = String(categoryType || "").trim().toLowerCase();
  if (raw === "theme" || raw === "thematic") return "theme";
  if (raw === "chronology") return "chronology";
  if (raw === "franchise") return "franchise";
  if (raw === "actor" || raw === "actors") return "actor";
  if (raw === "director" || raw === "directors") return "director";
  if (raw === "composer" || raw === "composers") return "composer";
  if (raw === "writer" || raw === "writers") return "writer";
  if (raw === "studio" || raw === "studios") return "studio";
  return Boolean(isFranchise) ? "chronology" : "franchise";
}

/**
 * Map a clean admin UI mode to backend category_type and is_franchise fields.
 * @param {"theme" | "franchise" | "chronology" | "actor" | "director" | "composer" | "writer" | "studio"} mode
 * @returns {{ category_type: "theme" | "franchise" | "chronology" | "actor" | "director" | "composer" | "writer" | "studio", is_franchise: boolean }}
 */
export function modeToBackendFields(mode) {
  if (mode === "theme") return { category_type: "theme", is_franchise: false };
  if (mode === "chronology") return { category_type: "chronology", is_franchise: true };
  if (mode === "franchise") return { category_type: "franchise", is_franchise: true };
  if (["actor", "director", "composer", "writer", "studio"].includes(mode)) {
    return { category_type: mode, is_franchise: false };
  }
  return { category_type: "theme", is_franchise: false };
}

/**
 * Return a new array of collection items sorted ascending by movie/series release_year.
 * @template {{ movie?: { release_year?: number | null } | null, series?: { release_year?: number | null } | null }} T
 * @param {T[]} items
 * @returns {T[]}
 */
export function sortCollectionItemsByYear(items) {
  if (!Array.isArray(items)) return [];
  return [...items].sort((a, b) => {
    const ya = a?.movie?.release_year ?? a?.series?.release_year ?? 9999;
    const yb = b?.movie?.release_year ?? b?.series?.release_year ?? 9999;
    return ya - yb;
  });
}

/**
 * Filter collection items by title, movie code, or timeline description.
 * @template {{ movie?: { title?: string | null, code?: string | null } | null, series?: { title?: string | null } | null, timeline_event_desc?: string | null }} T
 * @param {T[]} items
 * @param {string} query
 * @returns {T[]}
 */
export function filterCollectionItemsByQuery(items, query) {
  if (!Array.isArray(items)) return [];
  const q = String(query || "").trim().toLowerCase();
  if (!q) return items;
  return items.filter((item) => {
    const title = String(item?.movie?.title || item?.series?.title || "").toLowerCase();
    const code = String(item?.movie?.code || "").toLowerCase();
    const note = String(item?.timeline_event_desc || "").toLowerCase();
    return title.includes(q) || code.includes(q) || note.includes(q);
  });
}

/**
 * Toggle a collection ID in a selected ID list without mutating the input.
 * @param {number[]} ids
 * @param {number} targetId
 * @returns {number[]}
 */
export function toggleCollectionId(ids, targetId) {
  const list = Array.isArray(ids) ? ids : [];
  return list.includes(targetId)
    ? list.filter((x) => x !== targetId)
    : [...list, targetId];
}

/**
 * Filter collections by name or slug case-insensitively.
 * @template {{ name?: string | null, slug?: string | null }} T
 * @param {T[]} collections
 * @param {string} query
 * @returns {T[]}
 */
export function filterCollectionsByQuery(collections, query) {
  if (!Array.isArray(collections)) return [];
  const q = String(query || "").trim().toLowerCase();
  if (!q) return collections;
  return collections.filter((col) => {
    const name = String(col?.name || "").toLowerCase();
    const slug = String(col?.slug || "").toLowerCase();
    return name.includes(q) || slug.includes(q);
  });
}
