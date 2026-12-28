import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

const ROOT = path.resolve(import.meta.dirname, "..");

test("CollectionsClientView renders category hub cards on root and portrait cards for people", () => {
  const src = fs.readFileSync(path.join(ROOT, "components/CollectionsClientView.tsx"), "utf8");
  assert.match(src, /PersonCollectionCard/);
  assert.match(src, /ThemedCollectionCard/);
  assert.match(src, /href=\{`\/collections\?type=\$\{cat\.id\}`\}/);
  assert.doesNotMatch(src, /amber-|yellow-/);
});

test("PersonCollectionCard uses circular portrait with object-top and Cinematic Red", () => {
  const src = fs.readFileSync(path.join(ROOT, "components/catalog/PersonCollectionCard.tsx"), "utf8");
  assert.match(src, /rounded-full/);
  assert.match(src, /object-cover object-top/);
  assert.doesNotMatch(src, /amber-|yellow-/);
});

test("collections page passes searchParams.type into CollectionsClientView", () => {
  const src = fs.readFileSync(path.join(ROOT, "app/collections/page.tsx"), "utf8");
  assert.match(src, /initialCategory=\{initialCategory\}/);
  assert.match(src, /searchParams\?: \{ type\?: string \}/);
});

test("collection detail page compacts hero and removes duplicate SubscribeButton", () => {
  const src = fs.readFileSync(path.join(ROOT, "app/collections/[slug]/page.tsx"), "utf8");
  assert.doesNotMatch(src, /SubscribeButton/);
  assert.match(src, /flex-row items-center/);
});

test("CollectionTimelineView limits toggles to chronology and renders 2-col ordered grid with curved SVG arrows", () => {
  const src = fs.readFileSync(path.join(ROOT, "components/CollectionTimelineView.tsx"), "utf8");
  assert.match(src, /\{isChronology && \(/);
  assert.match(src, /grid grid-cols-2/);
  assert.match(src, /OrderedFlowArrows/);
  assert.doesNotMatch(src, /arrow_downward/);
  assert.doesNotMatch(src, /amber-|yellow-/);

  const arrowSrc = fs.readFileSync(path.join(ROOT, "components/catalog/OrderedFlowArrows.tsx"), "utf8");
  assert.match(arrowSrc, /<svg/);
  assert.match(arrowSrc, /seq-flow-arrow/);
  assert.match(arrowSrc, /#E50914/);
  assert.doesNotMatch(arrowSrc, /amber-|yellow-/);
});

test("HomeCollectionsRow matches 2.5-card mobile layout without fixed 160px fan-stack overflow", () => {
  const src = fs.readFileSync(path.join(ROOT, "components/home/HomeCollectionsRow.tsx"), "utf8");
  assert.match(src, /w-\[calc\(\(100%-12px\)\/2\.5\)\]/);
  assert.doesNotMatch(src, /className="fan-stack"/);
  assert.doesNotMatch(src, /amber-|yellow-/);
});
