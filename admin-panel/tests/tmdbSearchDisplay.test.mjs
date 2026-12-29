import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";

import {
  formatTmdbSearchDisplay,
  checkTmdbTypeMismatch,
} from "../lib/tmdbFormHelpers.mjs";

const ADMIN_ROOT = path.resolve(import.meta.dirname, "..");

test("formatTmdbSearchDisplay prefers title_en and shows RU subtitle when distinct", () => {
  const res = formatTmdbSearchDisplay({
    title: "Человек-паук: Нет пути домой",
    title_en: "Spider-Man: No Way Home",
    original_title: "Spider-Man: No Way Home",
  });
  assert.equal(res.primary, "Spider-Man: No Way Home");
  assert.equal(res.secondary, "Человек-паук: Нет пути домой");
});

test("formatTmdbSearchDisplay avoids duplicate subtitle when titles match", () => {
  const res = formatTmdbSearchDisplay({
    title: "Avatar",
    title_en: "Avatar",
    original_title: "Avatar",
  });
  assert.equal(res.primary, "Avatar");
  assert.equal(res.secondary, null);
});

test("formatTmdbSearchDisplay falls back to original_title before Cyrillic title", () => {
  const res = formatTmdbSearchDisplay({
    title: "Игра в кальмара",
    title_en: null,
    original_title: "Squid Game",
  });
  assert.equal(res.primary, "Squid Game");
  assert.equal(res.secondary, "Игра в кальмара");
});

test("admin TMDb search UIs render formatTmdbSearchDisplay and scraper fixes poster/year/red", () => {
  const movieModal = fs.readFileSync(path.join(ADMIN_ROOT, "components/MovieFormModal.tsx"), "utf8");
  const seriesModal = fs.readFileSync(path.join(ADMIN_ROOT, "components/SeriesFormModal.tsx"), "utf8");
  const scraperPage = fs.readFileSync(path.join(ADMIN_ROOT, "app/scraper/page.tsx"), "utf8");

  assert.match(movieModal, /formatTmdbSearchDisplay/);
  assert.match(seriesModal, /formatTmdbSearchDisplay/);
  assert.match(scraperPage, /formatTmdbSearchDisplay/);
  assert.match(scraperPage, /res\.poster_url/);
  assert.match(scraperPage, /res\.release_year/);
  const tmdbDropdownStart = scraperPage.indexOf("TMDb Search Results Dropdown/List");
  assert.ok(tmdbDropdownStart > -1);
  const tmdbDropdownBlock = scraperPage.slice(tmdbDropdownStart, tmdbDropdownStart + 1800);
  assert.doesNotMatch(tmdbDropdownBlock, /amber-/);
});

test("checkTmdbTypeMismatch flags movie in series modal and series in movie modal", () => {
  const movieInSeries = checkTmdbTypeMismatch(
    { id: 1084244, tmdb_id: 1084244, content_type: "movie" },
    "series"
  );
  assert.equal(movieInSeries.mismatched, true);
  assert.equal(movieInSeries.actualType, "movie");
  assert.match(movieInSeries.message, /1084244/);
  assert.match(movieInSeries.message, /kino/i);
  assert.match(movieInSeries.message, /Kinolar/);

  const seriesInMovie = checkTmdbTypeMismatch(
    { id: 1396, tmdb_id: 1396, content_type: "series" },
    "movie"
  );
  assert.equal(seriesInMovie.mismatched, true);
  assert.equal(seriesInMovie.actualType, "series");
  assert.match(seriesInMovie.message, /1396/);
  assert.match(seriesInMovie.message, /serial/i);
  assert.match(seriesInMovie.message, /Seriallar/);

  const matchingTv = checkTmdbTypeMismatch(
    { id: 1396, content_type: "tv" },
    "series"
  );
  assert.equal(matchingTv.mismatched, false);
  assert.equal(matchingTv.actualType, "series");
  assert.equal(matchingTv.message, null);

  const unknownType = checkTmdbTypeMismatch({ id: 99 }, "movie");
  assert.equal(unknownType.mismatched, false);
  assert.equal(unknownType.actualType, null);
});

test("MovieFormModal and SeriesFormModal guard against TMDb content_type mismatch", () => {
  const movieModal = fs.readFileSync(path.join(ADMIN_ROOT, "components/MovieFormModal.tsx"), "utf8");
  const seriesModal = fs.readFileSync(path.join(ADMIN_ROOT, "components/SeriesFormModal.tsx"), "utf8");

  assert.match(movieModal, /checkTmdbTypeMismatch/);
  assert.match(seriesModal, /checkTmdbTypeMismatch/);
  assert.match(movieModal, /key=\{`\$\{item\.content_type/);
  assert.match(seriesModal, /key=\{`\$\{item\.content_type/);
});
