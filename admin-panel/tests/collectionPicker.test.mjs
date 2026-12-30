import test from "node:test";
import assert from "node:assert/strict";

import {
  toggleCollectionId,
  filterCollectionsByQuery,
} from "../lib/collectionHelpers.mjs";

test("toggleCollectionId adds missing id and removes existing id without mutating input", () => {
  const initial = [1, 3];
  assert.deepEqual(toggleCollectionId(initial, 5), [1, 3, 5]);
  assert.deepEqual(toggleCollectionId(initial, 3), [1]);
  assert.deepEqual(initial, [1, 3]);
});

test("filterCollectionsByQuery filters collections by name or slug case-insensitively", () => {
  const cols = [
    { id: 1, name: "Garri Potter", slug: "garri-potter" },
    { id: 2, name: "Marvel Kinokoinoti", slug: "mcu" },
    { id: 3, name: "Forsaj", slug: "fast-and-furious" },
  ];
  assert.deepEqual(filterCollectionsByQuery(cols, "").map((c) => c.id), [1, 2, 3]);
  assert.deepEqual(filterCollectionsByQuery(cols, "potter").map((c) => c.id), [1]);
  assert.deepEqual(filterCollectionsByQuery(cols, "MCU").map((c) => c.id), [2]);
  assert.deepEqual(filterCollectionsByQuery(cols, "furious").map((c) => c.id), [3]);
});
