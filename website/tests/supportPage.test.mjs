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

test("NewYearShowcase uses Sovga button linking to /support", () => {
  const showcase = readRel("components/NewYearShowcase.tsx");
  assert.match(showcase, /href="\/support"/);
  assert.match(showcase, /Sovg&apos;a/);
  assert.doesNotMatch(showcase, /href="\/collections"/);
});

test("Support page and SupportClientView render clean Path A (Taps + Stars + native progress bar, no iframe)", async () => {
  const page = readRel("app/support/page.tsx");
  const view = readRel("components/support/SupportClientView.tsx");
  assert.match(page, /fetchApi\("\/support"\)/);
  assert.match(page, /fetchLiveTapsGoal/);
  assert.match(page, /SupportClientView/);
  assert.match(view, /progress_pct/);
  assert.match(view, /current_amount/);
  assert.match(view, /goal_amount/);
  assert.match(view, /telegram_stars_url/);
  assert.match(view, /taps_donate_url/);
  assert.match(view, /https:\/\/taps\.so\/mediaplusofficialbot/);
  assert.doesNotMatch(view, /<iframe/i, "Path A must not embed external Taps OBS iframe");
  assert.doesNotMatch(view, /Karta raqami tez orada/, "Must not render empty card placeholder when Taps handles cards");
  assert.match(view, /dark:/);
  assert.doesNotMatch(view, /PostgreSQL|Redis|Admin Panel|mahalliy server/i, "Must not show developer/admin jargon to regular users");
  assert.doesNotMatch(view, /VNlvPhXiW2xgTOk9dQjE7hEnK4NRSc0mhCbvZ3H4aQk/, "Must never hardcode OBS widget token in repo code");
  assert.doesNotMatch(view, /rating-gold|amber-|yellow-|#FACC15|#F59E0B/i, "Must follow Cinematic Red Design Standard");

  const { parseTapsGoalFromHtml } = await import("../lib/tapsGoal.mjs");
  const escapedRsc = String.raw`\"targetAmount\":1500000,\"currentBalance\":5000,\"progressPercentage\":0.3333333`;
  assert.deepEqual(parseTapsGoalFromHtml(escapedRsc), { currentAmount: 5000, goalAmount: 1500000 });
  assert.equal(parseTapsGoalFromHtml("<html>no match</html>"), null);
});

test("Navbar and Footer expose /support link", () => {
  const navbar = readRel("components/Navbar.tsx");
  const footer = readRel("components/Footer.tsx");
  assert.match(navbar, /href:\s*"\/support"/);
  assert.match(footer, /href="\/support"/);
});

test("Active bot resolver upgrades legacy kinochi_mvp_bot to MediaPlusOfficialBot for Support & Stars links", () => {
  const api = readRel("lib/api.ts");
  const view = readRel("components/support/SupportClientView.tsx");
  assert.match(api, /resolveActiveBotUsername/);
  assert.match(api, /MediaPlusOfficialBot/);
  assert.match(view, /resolveActiveBotUsername/);
});
