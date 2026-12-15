import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const websiteDir = path.join(here, "..");

test("movie and series detail pages fetch data, credits, and publicConfig in parallel via Promise.all", () => {
  const movieSrc = fs.readFileSync(path.join(websiteDir, "app", "movie", "[code]", "page.tsx"), "utf8");
  const seriesSrc = fs.readFileSync(path.join(websiteDir, "app", "series", "[id]", "page.tsx"), "utf8");

  assert.match(movieSrc, /Promise\.all\(\[/);
  assert.match(movieSrc, /prefetchedCredits/);
  assert.match(seriesSrc, /Promise\.all\(\[/);
  assert.match(seriesSrc, /prefetchedCredits/);
});
