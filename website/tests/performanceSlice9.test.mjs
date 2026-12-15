import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const websiteDir = path.join(here, "..");

test("RootLayout, /movies, and /series do not make unused fetchApi('/pages') calls", () => {
  const layoutSrc = fs.readFileSync(path.join(websiteDir, "app", "layout.tsx"), "utf8");
  const moviesSrc = fs.readFileSync(path.join(websiteDir, "app", "movies", "page.tsx"), "utf8");
  const seriesSrc = fs.readFileSync(path.join(websiteDir, "app", "series", "page.tsx"), "utf8");

  assert.doesNotMatch(layoutSrc, /fetchApi\("\/pages"\)/);
  assert.doesNotMatch(moviesSrc, /fetchApi\("\/pages"\)/);
  assert.doesNotMatch(seriesSrc, /fetchApi\("\/pages"\)/);
});
