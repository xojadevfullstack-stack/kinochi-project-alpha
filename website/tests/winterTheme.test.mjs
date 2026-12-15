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

test("RootLayout mounts non-blocking WinterAtmosphere overlay", () => {
  const layout = readRel("app/layout.tsx");
  assert.match(layout, /import WinterAtmosphere from "@\/components\/WinterAtmosphere"/);
  assert.match(layout, /<WinterAtmosphere\s*\/>/);
});

test("WinterAtmosphere is pointer-events-none, deterministic, Light/Dark adaptive, and Cinematic Red compliant", () => {
  const src = readRel("components/WinterAtmosphere.tsx");
  assert.match(src, /pointer-events-none/);
  assert.match(src, /aria-hidden="true"/);
  assert.doesNotMatch(src, /Math\.random\s*\(/, "Must avoid Math.random() to prevent SSR hydration mismatch");
  assert.doesNotMatch(src, /rating-gold|amber-|#FACC15|#F59E0B/i, "Must follow Cinematic Red Design Standard (no gold/amber)");
  assert.match(src, /dark:/, "Must adapt snowfall visibility for Light and Dark themes");
});

test("Navbar includes minimal winter frost badge, sidebar winter strip, and Red/Ice garland without gold/amber", () => {
  const navbar = readRel("components/Navbar.tsx");
  assert.match(navbar, /winter-garland-bar/);
  assert.match(navbar, /winter-garland-dot/);
  assert.match(navbar, /winter-sidebar-frost/);
  assert.doesNotMatch(navbar, /rating-gold|amber-/, "Navbar winter accents must not use gold/amber");
});

test("BottomNav and SubheaderTabs include non-blocking winter frost accents without gold/amber", () => {
  const bottomNav = readRel("components/BottomNav.tsx");
  const subTabs = readRel("components/SubheaderTabs.tsx");
  assert.match(bottomNav, /winter-bottomnav-frost/);
  assert.match(bottomNav, /winter-garland-dot/);
  assert.match(bottomNav, /pointer-events-none/);
  assert.match(subTabs, /winter-subtabs-frost/);
  assert.doesNotMatch(bottomNav, /rating-gold|amber-/, "BottomNav winter accents must not use gold/amber");
  assert.doesNotMatch(subTabs, /rating-gold|amber-/, "SubheaderTabs winter accents must not use gold/amber");
});

test("Movie and series detail hero (HeroTrailerBackdrop), HeroCarousel, and Footer include winter frost atmosphere", () => {
  const heroBackdrop = readRel("components/media/HeroTrailerBackdrop.tsx");
  const heroCarousel = readRel("components/home/HeroCarousel.tsx");
  const footer = readRel("components/Footer.tsx");
  assert.match(heroBackdrop, /winter-hero-frost/);
  assert.match(heroBackdrop, /winter-snow-layer/);
  assert.match(heroBackdrop, /pointer-events-none/);
  assert.match(heroCarousel, /winter-hero-frost/);
  assert.match(footer, /winter-footer-frost/);
  assert.doesNotMatch(heroBackdrop, /rating-gold|amber-/, "HeroTrailerBackdrop winter accents must not use gold/amber");
});

test("NewYearShowcase provides archa, qorbola, sovgalar, oyinchoqlar, and live New Year countdown without gold or mock promos", () => {
  const showcase = readRel("components/NewYearShowcase.tsx");
  assert.match(showcase, /ChristmasTreeSvg/);
  assert.match(showcase, /SnowmanSvg/);
  assert.match(showcase, /GiftBoxesSvg/);
  assert.match(showcase, /HangingOrnaments/);
  assert.match(showcase, /Yangi yilgacha/i);
  assert.doesNotMatch(showcase, /rating-gold|amber-|yellow-|#FACC15|#F59E0B/i, "Must follow Cinematic Red Design Standard (no gold/amber/yellow)");
  assert.doesNotMatch(showcase, /bepul vip|promo kod|chegirma/i, "Must not invent fake promos/subscriptions");
});

test("Home page and Sidebar mount NewYearShowcase", () => {
  const home = readRel("app/page.tsx");
  const navbar = readRel("components/Navbar.tsx");
  assert.match(home, /NewYearShowcase/);
  assert.match(navbar, /NewYearShowcase/);
});

test("NewYearShowcase and WinterAtmosphere stay compact on mobile viewports", () => {
  const showcase = readRel("components/NewYearShowcase.tsx");
  const atmosphere = readRel("components/WinterAtmosphere.tsx");
  assert.match(showcase, /hidden sm:block/, "Long subtitle must hide on narrow mobile screens");
  assert.match(showcase, /hidden sm:inline-flex/, "Extra badge must hide on narrow mobile screens");
  assert.match(showcase, /min-w-\[38px\]\s+sm:min-w-\[54px\]/, "Countdown tiles must compact on mobile");
  assert.match(atmosphere, /hidden sm:block/, "Mobile must trim half of snowflakes and hero corner clutter");
});

test("globals.css defines winter animations and disables snowfall on low-end and reduced-motion devices", () => {
  const css = readRel("app/globals.css");
  assert.match(css, /@keyframes winter-fall/);
  assert.match(css, /@keyframes winter-twinkle/);
  assert.match(css, /@keyframes winter-sway/);
  assert.match(css, /html\.low-end-device[\s\S]*?\.winter-snow-layer/);
  assert.match(css, /prefers-reduced-motion:\s*reduce[\s\S]*?\.winter-snow-layer/);
});
