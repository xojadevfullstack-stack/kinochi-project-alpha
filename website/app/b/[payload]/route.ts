import { NextResponse } from "next/server";
import { API_URL } from "@/lib/api";
import { buildTelegramBotRedirectUrl } from "@/lib/botRedirect.mjs";

export const dynamic = "force-dynamic";

export async function GET(
  _req: Request,
  context: { params: { payload: string } }
) {
  const fallbackBot =
    process.env.NEXT_PUBLIC_BOT_USERNAME || "MediaPlusOfficialBot";
  let activeBot = fallbackBot;

  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 4000);
    try {
      const res = await fetch(`${API_URL}/auth/public-config`, {
        cache: "no-store",
        signal: controller.signal,
      });
      if (res.ok) {
        const data = (await res.json()) as { bot_username?: string };
        if (data?.bot_username) {
          activeBot = data.bot_username;
        }
      }
    } finally {
      clearTimeout(timer);
    }
  } catch {
    // Fall back to default/env bot username if backend is temporarily unreachable
  }

  const target = buildTelegramBotRedirectUrl(activeBot, context.params?.payload);
  const response = NextResponse.redirect(target, 302);
  response.headers.set("Cache-Control", "no-store, max-age=0");
  return response;
}
