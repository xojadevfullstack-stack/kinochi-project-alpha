import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";

test("admin broadcasts page supports multi-button rows and channel posting", () => {
  const pagePath = path.resolve(process.cwd(), "admin-panel/app/broadcasts/page.tsx");
  const src = fs.readFileSync(pagePath, "utf8");
  assert.match(src, /\/broadcasts\/default-channel/, "Must fetch default channel id from backend");
  assert.match(src, /\/post-channel/, "Must support posting directly to Telegram channel");
  assert.match(src, /target_channel_id/, "Must submit target_channel_id");
  assert.match(src, /send_to_users/, "Must support send_to_users toggle");
  assert.match(src, /buttons/, "Must submit multi-button array");
});

test("admin broadcasts page supports upload, topic-10002 picker, and AI image generation", () => {
  const pagePath = path.resolve(process.cwd(), "admin-panel/app/broadcasts/page.tsx");
  const src = fs.readFileSync(pagePath, "utf8");
  assert.match(src, /\/broadcasts\/upload-media/, "Must call upload-media endpoint");
  assert.match(src, /\/broadcasts\/generate-image/, "Must call AI generate-image endpoint");
  assert.match(src, /\/broadcasts\/topic-media/, "Must load topic 10002 media library");
});

test("admin broadcasts page supports AI text enhance, emojify, grammar fix, and style", () => {
  const pagePath = path.resolve(process.cwd(), "admin-panel/app/broadcasts/page.tsx");
  const src = fs.readFileSync(pagePath, "utf8");
  assert.match(src, /\/broadcasts\/enhance-text/, "Must call enhance-text endpoint");
  assert.match(src, /emojify/, "Must expose emojify mode");
  assert.match(src, /fix_grammar/, "Must expose grammar fix mode");
  assert.match(src, /formal/, "Must expose formal style option");
});
