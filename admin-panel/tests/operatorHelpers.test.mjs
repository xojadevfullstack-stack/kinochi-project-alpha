import test from "node:test";
import assert from "node:assert/strict";

import {
  filterNavSectionsForMode,
  inferAutoTaxonomy,
  resolveMovieNextStep,
  buildBatchEpisodeNumbers,
} from "../lib/operatorHelpers.mjs";

test("filterNavSectionsForMode keeps only safe operator sections in simple mode", () => {
  const sections = [
    {
      title: null,
      items: [
        { name: "Dashboard", href: "/", icon: "dashboard" },
        { name: "Analitika & TMDb", href: "/analytics", icon: "analytics" },
      ],
    },
    {
      title: "Media & Katalog",
      items: [
        { name: "Kinolar", href: "/movies", icon: "movie" },
        { name: "Seriallar", href: "/series", icon: "live_tv" },
        { name: "Xronologiyalar", href: "/collections", icon: "auto_awesome_motion" },
        { name: "Kino So'rovlari", href: "/requests", icon: "add_to_queue" },
      ],
    },
    {
      title: "Avtomatizatsiya",
      items: [
        { name: "Parser & Grabber", href: "/scraper", icon: "smart_toy" },
        { name: "Manbalar", href: "/sources", icon: "source" },
      ],
    },
  ];

  const simple = filterNavSectionsForMode(sections, true);
  const simpleHrefs = simple.flatMap((s) => s.items.map((i) => i.href));
  assert.deepEqual(simpleHrefs, ["/", "/movies", "/series", "/collections", "/requests"]);
  assert.equal(simple.length, 2);

  const pro = filterNavSectionsForMode(sections, false);
  const proHrefs = pro.flatMap((s) => s.items.map((i) => i.href));
  assert.equal(proHrefs.includes("/scraper"), true);
  assert.equal(proHrefs.includes("/analytics"), true);
});

test("inferAutoTaxonomy selects anime/cartoon/dorama page and matching categories cleanly", () => {
  const categories = [
    { id: 1, name: "Jangari" },
    { id: 2, name: "Anime" },
    { id: 22, name: "Animatsiya" },
    { id: 35, name: "Fantastika" },
    { id: 40, name: "Doramalar" },
  ];
  const pages = [
    { id: 1, title: "Anime", slug: "anime" },
    { id: 4, title: "Kinolar", slug: "kinolar" },
    { id: 8, title: "Multfilmlar", slug: "multfilm" },
    { id: 9, title: "Doramalar", slug: "doramalar" },
  ];

  const animeRes = inferAutoTaxonomy(
    {
      original_language: "ja",
      tmdb_genre_ids: [16, 28],
      genres: "Animation, Action",
      suggested_category_ids: [2, 1],
    },
    categories,
    pages,
    "movie"
  );
  assert.deepEqual(animeRes.category_ids, [2, 1]);
  assert.deepEqual(animeRes.page_ids, [1]);

  const cartoonRes = inferAutoTaxonomy(
    {
      original_language: "en",
      tmdb_genre_ids: [16],
      genres: "Animation",
      suggested_category_ids: [],
    },
    categories,
    pages,
    "movie"
  );
  assert.equal(cartoonRes.category_ids.includes(22), true);
  assert.deepEqual(cartoonRes.page_ids, [8]);

  const doramaRes = inferAutoTaxonomy(
    {
      original_language: "ko",
      tmdb_genre_ids: [18],
      genres: "Drama",
      suggested_category_ids: [],
    },
    categories,
    pages,
    "tv"
  );
  assert.equal(doramaRes.category_ids.includes(40), true);
  assert.deepEqual(doramaRes.page_ids, [9]);

  const extCategories = [
    ...categories,
    { id: 37, name: "Hind kinolari" },
    { id: 38, name: "Turk kinolari" },
    { id: 39, name: "Turk seriallari" },
  ];
  const trMovie = inferAutoTaxonomy(
    { original_language: "tr", tmdb_genre_ids: [18], genres: "Drama", suggested_category_ids: [] },
    extCategories,
    pages,
    "movie"
  );
  assert.equal(trMovie.category_ids.includes(38), true);
  assert.equal(trMovie.category_ids.includes(39), false);

  const trSeries = inferAutoTaxonomy(
    { original_language: "tr", tmdb_genre_ids: [18], genres: "Drama", suggested_category_ids: [] },
    extCategories,
    pages,
    "tv"
  );
  assert.equal(trSeries.category_ids.includes(39), true);
  assert.equal(trSeries.category_ids.includes(38), false);

  const inMovie = inferAutoTaxonomy(
    { original_language: "hi", tmdb_genre_ids: [28], genres: "Action", suggested_category_ids: [] },
    extCategories,
    pages,
    "movie"
  );
  assert.equal(inMovie.category_ids.includes(37), true);

  const inCountryMovie = inferAutoTaxonomy(
    { original_language: "en", production_country_codes: ["IN"], genres: "Drama", suggested_category_ids: [] },
    extCategories,
    pages,
    "movie"
  );
  assert.equal(inCountryMovie.category_ids.includes(37), true);
});

test("resolveMovieNextStep highlights missing video or missing topic clearly", () => {
  assert.equal(
    resolveMovieNextStep({ has_video: false, source_topic_id: null, publish_status: "pending" }).action,
    "upload_video"
  );
  assert.equal(
    resolveMovieNextStep({ has_video: true, source_topic_id: null, publish_status: "pending" }).action,
    "open_topic"
  );
  assert.equal(
    resolveMovieNextStep({ has_video: true, source_topic_id: 123, publish_status: "published" }).action,
    "ready"
  );
});

test("buildBatchEpisodeNumbers skips existing numbers and clamps range safely", () => {
  assert.deepEqual(buildBatchEpisodeNumbers(1, 5, [2, 4]), [1, 3, 5]);
  assert.deepEqual(buildBatchEpisodeNumbers(5, 2, []), []);
  assert.deepEqual(buildBatchEpisodeNumbers(0, 3, [1]), [2, 3]);
});
