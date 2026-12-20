import test from "node:test";
import assert from "node:assert/strict";

import {
  slugifyCollectionName,
  reorderItemsByDrag,
  resolveCollectionMode,
  modeToBackendFields,
  sortCollectionItemsByYear,
  filterCollectionItemsByQuery,
} from "../lib/collectionHelpers.mjs";

test("slugifyCollectionName builds clean URL slugs from Uzbek/English titles", () => {
  assert.equal(slugifyCollectionName("Marvel Kinokoinoti (MCU)"), "marvel-kinokoinoti-mcu");
  assert.equal(slugifyCollectionName("O'rgimchak odam: Yangi kun"), "orgimchak-odam-yangi-kun");
  assert.equal(slugifyCollectionName("  Garri   Potter  "), "garri-potter");
});

test("reorderItemsByDrag moves an item without mutating the source array", () => {
  const original = [{ id: 10 }, { id: 20 }, { id: 30 }];
  const moved = reorderItemsByDrag(original, 2, 0);
  assert.deepEqual(moved.map((x) => x.id), [30, 10, 20]);
  assert.deepEqual(original.map((x) => x.id), [10, 20, 30]);
  assert.deepEqual(reorderItemsByDrag(original, 1, 1).map((x) => x.id), [10, 20, 30]);
});

test("resolveCollectionMode and modeToBackendFields cleanly separate Mavzu, Franshiza, Xronologiya", () => {
  assert.equal(resolveCollectionMode("thematic", true), "theme");
  assert.equal(resolveCollectionMode("theme", false), "theme");
  assert.equal(resolveCollectionMode("franchise", false), "franchise");
  assert.equal(resolveCollectionMode("franchise", true), "franchise");
  assert.equal(resolveCollectionMode("", true), "chronology");
  assert.equal(resolveCollectionMode("chronology", false), "chronology");

  assert.deepEqual(modeToBackendFields("theme"), { category_type: "theme", is_franchise: false });
  assert.deepEqual(modeToBackendFields("franchise"), { category_type: "franchise", is_franchise: true });
  assert.deepEqual(modeToBackendFields("chronology"), { category_type: "chronology", is_franchise: true });
});

test("filterCollectionItemsByQuery matches title, movie code, or timeline note case-insensitively", () => {
  const items = [
    { id: 1, movie: { title: "Garri Potter 1", code: "Y4SPFH" }, timeline_event_desc: "1991" },
    { id: 2, movie: { title: "Jodu saltanati 1", code: "WZZRCC" }, timeline_event_desc: "1926" },
    { id: 3, series: { title: "Taxtlar o'yini" }, timeline_event_desc: "Vesteros" },
  ];
  assert.deepEqual(filterCollectionItemsByQuery(items, "potter").map((x) => x.id), [1]);
  assert.deepEqual(filterCollectionItemsByQuery(items, "wzzrcc").map((x) => x.id), [2]);
  assert.deepEqual(filterCollectionItemsByQuery(items, "vesteros").map((x) => x.id), [3]);
  assert.deepEqual(filterCollectionItemsByQuery(items, "").map((x) => x.id), [1, 2, 3]);
});

test("sortCollectionItemsByYear orders movies and series ascending by release_year", () => {
  const items = [
    { id: 1, movie: { release_year: 2024 }, series: null },
    { id: 2, movie: null, series: { release_year: 2019 } },
    { id: 3, movie: { release_year: null }, series: null },
    { id: 4, movie: { release_year: 2021 }, series: null },
  ];
  assert.deepEqual(sortCollectionItemsByYear(items).map((x) => x.id), [2, 4, 1, 3]);
});
