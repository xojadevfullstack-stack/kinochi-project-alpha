import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const websiteRoot = path.resolve(__dirname, "..");

test("AnticipatedPremieresSection (Tez kunda) renders prev/next arrows via HomeCarouselRow", () => {
  const src = fs.readFileSync(
    path.join(websiteRoot, "components/home/AnticipatedPremieresSection.tsx"),
    "utf8"
  );
  assert.match(src, /import HomeCarouselRow from "\.\/HomeCarouselRow"/);
  assert.match(src, /<HomeCarouselRow/);
  assert.match(src, /showArrows/);
  assert.match(src, /rightHref=\{hideViewAll \? undefined : "\/premieres"\}/);
});
