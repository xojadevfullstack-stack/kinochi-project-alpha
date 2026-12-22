import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const websiteRoot = path.resolve(__dirname, "..");

function readRel(relPath) {
  return fs.readFileSync(path.join(websiteRoot, relPath), "utf8");
}

test("User-facing website pages and cards do not import or render SourceBadge", () => {
  const targets = [
    "components/catalog/MovieCard.tsx",
    "app/movie/[code]/page.tsx",
    "app/series/[id]/page.tsx",
  ];

  for (const file of targets) {
    const src = readRel(file);
    assert.doesNotMatch(
      src,
      /SourceBadge/,
      `${file} must not import or render SourceBadge`
    );
  }
});

test("SourceBadge component is removed from user-facing website components", () => {
  assert.equal(
    fs.existsSync(path.join(websiteRoot, "components/SourceBadge.tsx")),
    false,
    "website/components/SourceBadge.tsx should be removed"
  );
});

test("Home slim card mapper does not forward source branding fields to UI cards", () => {
  const pageSrc = readRel("app/page.tsx");
  assert.doesNotMatch(
    pageSrc,
    /source_type|custom_source_name|custom_source_logo/,
    "website/app/page.tsx should not pass source branding props to MovieCard"
  );
});
