import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  formatReleaseDateUz,
  sortCombinedCatalogItems,
} from "../lib/catalogIsolationHelpers.mjs";

test("formatReleaseDateUz formats ISO dates in Uzbek and falls back to year", () => {
  assert.equal(formatReleaseDateUz("2026-05-15", 2026), "15 may 2026");
  assert.equal(formatReleaseDateUz("2026-11-02", 2026), "2 noy 2026");
  assert.equal(formatReleaseDateUz("2026-01-09T00:00:00Z", 2026), "9 yan 2026");
  assert.equal(formatReleaseDateUz(null, 2026), "2026");
  assert.equal(formatReleaseDateUz("bad-date", 2025), "2025");
  assert.equal(formatReleaseDateUz(null, null), "");
});

test("sortCombinedCatalogItems orders release_date descending within same release_year", () => {
  const sample = [
    { id: 1, release_year: 2026, release_date: "2026-05-15", updated_at: "2026-12-20T00:00:00Z" },
    { id: 2, release_year: 2026, release_date: "2026-11-20", updated_at: "2026-12-01T00:00:00Z" },
    { id: 3, release_year: 2026, release_date: null, updated_at: "2026-12-30T00:00:00Z" },
    { id: 4, release_year: 2025, release_date: "2025-12-30", updated_at: "2026-12-31T00:00:00Z" },
  ];
  assert.deepEqual(sortCombinedCatalogItems(sample).map((x) => x.id), [2, 1, 3, 4]);
  assert.deepEqual(sortCombinedCatalogItems(sample, "year").map((x) => x.id), [2, 1, 3, 4]);
});

test("sortCombinedCatalogItems rating tie-breaks by year then release_date", () => {
  const sample = [
    { id: 1, imdb_rating: 8.5, release_year: 2026, release_date: "2026-02-10" },
    { id: 2, imdb_rating: 8.5, release_year: 2026, release_date: "2026-09-14" },
    { id: 3, imdb_rating: 8.5, release_year: 2025, release_date: "2025-12-31" },
  ];
  assert.deepEqual(sortCombinedCatalogItems(sample, "rating").map((x) => x.id), [2, 1, 3]);
});

test("catalog card, hero, and media detail pages render formatted release date", () => {
  const here = path.dirname(fileURLToPath(import.meta.url));
  const files = [
    path.join(here, "..", "components", "catalog", "MovieCard.tsx"),
    path.join(here, "..", "components", "home", "HeroCarousel.tsx"),
    path.join(here, "..", "app", "movie", "[code]", "page.tsx"),
    path.join(here, "..", "app", "series", "[id]", "page.tsx"),
  ];
  for (const f of files) {
    const src = fs.readFileSync(f, "utf8");
    assert.match(src, /formatReleaseDateUz/);
    assert.match(src, /release_date/);
  }
});
