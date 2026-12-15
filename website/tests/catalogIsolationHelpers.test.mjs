import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  buildCatalogListQuery,
  filterTop10Items,
  getDedicatedTypeRedirectPath,
  isAnimeItem,
  isCartoonItem,
  isDedicatedPagedItem,
  isDoramaItem,
  resolveDynamicPageHref,
  sortCombinedCatalogItems,
} from "../lib/catalogIsolationHelpers.mjs";

test("isAnimeItem detects anime via category, page, genres, or page_slug", () => {
  assert.equal(isAnimeItem({ id: 1, categories: [{ id: 2, name: "Anime" }] }), true);
  assert.equal(isAnimeItem({ id: 2, pages: [{ id: 1, slug: "anime" }] }), true);
  assert.equal(isAnimeItem({ id: 3, genres: "Anime, Jangari" }), true);
  assert.equal(isAnimeItem({ id: 4, page_slug: "anime" }), true);
  assert.equal(isAnimeItem({ id: 5, categories: [{ id: 1, name: "Jangari" }], genres: "Fantastika" }), false);
});

test("isDedicatedPagedItem flags anime, cartoons, doramas, and paged items", () => {
  assert.equal(isDedicatedPagedItem({ id: 10, categories: [{ id: 22, name: "Animatsiya" }] }), true);
  assert.equal(isDedicatedPagedItem({ id: 11, categories: [{ id: 40, name: "Doramalar" }] }), true);
  assert.equal(isDedicatedPagedItem({ id: 12, pages: [{ id: 5, slug: "Dorama" }] }), true);
  assert.equal(isDedicatedPagedItem({ id: 13, categories: [{ id: 1, name: "Jangari" }] }), false);
});

test("getDedicatedTypeRedirectPath routes cross-type filter selections out of /movies and /series", () => {
  assert.equal(
    getDedicatedTypeRedirectPath("/movies", "anime", { year: "2024", genre: "anime" }),
    "/anime?year=2024"
  );
  assert.equal(
    getDedicatedTypeRedirectPath("/series", "anime", { sort: "rating" }),
    "/anime?sort=rating"
  );
  assert.equal(
    getDedicatedTypeRedirectPath("/anime", "movie", { genre: "anime", year: "2023" }),
    "/movies?year=2023"
  );
  // On /catalog, filtering by type stays on /catalog
  assert.equal(getDedicatedTypeRedirectPath("/catalog", "anime", {}), null);
  // Same type on its own page does not redirect
  assert.equal(getDedicatedTypeRedirectPath("/movies", "movie", {}), null);
});

test("buildCatalogListQuery preserves exclude_paged, exclude_anime, category_id, and page_id", () => {
  const qMovies = buildCatalogListQuery("/movies", {
    skip: 36,
    limit: 36,
    genre: "action",
    excludePaged: true,
    excludeAnime: true,
  });
  assert.equal(qMovies, "/movies?skip=36&limit=36&genre=action&exclude_paged=true&exclude_anime=true");

  const qAnime = buildCatalogListQuery("/series", {
    skip: 36,
    limit: 36,
    categoryId: "2",
    sort: "rating",
  });
  assert.equal(qAnime, "/series?skip=36&limit=36&category_id=2&sort=rating");
});

test("sortCombinedCatalogItems orders rating descending then release_year", () => {
  const sorted = sortCombinedCatalogItems(
    [
      { id: 1, imdb_rating: 7.2, release_year: 2024 },
      { id: 2, imdb_rating: 8.9, release_year: 2020 },
      { id: 3, imdb_rating: 8.9, release_year: 2023 },
    ],
    "rating"
  );
  assert.deepEqual(sorted.map((x) => x.id), [3, 2, 1]);
});

test("isDoramaItem and isCartoonItem classify items without leaking anime", () => {
  const animeCartoon = { id: 1, is_series: true, categories: [{ id: 2, name: "Anime" }, { id: 22, name: "Animatsiya" }] };
  const cartoon = { id: 2, is_series: false, code: "m2", categories: [{ id: 22, name: "Animatsiya" }] };
  const dorama = { id: 3, is_series: true, categories: [{ id: 40, name: "Doramalar" }] };
  const mixedAnimeDorama = { id: 4, is_series: true, categories: [{ id: 2, name: "Anime" }, { id: 40, name: "Doramalar" }] };
  assert.equal(isCartoonItem(animeCartoon), false);
  assert.equal(isCartoonItem(cartoon), true);
  assert.equal(isDoramaItem(dorama), true);
  assert.equal(isDoramaItem(mixedAnimeDorama), false);
  assert.equal(isDoramaItem(cartoon), false);
});

