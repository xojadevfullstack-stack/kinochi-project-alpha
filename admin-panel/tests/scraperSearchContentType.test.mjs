import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";

test("scraper TMDb search forwards content_type for series/dorama/anime", () => {
  const scraperPath = path.resolve(process.cwd(), "admin-panel/app/scraper/page.tsx");
  const src = fs.readFileSync(scraperPath, "utf8");
  assert.match(
    src,
    /\/content-lookup\/search\?q=\$\{encodeURIComponent\(tmdbSearchQuery\.trim\(\)\)\}&content_type=/,
    "handleSearchTmdb must pass content_type so TV series are not defaulted to movie"
  );
  assert.match(src, /editingItem\?\.media_type/);
});
