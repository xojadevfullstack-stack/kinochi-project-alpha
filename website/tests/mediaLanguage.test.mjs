import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";

import { summarizeMediaLanguages } from "../lib/mediaLanguage.mjs";

test("summarizeMediaLanguages returns ordered UZ/RU/EN codes and best quality", () => {
  assert.deepEqual(summarizeMediaLanguages([]), { codes: [], bestQuality: null, isLeakQuality: false });
  assert.deepEqual(summarizeMediaLanguages(undefined), { codes: [], bestQuality: null, isLeakQuality: false });

  const mixed = summarizeMediaLanguages([
    { language: "Inglizcha", quality: "720p" },
    { language: "O'zbekcha", quality: "1080p" },
    { language: "Ruscha", quality: "TS" },
    { language: "O'zbekcha", quality: "480p" },
  ]);
  assert.deepEqual(mixed.codes, ["UZ", "RU", "EN"]);
  assert.equal(mixed.bestQuality, "1080p");
  assert.equal(mixed.isLeakQuality, false);

  const leakOnly = summarizeMediaLanguages([{ language: "Ruscha", quality: "TS" }]);
  assert.deepEqual(leakOnly.codes, ["RU"]);
  assert.equal(leakOnly.bestQuality, "TS");
  assert.equal(leakOnly.isLeakQuality, true);
});

test("MovieCard renders language badge without yellow/amber styling", () => {
  const cardPath = path.join(process.cwd(), "website", "components", "catalog", "MovieCard.tsx");
  const src = readFileSync(cardPath, "utf8");
  assert.match(src, /summarizeMediaLanguages/);
  assert.doesNotMatch(src, /bg-amber-|text-amber-|border-amber-|bg-rating-gold/);
});
