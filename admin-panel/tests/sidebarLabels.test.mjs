import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const adminDir = path.join(here, "..");

test("Sidebar labels /channels as Majburiy Obuna instead of Doner Kanallar and links /donor-channels", () => {
  const sidebarSrc = fs.readFileSync(path.join(adminDir, "components", "Sidebar.tsx"), "utf8");
  assert.doesNotMatch(sidebarSrc, /["']Doner Kanallar["']/);
  assert.match(sidebarSrc, /name:\s*["']Majburiy Obuna["']\s*,\s*href:\s*["']\/channels["']/);
  assert.match(sidebarSrc, /name:\s*["']Donor Kanallar["']\s*,\s*href:\s*["']\/donor-channels["']/);
});

test("Donor Kanallar admin page supports CRUD, probe, dry-run/live scan with Cinematic Red UI", () => {
  const pageSrc = fs.readFileSync(path.join(adminDir, "app", "donor-channels", "page.tsx"), "utf8");
  assert.match(pageSrc, /\/donor-channels/);
  assert.match(pageSrc, /\/donor-channels\/activity/);
  assert.match(pageSrc, /\/probe/);
  assert.match(pageSrc, /\/scan/);
  assert.match(pageSrc, /bg-cyan-/);
  assert.match(pageSrc, /updated_at/);
  assert.match(pageSrc, /handleUpdateHint/);
  assert.doesNotMatch(pageSrc, /rating-gold|amber-/);

  const dashSrc = fs.readFileSync(path.join(adminDir, "app", "page.tsx"), "utf8");
  assert.match(dashSrc, /is_donor/);
  assert.match(dashSrc, /donor_activity/);
  assert.match(dashSrc, /updated_at/);
  assert.match(dashSrc, /bg-cyan-/);
  assert.doesNotMatch(dashSrc, /rating-gold|amber-|#F5C518/i);
});
