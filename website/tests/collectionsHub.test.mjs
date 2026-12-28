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
