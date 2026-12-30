import assert from "node:assert/strict";
import test from "node:test";

import {
  buildTelegramBotRedirectUrl,
  sanitizeBotPayload,
  sanitizeBotUsername,
} from "../lib/botRedirect.mjs";

test("sanitizeBotPayload keeps safe deep-link chars and caps at 64", () => {
  assert.equal(sanitizeBotPayload("m_1001"), "m_1001");
  assert.equal(sanitizeBotPayload("s_42?foo=bar!"), "s_42foobar");
  assert.equal(sanitizeBotPayload("start"), "");
  assert.equal(sanitizeBotPayload(""), "");
  assert.equal(sanitizeBotPayload("a".repeat(80)).length, 64);
});

test("sanitizeBotUsername strips @ and rejects legacy/invalid names", () => {
  assert.equal(sanitizeBotUsername("@MediaPlusBackupBot"), "MediaPlusBackupBot");
  assert.equal(sanitizeBotUsername("kinochi_mvp_bot"), "MediaPlusOfficialBot");
  assert.equal(sanitizeBotUsername(""), "MediaPlusOfficialBot");
  assert.equal(sanitizeBotUsername("bad/name?x=1"), "MediaPlusOfficialBot");
});

test("buildTelegramBotRedirectUrl builds clean t.me deep-link", () => {
  assert.equal(
    buildTelegramBotRedirectUrl("MediaPlusBackupBot", "m_1001"),
    "https://t.me/MediaPlusBackupBot?start=m_1001"
  );
  assert.equal(
    buildTelegramBotRedirectUrl("@MediaPlusOfficialBot", "start"),
    "https://t.me/MediaPlusOfficialBot"
  );
  assert.equal(
    buildTelegramBotRedirectUrl("invalid!", ""),
    "https://t.me/MediaPlusOfficialBot"
  );
});
