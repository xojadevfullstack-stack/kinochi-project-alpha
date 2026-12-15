import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const websiteDir = path.join(here, "..");

test("fetchApi only resolves adult cookie when endpoint supports include_adult", () => {
  const apiSrc = fs.readFileSync(path.join(websiteDir, "lib", "api.ts"), "utf8");
  assert.match(apiSrc, /shouldAppendIncludeAdult|needsIncludeAdult/);
  assert.match(apiSrc, /if\s*\(\s*(?:shouldAppendIncludeAdult|needsIncludeAdult)\(endpoint\)\s*\)/);
});

test("home page slims RSC payloads for MovieCard, Top10PodiumSection, and MediaMarqueeSection", () => {
  const pageSrc = fs.readFileSync(path.join(websiteDir, "app", "page.tsx"), "utf8");
  assert.match(pageSrc, /toSlimCardItem/);
  assert.match(pageSrc, /toMarqueeItem/);
  assert.match(pageSrc, /toTop10Item/);
  assert.match(pageSrc, /sortedRecentItems\.slice\(0,\s*36\)\.map\(toMarqueeItem\)/);
});
