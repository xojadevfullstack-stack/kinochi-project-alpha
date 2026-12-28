/**
 * Pure helpers mirroring backend smart featured curation logic 1:1
 * so the Admin Panel live constructor preview matches the real website identically.
 */

export const MAX_SLOTS = 10;

export const CATEGORIES = [
  { key: "all", label: "Barchasi" },
  { key: "movie", label: "Kinolar" },
  { key: "series", label: "Seriallar" },
  { key: "anime", label: "Animelar" },
  { key: "dorama", label: "Doramalar" },
  { key: "cartoon", label: "Multfilmlar" },
];

export function mediaKey(item) {
  if (!item || item.id === undefined || item.id === null) return "";
  return `${item.is_series ? "series" : "movie"}:${item.id}`;
}

export function extractPinnedMap(resolvedItems) {
  const map = {};
  if (!Array.isArray(resolvedItems)) return map;
  for (const item of resolvedItems) {
    if (item?.slot_source === "manual" && item?.slot_position >= 1 && item?.slot_position <= MAX_SLOTS) {
      map[item.slot_position] = item;
    }
  }
  return map;
}

export function mergePreviewSlots(pinnedMap, autoPool, maxSlots = MAX_SLOTS) {
  const validPinned = {};
  const used = new Set();

  const positions = Object.keys(pinnedMap || {})
    .map(Number)
    .filter((p) => Number.isInteger(p) && p >= 1 && p <= maxSlots)
    .sort((a, b) => a - b);

  for (const pos of positions) {
    const item = pinnedMap[pos];
    if (!item) continue;
    const key = mediaKey(item);
    if (!key || used.has(key)) continue;
    used.add(key);
    validPinned[pos] = item;
  }

  const autoQueue = [];
  for (const cand of autoPool || []) {
    if (!cand) continue;
    const key = mediaKey(cand);
    if (!key || used.has(key)) continue;
    autoQueue.push(cand);
  }

  let autoIdx = 0;
  const result = [];
  for (let pos = 1; pos <= maxSlots; pos += 1) {
    if (validPinned[pos]) {
      result.push({
        ...validPinned[pos],
        slot_position: pos,
        slot_source: "manual",
      });
      continue;
    }
    while (autoIdx < autoQueue.length && used.has(mediaKey(autoQueue[autoIdx]))) {
      autoIdx += 1;
    }
    if (autoIdx >= autoQueue.length) continue;
    const picked = autoQueue[autoIdx];
    used.add(mediaKey(picked));
    autoIdx += 1;
    result.push({
      ...picked,
      slot_position: pos,
      slot_source: "auto",
    });
  }
  return result;
}

export function placeItemAtPosition(pinnedMap, position, mediaItem, maxSlots = MAX_SLOTS) {
  const pos = Number(position);
  if (!Number.isInteger(pos) || pos < 1 || pos > maxSlots || !mediaItem) {
    return { ...(pinnedMap || {}) };
  }
  const targetKey = mediaKey(mediaItem);
  const next = {};
  for (const [k, v] of Object.entries(pinnedMap || {})) {
    const numK = Number(k);
    if (!v || numK === pos) continue;
    if (mediaKey(v) === targetKey) continue;
    next[numK] = v;
  }
  next[pos] = { ...mediaItem, slot_position: pos, slot_source: "manual" };
  return next;
}

export function reorderSlotsInDraft(pinnedMap, resolvedSlots, fromPos, toPos, maxSlots = MAX_SLOTS) {
  const from = Number(fromPos);
  const to = Number(toPos);
  if (
    !Number.isInteger(from) ||
    !Number.isInteger(to) ||
    from === to ||
    from < 1 ||
    from > maxSlots ||
    to < 1 ||
    to > maxSlots
  ) {
    return { ...(pinnedMap || {}) };
  }

  const fromSlot = (resolvedSlots || []).find((s) => Number(s?.slot_position) === from);
  const toSlot = (resolvedSlots || []).find((s) => Number(s?.slot_position) === to);
  if (!fromSlot) return { ...(pinnedMap || {}) };

  let next = { ...(pinnedMap || {}) };
  const fromKey = mediaKey(fromSlot);
  const toKey = toSlot ? mediaKey(toSlot) : "";

  const hadManualAtFrom = Boolean(next[from]);
  const hadManualAtTo = Boolean(next[to]);
  const displacedTo = next[to];

  // Clear existing entries for both slots and duplicate keys
  for (const k of Object.keys(next)) {
    const nk = Number(k);
    const ek = mediaKey(next[nk]);
    if (nk === from || nk === to || ek === fromKey || (hadManualAtTo && ek === toKey)) {
      delete next[nk];
    }
  }

  // Always pin dragged item at destination slot
  next[to] = { ...fromSlot, slot_position: to, slot_source: "manual" };

  // If destination held a manual item, swap it into source slot
  if (hadManualAtTo && displacedTo) {
    next[from] = { ...displacedTo, slot_position: from, slot_source: "manual" };
  } else if (!hadManualAtFrom && toSlot && toSlot.slot_source === "auto") {
    // Both auto: leave from empty so smart auto refills naturally
  }

  return next;
}

export function unpinPosition(pinnedMap, position) {
  const next = { ...(pinnedMap || {}) };
  delete next[Number(position)];
  return next;
}

export function serializePinnedItems(pinnedMap) {
  return Object.keys(pinnedMap || {})
    .map(Number)
    .filter((pos) => Number.isInteger(pos) && pos >= 1 && pos <= MAX_SLOTS && pinnedMap[pos])
    .sort((a, b) => a - b)
    .map((pos) => ({
      position: pos,
      media_type: pinnedMap[pos].is_series ? "series" : "movie",
      media_id: Number(pinnedMap[pos].id),
    }));
}

export function isTabDirty(currentMap, savedMap) {
  return JSON.stringify(serializePinnedItems(currentMap)) !== JSON.stringify(serializePinnedItems(savedMap));
}

export function buildPresetPinnedMap(pool, preset, maxSlots = MAX_SLOTS) {
  const list = Array.isArray(pool) ? [...pool].filter(Boolean) : [];
  const seen = new Set();
  const deduped = [];
  for (const item of list) {
    const key = mediaKey(item);
    if (!key || seen.has(key)) continue;
    seen.add(key);
    deduped.push(item);
  }

  deduped.sort((a, b) => {
    if (preset === "views") {
      const diff = Number(b.views_count || 0) - Number(a.views_count || 0);
      if (diff !== 0) return diff;
    } else if (preset === "latest") {
      const yDiff = Number(b.release_year || 0) - Number(a.release_year || 0);
      if (yDiff !== 0) return yDiff;
      const tDiff = String(b.created_at || "").localeCompare(String(a.created_at || ""));
      if (tDiff !== 0) return tDiff;
    } else {
      // default: imdb
      const rDiff = Number(b.imdb_rating || b.tmdb_rating || 0) - Number(a.imdb_rating || a.tmdb_rating || 0);
      if (rDiff !== 0) return rDiff;
    }
    return Number(b.id || 0) - Number(a.id || 0);
  });

  const map = {};
  deduped.slice(0, maxSlots).forEach((item, idx) => {
    map[idx + 1] = { ...item, slot_position: idx + 1, slot_source: "manual" };
  });
  return map;
}
