import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

const ADMIN_ROOT = path.resolve(import.meta.dirname, "..");

test("analytics page does not import or render SmmPlatformStatsSection", () => {
  const analyticsPath = path.join(ADMIN_ROOT, "app", "analytics", "page.tsx");
  const content = fs.readFileSync(analyticsPath, "utf8");
  assert.equal(content.includes("SmmPlatformStatsSection"), false);
  assert.equal(content.includes("Ijtimoiy Tarmoqlar Statistikasi"), false);
});

test("SmmPlatformStatsSection component file is removed", () => {
  const componentPath = path.join(ADMIN_ROOT, "components", "SmmPlatformStatsSection.tsx");
  assert.equal(fs.existsSync(componentPath), false);
});
