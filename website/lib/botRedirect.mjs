const DEFAULT_BOT_USERNAME = "MediaPlusOfficialBot";

export function sanitizeBotPayload(rawPayload) {
  const cleaned = String(rawPayload || "")
    .trim()
    .replace(/[^A-Za-z0-9_-]/g, "")
    .slice(0, 64);
  if (!cleaned || cleaned.toLowerCase() === "start") {
    return "";
  }
  return cleaned;
}

export function sanitizeBotUsername(rawUsername) {
  const cleaned = String(rawUsername || "")
    .trim()
    .replace(/^@+/, "");
  if (
    !cleaned ||
    cleaned.toLowerCase() === "kinochi_mvp_bot" ||
    !/^[A-Za-z0-9_]{5,64}$/.test(cleaned)
  ) {
    return DEFAULT_BOT_USERNAME;
  }
  return cleaned;
}

export function buildTelegramBotRedirectUrl(rawBotUsername, rawPayload) {
  const bot = sanitizeBotUsername(rawBotUsername);
  const payload = sanitizeBotPayload(rawPayload);
  return payload
    ? `https://t.me/${bot}?start=${encodeURIComponent(payload)}`
    : `https://t.me/${bot}`;
}
