import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const websiteDir = path.join(here, "..");

test("fetchApi defaults to no-store so visitors never need a manual refresh to see new releases", () => {
  const apiSrc = fs.readFileSync(path.join(websiteDir, "lib", "api.ts"), "utf8");
  const fnMatch = apiSrc.match(/export async function fetchApi[\s\S]*$/);
  assert.ok(fnMatch, "fetchApi function not found");
  const fnBody = fnMatch[0];
  assert.doesNotMatch(fnBody, /next:\s*\{\s*revalidate:\s*60\s*\}/);
  assert.match(fnBody, /cache:\s*["']no-store["']/);
});
