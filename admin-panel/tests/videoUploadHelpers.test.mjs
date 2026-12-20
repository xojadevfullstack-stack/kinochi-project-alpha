import test from "node:test";
import assert from "node:assert/strict";

import {
  parseTelegramMessageId,
  validateVideoFile,
  formatFileSize,
} from "../lib/videoUploadHelpers.mjs";

test("parseTelegramMessageId parses numeric IDs and Telegram message links", () => {
  assert.equal(parseTelegramMessageId("45"), 45);
  assert.equal(parseTelegramMessageId("  12345  "), 12345);
  assert.equal(parseTelegramMessageId("https://t.me/c/2145678901/45"), 45);
  assert.equal(parseTelegramMessageId("https://t.me/c/2145678901/12/45?single"), 45);
  assert.equal(parseTelegramMessageId("https://t.me/my_storage_channel/998"), 998);
  assert.equal(parseTelegramMessageId("0"), null);
  assert.equal(parseTelegramMessageId("-10"), null);
  assert.equal(parseTelegramMessageId("https://t.me/channel_only"), null);
  assert.equal(parseTelegramMessageId("not a link"), null);
});

test("validateVideoFile accepts video MIME and common video extensions even with octet-stream", () => {
  assert.deepEqual(
    validateVideoFile({ name: "movie.mkv", type: "application/octet-stream", size: 50 * 1024 * 1024 }),
    { ok: true }
  );
  assert.deepEqual(
    validateVideoFile({ name: "clip.mp4", type: "video/mp4", size: 1024 }),
    { ok: true }
  );
  assert.deepEqual(
    validateVideoFile({ name: "trailer.MOV", type: "", size: 2048 }),
    { ok: true }
  );

  const badType = validateVideoFile({ name: "poster.png", type: "image/png", size: 1024 });
  assert.equal(badType.ok, false);
  assert.ok(badType.error);

  const tooBig = validateVideoFile({
    name: "huge.mp4",
    type: "video/mp4",
    size: 2049 * 1024 * 1024,
  });
  assert.equal(tooBig.ok, false);
  assert.ok(tooBig.error);
});

test("formatFileSize renders readable MB and GB sizes", () => {
  assert.equal(formatFileSize(0), "0 B");
  assert.equal(formatFileSize(512 * 1024), "512 KB");
  assert.equal(formatFileSize(150 * 1024 * 1024), "150.0 MB");
  assert.equal(formatFileSize(1.5 * 1024 * 1024 * 1024), "1.50 GB");
});
