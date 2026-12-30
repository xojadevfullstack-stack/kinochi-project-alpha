export function sanitizeBotPayload(rawPayload?: string | null): string;
export function sanitizeBotUsername(rawUsername?: string | null): string;
export function buildTelegramBotRedirectUrl(
  rawBotUsername?: string | null,
  rawPayload?: string | null
): string;
