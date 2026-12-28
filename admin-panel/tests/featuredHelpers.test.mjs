import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import {
  CATEGORIES,
  mediaKey,
  extractPinnedMap,
  mergePreviewSlots,
  placeItemAtPosition,
  reorderSlotsInDraft,
  unpinPosition,
  serializePinnedItems,
  isTabDirty,
  buildPresetPinnedMap,
} from "../lib/featuredHelpers.mjs";

const makePool = (count = 12) =>
  Array.from({ length: count }, (_, i) => ({
    id: i + 1,
    is_series: false,
    title: `Film ${i + 1}`,
    code: `F${i + 1}`,
    slot_source: "auto",
  }));

test("CATEGORIES matches all 6 website tabs", () => {
  assert.deepEqual(
    CATEGORIES.map((c) => c.key),
    ["all", "movie", "series", "anime", "dorama", "cartoon"]
  );
});

test("mergePreviewSlots handles empty (auto), partial (hybrid dedup), and full (manual)", () => {
  const pool = makePool(12);

  // 0 pinned -> pure auto
  const autoOnly = mergePreviewSlots({}, pool, 10);
  assert.equal(autoOnly.length, 10);
  assert.ok(autoOnly.every((x) => x.slot_source === "auto"));
  assert.deepEqual(autoOnly.map((x) => x.id), [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]);

  // Partial pinned -> hybrid without duplicates
  const pinned = {
    1: { id: 5, is_series: false, title: "Film 5" },
    2: { id: 99, is_series: true, title: "Series 99" },
  };
  const hybrid = mergePreviewSlots(pinned, pool, 10);
  assert.equal(hybrid.length, 10);
  assert.equal(hybrid[0].id, 5);
  assert.equal(hybrid[0].slot_source, "manual");
  assert.equal(hybrid[1].id, 99);
  assert.equal(hybrid[1].is_series, true);
  assert.equal(hybrid[1].slot_source, "manual");
  const autoIds = hybrid.slice(2).map((x) => x.id);
  assert.ok(!autoIds.includes(5));
  assert.deepEqual(autoIds, [1, 2, 3, 4, 6, 7, 8, 9]);
});

test("placeItemAtPosition removes duplicate pin from old slot", () => {
  const initial = {
    1: { id: 10, is_series: false, title: "Film 10" },
    4: { id: 20, is_series: false, title: "Film 20" },
  };
  const next = placeItemAtPosition(initial, 3, { id: 10, is_series: false, title: "Film 10" }, 10);
  assert.equal(next[1], undefined);
  assert.equal(next[3].id, 10);
  assert.equal(next[4].id, 20);
});

test("reorderSlotsInDraft swaps two manual slots and pins auto item cleanly", () => {
  const pool = makePool(10);
  const pinned = {
    1: { id: 101, is_series: false, title: "Pinned A" },
    3: { id: 103, is_series: true, title: "Pinned B" },
  };
  const resolved = mergePreviewSlots(pinned, pool, 10);

  // Swap manual #1 with manual #3
  const swappedManual = reorderSlotsInDraft(pinned, resolved, 1, 3, 10);
  assert.equal(swappedManual[1].id, 103);
  assert.equal(swappedManual[3].id, 101);

  // Drag auto slot #5 to #1 -> auto #5 becomes pinned at #1, old manual #1 moves to #5
  const swappedAuto = reorderSlotsInDraft(pinned, resolved, 5, 1, 10);
  assert.equal(swappedAuto[1].id, resolved[4].id);
  assert.equal(swappedAuto[5].id, 101);
});

test("unpinPosition, serializePinnedItems, extractPinnedMap, and isTabDirty", () => {
  const resolved = [
    { id: 7, is_series: false, title: "A", slot_position: 1, slot_source: "manual" },
    { id: 2, is_series: true, title: "B", slot_position: 2, slot_source: "auto" },
    { id: 9, is_series: true, title: "C", slot_position: 3, slot_source: "manual" },
  ];
  const pinned = extractPinnedMap(resolved);
  assert.deepEqual(Object.keys(pinned), ["1", "3"]);
  assert.equal(mediaKey(pinned[3]), "series:9");

  const payload = serializePinnedItems(pinned);
  assert.deepEqual(payload, [
    { position: 1, media_type: "movie", media_id: 7 },
    { position: 3, media_type: "series", media_id: 9 },
  ]);

  assert.equal(isTabDirty(pinned, { ...pinned }), false);
  const unpinned = unpinPosition(pinned, 3);
  assert.equal(isTabDirty(unpinned, pinned), true);
  assert.deepEqual(serializePinnedItems(unpinned), [
    { position: 1, media_type: "movie", media_id: 7 },
  ]);
});

test("buildPresetPinnedMap sorts by imdb, views, and latest without duplicates", () => {
  const pool = [
    { id: 1, is_series: false, title: "Old Hit", imdb_rating: 9.1, views_count: 100, release_year: 2010 },
    { id: 2, is_series: false, title: "Viral", imdb_rating: 6.5, views_count: 900, release_year: 2022 },
    { id: 3, is_series: true, title: "Newest", imdb_rating: 7.4, views_count: 50, release_year: 2026 },
    { id: 1, is_series: false, title: "Old Hit Dup", imdb_rating: 9.1, views_count: 100, release_year: 2010 },
  ];
  assert.equal(buildPresetPinnedMap(pool, "imdb", 3)[1].id, 1);
  assert.equal(buildPresetPinnedMap(pool, "views", 3)[1].id, 2);
  assert.equal(buildPresetPinnedMap(pool, "latest", 3)[1].id, 3);
  assert.equal(Object.keys(buildPresetPinnedMap(pool, "imdb", 10)).length, 3);
});

test("featured page renders constructors outside toast without duplicates", () => {
  const src = fs.readFileSync(path.resolve("admin-panel/app/featured/page.tsx"), "utf8");
  const toastStart = src.indexOf("{toast && (");
  const toastEnd = src.indexOf("      )}", toastStart);
  assert.ok(toastStart !== -1 && toastEnd !== -1, "toast block must exist");
  const toastBlock = src.slice(toastStart, toastEnd);
  assert.ok(!toastBlock.includes("<LiveTop10Constructor"), "toast must not contain LiveTop10Constructor");
  assert.ok(!toastBlock.includes("<LiveHeroConstructor"), "toast must not contain LiveHeroConstructor");

  const heroMatches = src.match(/<LiveHeroConstructor\b/g) || [];
  const top10Matches = src.match(/<LiveTop10Constructor\b/g) || [];
  assert.equal(heroMatches.length, 1, "expected exactly 1 LiveHeroConstructor");
  assert.equal(top10Matches.length, 3, "expected exactly 3 LiveTop10Constructor blocks (top10, premieres, popular_search)");
});
