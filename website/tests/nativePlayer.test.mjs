import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

const ROOT = path.resolve(import.meta.dirname, "..");

test("WebVideoPlayerModal uses custom native controls without browser controls attribute or yellow", () => {
  const modalPath = path.join(ROOT, "components/media/WebVideoPlayerModal.tsx");
  const modalSrc = fs.readFileSync(modalPath, "utf8");

  assert.doesNotMatch(modalSrc, /<video[^>]*\bcontrols\b/s, "must not use raw browser controls");
  assert.doesNotMatch(modalSrc, /amber-|rating-gold|yellow-/i, "Cinematic Red law: no yellow/amber");
  assert.match(modalSrc, /#E50914/, "must use Primary Red #E50914");
  assert.match(modalSrc, /VideoPlayerControls/, "must compose custom VideoPlayerControls");
  assert.match(modalSrc, /getPlaybackProgress/, "must restore saved playback progress");
  assert.match(modalSrc, /savePlaybackProgress/, "must persist playback progress");
  assert.match(modalSrc, /ArrowLeft/, "must support ArrowLeft seek shortcut");
  assert.match(modalSrc, /ArrowRight/, "must support ArrowRight seek shortcut");
  assert.match(modalSrc, /onNextEpisode/, "must support next episode callback");
  assert.match(modalSrc, /openTelegramUrl/, "must retain Telegram fallback");
});

test("VideoPlayerControls exists with seek, speed, PiP, fullscreen and Cinematic Red styling", () => {
  const controlsPath = path.join(ROOT, "components/media/VideoPlayerControls.tsx");
  assert.equal(fs.existsSync(controlsPath), true, "VideoPlayerControls.tsx must exist");
  const src = fs.readFileSync(controlsPath, "utf8");

  assert.doesNotMatch(src, /amber-|rating-gold|yellow-/i, "Cinematic Red law: no yellow/amber");
  assert.match(src, /#E50914/, "must use Primary Red #E50914");
  assert.match(src, /PLAYBACK_SPEEDS/, "must render speed selector from PLAYBACK_SPEEDS");
  assert.match(src, /onSeekBy/, "must provide +/-10s seek buttons");
  assert.match(src, /onTogglePiP/, "must provide PiP toggle");
  assert.match(src, /onToggleFullscreen/, "must provide fullscreen toggle");
  assert.match(src, /onNextEpisode/, "must provide next episode trigger");
});

test("SeasonEpisodesSection wires nextEpisodeLabel and onNextEpisode to WebVideoPlayerModal", () => {
  const sectionPath = path.join(ROOT, "components/media/SeasonEpisodesSection.tsx");
  const src = fs.readFileSync(sectionPath, "utf8");

  assert.match(src, /nextEpisodeLabel/, "must pass nextEpisodeLabel");
  assert.match(src, /onNextEpisode/, "must pass onNextEpisode");
});

test("WebPlayerComingSoonNotice is shown as an inline player section on movie and series pages when streamEnabled is false", () => {
  const noticePath = path.join(ROOT, "components/media/WebPlayerComingSoonNotice.tsx");
  assert.equal(fs.existsSync(noticePath), true, "WebPlayerComingSoonNotice.tsx must exist");
  const noticeSrc = fs.readFileSync(noticePath, "utf8");
  assert.doesNotMatch(noticeSrc, /amber-|rating-gold|yellow-/i, "Cinematic Red law: no yellow/amber");
  assert.doesNotMatch(noticeSrc, /createPortal|fixed inset-0/i, "must be inline on page, not a modal");
  assert.match(noticeSrc, /aspect-video/i, "must render a visible 16:9 player frame");
  assert.match(noticeSrc, /ishlab chiqish jarayonida/i, "must state web player is under development");
  assert.match(noticeSrc, /#E50914/, "must use Primary Red #E50914");

  const movieSrc = fs.readFileSync(path.join(ROOT, "app/movie/[code]/page.tsx"), "utf8");
  const seriesSrc = fs.readFileSync(path.join(ROOT, "app/series/[id]/page.tsx"), "utf8");
  assert.match(movieSrc, /!streamEnabled[\s\S]{0,120}WebPlayerComingSoonNotice/);
  assert.match(seriesSrc, /!streamEnabled[\s\S]{0,120}WebPlayerComingSoonNotice/);

  const helpersSrc = fs.readFileSync(path.join(ROOT, "lib/streamHelpers.mjs"), "utf8");
  assert.match(helpersSrc, /ishlab chiqilmoqda|ishlab chiqish jarayonida/i);
});
