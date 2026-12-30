import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  YEAR_REVIEW_STORAGE_KEY,
  buildYearReviewShareText,
  isPreviewQuery,
  shouldAutoOpenYearReview,
} from "../components/year-review/yearReviewHelpers.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const websiteRoot = path.resolve(__dirname, "..");

function readRel(relPath) {
  return fs.readFileSync(path.join(websiteRoot, relPath), "utf8");
}

test("shouldAutoOpenYearReview stays locked before New Year and opens once after unlock", () => {
  assert.equal(
    shouldAutoOpenYearReview({ unlocked: false, auto_open: false }, { alreadyDone: false, preview: false }),
    false
  );
  assert.equal(
    shouldAutoOpenYearReview({ unlocked: true, auto_open: true }, { alreadyDone: false, preview: false }),
    true
  );
  assert.equal(
    shouldAutoOpenYearReview({ unlocked: true, auto_open: true }, { alreadyDone: true, preview: false }),
    false
  );
  assert.equal(
    shouldAutoOpenYearReview({ unlocked: true, auto_open: false }, { alreadyDone: false, preview: false }),
    false
  );
  assert.equal(
    shouldAutoOpenYearReview({ unlocked: true, auto_open: false }, { alreadyDone: true, preview: true }),
    true
  );
  assert.equal(
    shouldAutoOpenYearReview({ unlocked: false, auto_open: false }, { alreadyDone: false, preview: true }),
    false
  );
});

test("isPreviewQuery and buildYearReviewShareText work cleanly", () => {
  assert.equal(isPreviewQuery("?sarhisob_preview=1"), true);
  assert.equal(isPreviewQuery("?tab=history"), false);
  assert.equal(isPreviewQuery(""), false);
  assert.equal(YEAR_REVIEW_STORAGE_KEY, "mediaplus_year_review_2026_done");

  const personalText = buildYearReviewShareText({
    year: 2026,
    mode: "personal",
    personal: { total_items: 148, min_hours: 186 },
  });
  assert.match(personalText, /148/);
  assert.match(personalText, /2027-yil muborak/);

  const guestText = buildYearReviewShareText({
    year: 2026,
    mode: "guest",
    platform: { added_total: 477 },
  });
  assert.match(guestText, /477/);
});

test("YearReviewModal keeps v1 approved design, lock behavior, pure Uzbek text, and IMDb-only gold", () => {
  const modal = readRel("components/year-review/YearReviewModal.tsx");
  assert.match(modal, /preserve-white/, "Must preserve white text inside dark modal when Light Mode is active");
  assert.match(modal, /#E50914/, "Must use Primary Red #E50914");
  assert.match(modal, /\$\{year\}-yil sarhisobi/i, "Must use pure Uzbek title");
  assert.doesNotMatch(modal, /\bitogi\b/i, "Must not use Russian word 'itogi'");
  assert.match(modal, /nudgeLock/, "Must block clicking backdrop or Escape until completed");
  assert.match(modal, /fireworksCanvas|canvasRef/i, "Must include Canvas 2D fireworks");
  assert.match(modal, /odometer/i, "Must include 2026->2027 odometer roll animation");
  assert.match(modal, /prefers-reduced-motion/, "Must respect reduced-motion preference");
});

test("RootLayout mounts YearReviewGate inside AuthProvider", () => {
  const layout = readRel("app/layout.tsx");
  assert.match(layout, /import YearReviewGate from "@\/components\/year-review\/YearReviewGate"/);
  assert.match(layout, /<YearReviewGate\s*\/>/);
});