test("filterTop10Items isolates movie, series, anime, dorama, and cartoon tabs", () => {
  const sample = [
    { id: 1, code: "m1", is_series: false, categories: [{ id: 1, name: "Jangari" }] },
    { id: 2, is_series: true, categories: [{ id: 1, name: "Jangari" }] },
    { id: 3, code: "m3", is_series: false, categories: [{ id: 2, name: "Anime" }, { id: 22, name: "Animatsiya" }] },
    { id: 4, is_series: true, categories: [{ id: 2, name: "Anime" }, { id: 22, name: "Animatsiya" }] },
    { id: 5, is_series: true, categories: [{ id: 40, name: "Doramalar" }] },
    { id: 6, code: "m6", is_series: false, categories: [{ id: 22, name: "Animatsiya" }] },
  ];

  assert.deepEqual(filterTop10Items(sample, "all").map((x) => x.id), [1, 2, 3, 4, 5, 6]);
  assert.deepEqual(filterTop10Items(sample, "movie").map((x) => x.id), [1]);
  assert.deepEqual(filterTop10Items(sample, "series").map((x) => x.id), [2]);
  assert.deepEqual(filterTop10Items(sample, "anime").map((x) => x.id), [3, 4]);
  assert.deepEqual(filterTop10Items(sample, "dorama").map((x) => x.id), [5]);
  assert.deepEqual(filterTop10Items(sample, "cartoon").map((x) => x.id), [6]);
});

test("sortCombinedCatalogItems defaults to release_year descending while preserving latest", () => {
  const sample = [
    { id: 1, release_year: 2017, created_at: "2026-12-14T00:00:00Z" },
    { id: 2, release_year: 2025, created_at: "2026-12-10T00:00:00Z" },
    { id: 3, release_year: null, created_at: "2026-12-15T00:00:00Z" },
    { id: 4, release_year: 2025, created_at: "2026-12-12T00:00:00Z" },
  ];

  assert.deepEqual(sortCombinedCatalogItems(sample).map((x) => x.id), [4, 2, 1, 3]);
  assert.deepEqual(sortCombinedCatalogItems(sample, "year").map((x) => x.id), [4, 2, 1, 3]);
  assert.deepEqual(sortCombinedCatalogItems(sample, "latest").map((x) => x.id), [3, 1, 4, 2]);
});

test("home page keeps Top10PodiumSection on pre-year sort=latest pool while Hero uses year sort", () => {
  const here = path.dirname(fileURLToPath(import.meta.url));
  const homeSrc = fs.readFileSync(path.join(here, "..", "app", "page.tsx"), "utf8");
  const pagesApiSrc = fs.readFileSync(path.join(here, "..", "..", "backend", "app", "api", "v1", "pages.py"), "utf8");
  assert.match(homeSrc, /top10_global_movies/);
  assert.match(homeSrc, /sortCombinedCatalogItems\(dedupeCatalogItems\(top10RawItems\),\s*"latest"\)/);
  assert.match(pagesApiSrc, /sort="latest"/);
  assert.match(homeSrc, /<Top10PodiumSection items=\{top10Items\}/);
  assert.match(homeSrc, /<HeroCarousel items=\{heroSlides\}/);
});

test("resolveDynamicPageHref maps dedicated section slugs and titles to unified routes", () => {
  assert.equal(resolveDynamicPageHref("anime", "Anime"), "/anime");
  assert.equal(resolveDynamicPageHref("dorama", "Doramalar"), "/doramas");
  assert.equal(resolveDynamicPageHref("doramalar", "Dorama"), "/doramas");
  assert.equal(resolveDynamicPageHref("multfilm", "Multfilm"), "/cartoons");
  assert.equal(resolveDynamicPageHref("multfilmlar", "Multfilmlar"), "/cartoons");
  assert.equal(resolveDynamicPageHref("cartoon", "Animatsiya"), "/cartoons");
  assert.equal(resolveDynamicPageHref("kinolar", "Kinolar"), "/movies");
  assert.equal(resolveDynamicPageHref("seriallar", "Seriallar"), "/series");
  assert.equal(resolveDynamicPageHref("marvel-dc", "Marvel va DC"), "/p/marvel-dc");
});

test("home rows, dynamic page route, and ContinueWatching use dedicated routes and carousel nav", () => {
  const here = path.dirname(fileURLToPath(import.meta.url));
  const homeSrc = fs.readFileSync(path.join(here, "..", "app", "page.tsx"), "utf8");
  const dynSrc = fs.readFileSync(path.join(here, "..", "app", "p", "[slug]", "page.tsx"), "utf8");
  const cwSrc = fs.readFileSync(path.join(here, "..", "components", "home", "ContinueWatchingSection.tsx"), "utf8");
  const navSrc = fs.readFileSync(path.join(here, "..", "components", "home", "HomeCarouselRow.tsx"), "utf8");

  assert.match(homeSrc, /resolveDynamicPageHref/);
  assert.doesNotMatch(homeSrc, /const viewAllHref = isDynamicPage \? `\/p\/\$\{pageSlug\}`/);
  assert.match(homeSrc, /HomeCarouselRow/);
  assert.match(dynSrc, /resolveDynamicPageHref/);
  assert.match(dynSrc, /redirect\(/);
  assert.match(cwSrc, /HomeCarouselRow/);
  assert.match(navSrc, /chevron_left/);
  assert.match(navSrc, /chevron_right/);
});
