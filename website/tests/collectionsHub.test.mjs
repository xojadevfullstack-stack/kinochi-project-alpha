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

test("CollectionTimelineView limits toggles to chronology and renders 2-col ordered grid without SVG arrows", () => {
  const src = fs.readFileSync(path.join(ROOT, "components/CollectionTimelineView.tsx"), "utf8");
  assert.match(src, /\{isChronology && \(/);
  assert.match(src, /grid grid-cols-2/);
  assert.doesNotMatch(src, /OrderedFlowArrows/);
  assert.doesNotMatch(src, /arrow_downward/);
  assert.doesNotMatch(src, /amber-|yellow-/);
});

test("MovieCard uses soft fade without sharp backdrop blur and keeps metadata visible on mobile/touch", () => {
  const src = fs.readFileSync(path.join(ROOT, "components/catalog/MovieCard.tsx"), "utf8");
  assert.match(src, /opacity-100 translate-y-0 lg:opacity-0/);
  assert.match(src, /\[@media\(hover:none\)\]:opacity-100/);
  assert.doesNotMatch(src, /from-black via-black\/95 to-black\/30 backdrop-blur-sm/);
});

test("MediaLoader skeletons match 2-col mobile grid, compact collectionDetail, and real movie/series detail layout", () => {
  const src = fs.readFileSync(path.join(ROOT, "components/ui/MediaLoader.tsx"), "utf8");
  assert.match(src, /variant === "collectionDetail"/);
  assert.match(src, /aspect-video w-full rounded-xl/);
  assert.match(src, /flex flex-col md:flex-row items-center/);
  assert.doesNotMatch(src, /grid grid-cols-3/);
  const colLoad = fs.readFileSync(path.join(ROOT, "app/collections/[slug]/loading.tsx"), "utf8");
  assert.match(colLoad, /To'plam yuklanmoqda/);
  assert.match(colLoad, /collectionDetail/);
});

test("HomeCollectionsRow matches 2.5-card mobile layout without fixed 160px fan-stack overflow", () => {
  const src = fs.readFileSync(path.join(ROOT, "components/home/HomeCollectionsRow.tsx"), "utf8");
  assert.match(src, /w-\[calc\(\(100%-12px\)\/2\.5\)\]/);
  assert.doesNotMatch(src, /className="fan-stack"/);
  assert.doesNotMatch(src, /amber-|yellow-/);
  assert.doesNotMatch(src, /kolleksiya/i);
});

test("navigation, breadcrumbs, collections and home rows use unified plural Uzbek labels", () => {
  const subtabs = fs.readFileSync(path.join(ROOT, "components/SubheaderTabs.tsx"), "utf8");
  assert.match(subtabs, /label: "To'plamlar"/);
  assert.doesNotMatch(subtabs, /Xronologiyalar/);

  const crumbs = fs.readFileSync(path.join(ROOT, "lib/breadcrumbHelpers.mjs"), "utf8");
  assert.match(crumbs, /collections: "To'plamlar"/);

  const colPage = fs.readFileSync(path.join(ROOT, "app/collections/page.tsx"), "utf8");
  assert.doesNotMatch(colPage, /Kolleksiyalar/i);

  const homePage = fs.readFileSync(path.join(ROOT, "app/page.tsx"), "utf8");
  assert.match(homePage, /anime: "Animelar"/);
  assert.match(homePage, /multfilm: "Multfilmlar"/);

  const animePage = fs.readFileSync(path.join(ROOT, "app/anime/page.tsx"), "utf8");
  assert.match(animePage, /<span>Animelar<\/span>/);
});
