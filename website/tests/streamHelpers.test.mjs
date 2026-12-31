import test from "node:test";
import assert from "node:assert/strict";

import {
  getStreamableTranslations,
  buildStreamSignEndpoint,
  mapStreamErrorToUzbek,
  saveContinueWatching,
  formatPlaybackTime,
  clampSeekTime,
  buildPlaybackKey,
  savePlaybackProgress,
  getPlaybackProgress,
  clearPlaybackProgress,
  PLAYBACK_SPEEDS,
} from "../lib/streamHelpers.mjs";

test("getStreamableTranslations filters only items with valid id and storage_channel_message_id", () => {
  const input = [
    { id: 1, language: "O'zbekcha", storage_channel_message_id: 501 },
    { id: 2, language: "Ruscha", storage_channel_message_id: null },
    { id: 3, language: "  ", storage_channel_message_id: 502 },
    { id: null, language: "Inglizcha", storage_channel_message_id: 503 },
    { id: 4, language: "HD Dublyaj", storage_channel_message_id: 0 },
  ];
  const out = getStreamableTranslations(input);
  assert.deepEqual(out, [
    { id: 1, language: "O'zbekcha", storage_channel_message_id: 501 },
    { id: 3, language: "Asl / Dublyaj", storage_channel_message_id: 502 },
  ]);
  assert.deepEqual(getStreamableTranslations(null), []);
});

test("buildStreamSignEndpoint constructs clean query string", () => {
  assert.equal(
    buildStreamSignEndpoint("movie", 12),
    "/stream/url?media_type=movie&translation_id=12"
  );
  assert.equal(
    buildStreamSignEndpoint("episode", "44"),
    "/stream/url?media_type=episode&translation_id=44"
  );
});

test("mapStreamErrorToUzbek maps 503, 404, and codec/playback failures cleanly", () => {
  assert.match(mapStreamErrorToUzbek(503), /sozlanmoqda|Telegram/i);
  assert.match(mapStreamErrorToUzbek(404), /topilmadi|Telegram/i);
  assert.match(mapStreamErrorToUzbek("codec"), /format|Telegram/i);
});

test("saveContinueWatching deduplicates by id, caps at 10 items, and preserves newest first", () => {
  const mem = new Map();
  const fakeStorage = {
    getItem: (k) => mem.get(k) ?? null,
    setItem: (k, v) => mem.set(k, String(v)),
  };

  for (let i = 1; i <= 11; i += 1) {
    saveContinueWatching({ id: i, title: `Item ${i}`, type: "episode" }, fakeStorage);
  }
  saveContinueWatching({ id: 5, title: "Item 5 Updated", type: "episode" }, fakeStorage);

  const saved = JSON.parse(mem.get("mediaplus_continue_watching"));
  assert.equal(saved.length, 10);
  assert.equal(saved[0].id, 5);
  assert.equal(saved[0].title, "Item 5 Updated");
  assert.equal(saved.filter((x) => x.id === 5).length, 1);
});

test("getStreamableTranslations sorts by part_number and labels parts", () => {
  const out = getStreamableTranslations([
    { id: 20, language: "O'zbekcha", part_number: 2, storage_channel_message_id: 602 },
    { id: 10, language: "1-qism (720p)", part_number: 1, storage_channel_message_id: 601 },
  ]);
  assert.deepEqual(out, [
    { id: 10, language: "1-qism (720p)", part_number: 1, storage_channel_message_id: 601 },
    { id: 20, language: "2-qism · O'zbekcha", part_number: 2, storage_channel_message_id: 602 },
  ]);
});

test("formatPlaybackTime and clampSeekTime handle edge cases safely", () => {
  assert.equal(formatPlaybackTime(0), "0:00");
  assert.equal(formatPlaybackTime(-5), "0:00");
  assert.equal(formatPlaybackTime(Number.NaN), "0:00");
  assert.equal(formatPlaybackTime(65), "1:05");
  assert.equal(formatPlaybackTime(3661), "1:01:01");

  assert.equal(clampSeekTime(-10, 120), 0);
  assert.equal(clampSeekTime(150, 120), 120);
  assert.equal(clampSeekTime(45, 120), 45);
  assert.equal(clampSeekTime(45, 0), 45);
  assert.deepEqual(PLAYBACK_SPEEDS, [0.75, 1, 1.25, 1.5, 2]);
});

test("playback progress persists, ignores <5s, clears near end, and caps at 100 entries", () => {
  const mem = new Map();
  const fakeStorage = {
    getItem: (k) => mem.get(k) ?? null,
    setItem: (k, v) => mem.set(k, String(v)),
  };

  const key = buildPlaybackKey("movie", 42);
  assert.equal(key, "movie:42");

  savePlaybackProgress(key, 3, 600, fakeStorage);
  assert.equal(getPlaybackProgress(key, fakeStorage), 0);

  savePlaybackProgress(key, 125.7, 600, fakeStorage);
  assert.equal(getPlaybackProgress(key, fakeStorage), 125);

  // Near completion (>= 95%) clears saved position
  savePlaybackProgress(key, 580, 600, fakeStorage);
  assert.equal(getPlaybackProgress(key, fakeStorage), 0);

  savePlaybackProgress("episode:9", 90, 1200, fakeStorage);
  clearPlaybackProgress("episode:9", fakeStorage);
  assert.equal(getPlaybackProgress("episode:9", fakeStorage), 0);

  for (let i = 1; i <= 105; i += 1) {
    savePlaybackProgress(`movie:${i}`, 30, 600, fakeStorage);
  }
  const raw = JSON.parse(mem.get("mediaplus_playback_progress"));
  assert.equal(Object.keys(raw).length, 100);
  assert.equal(getPlaybackProgress("movie:105", fakeStorage), 30);
});

test("getStreamableTranslations supports Cloudflare R2 external_stream_url even when allowVps is false", () => {
  const input = [
    { id: 1, language: "O'zbekcha", storage_channel_message_id: null, external_stream_url: "https://pub-demo.r2.dev/movies/a.mp4" },
    { id: 2, language: "Ruscha", storage_channel_message_id: 500, external_stream_url: null },
    { id: 3, language: "Bad HTTP", storage_channel_message_id: null, external_stream_url: "http://pub-demo.r2.dev/b.mp4" },
  ];

  // When VPS stream service is disabled, only HTTPS external_stream_url (R2) items pass
  const r2Only = getStreamableTranslations(input, { allowVps: false });
  assert.deepEqual(r2Only, [
    {
      id: 1,
      language: "O'zbekcha",
      storage_channel_message_id: null,
      external_stream_url: "https://pub-demo.r2.dev/movies/a.mp4",
    },
  ]);

  // When VPS stream service is enabled, both R2 and Telegram storage_channel_message_id items pass
  const both = getStreamableTranslations(input, { allowVps: true });
  assert.equal(both.length, 2);
  assert.equal(both[0].id, 1);
  assert.equal(both[1].id, 2);
});
