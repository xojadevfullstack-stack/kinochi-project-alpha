import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

const SECTION_PAGES = [
  "website/app/movies/page.tsx",
  "website/app/series/page.tsx",
  "website/app/anime/page.tsx",
  "website/app/doramas/page.tsx",
  "website/app/cartoons/page.tsx",
];

test("Section pages render UnifiedFilterBar right below search and above HeroCarousel/Top10", () => {
  for (const rel of SECTION_PAGES) {
    const src = fs.readFileSync(path.resolve(rel), "utf8");
    const searchIdx = src.indexOf("<LiveSearch");
    const filterIdx = src.indexOf("<UnifiedFilterBar");
    const heroIdx = src.indexOf("<HeroCarousel");
    const top10Idx = src.indexOf("<Top10PodiumSection");

    assert.ok(searchIdx !== -1, `${rel}: missing <LiveSearch`);
    assert.ok(filterIdx !== -1, `${rel}: missing <UnifiedFilterBar`);
    assert.ok(heroIdx !== -1, `${rel}: missing <HeroCarousel`);
    assert.ok(top10Idx !== -1, `${rel}: missing <Top10PodiumSection`);
    assert.ok(searchIdx < filterIdx, `${rel}: UnifiedFilterBar must appear after LiveSearch`);
    assert.ok(filterIdx < heroIdx, `${rel}: UnifiedFilterBar must appear before HeroCarousel`);
    assert.ok(heroIdx < top10Idx, `${rel}: HeroCarousel must appear before Top10PodiumSection`);
    assert.ok(!src.includes("-mx-gutter"), `${rel}: must not use -mx-gutter inside px-4 md:px-8 (causes mobile overflow)`);
  }
});
