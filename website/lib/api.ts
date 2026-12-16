const PROD_API_URL = "https://kinochi-project-alpha.onrender.com/api/v1";
const DEV_API_URL = "http://127.0.0.1:8000/api/v1";

function normalizeApiUrl(rawUrl: string): string {
  const clean = rawUrl.trim().replace(/\/+$/, "");
  return clean.endsWith("/api/v1") ? clean : `${clean}/api/v1`;
}

function resolveApiUrl(): string {
  const raw = process.env.NEXT_PUBLIC_API_URL?.trim();
  if (raw) {
    return normalizeApiUrl(raw);
  }
  return process.env.NODE_ENV === "production" ? PROD_API_URL : DEV_API_URL;
}

export const API_URL = resolveApiUrl();
import { getToken, clearToken } from "./auth/tokenStorage";

export interface SocialLinks {
  telegram_bot?: string;
  telegram_channel?: string;
  instagram?: string;
  youtube?: string;
  facebook?: string;
  tiktok?: string;
}

export interface PublicConfig {
  bot_username: string;
  website_url: string;
  stream_enabled: boolean;
  social_links?: SocialLinks;
}

const ACTIVE_BOT_USERNAME = "MediaPlusOfficialBot";
const LEGACY_BOT_USERNAMES = new Set(["kinochi_mvp_bot"]);

export function resolveActiveBotUsername(raw?: string | null): string {
  const clean = (raw || "").trim().replace(/^@+/, "");
  if (!clean || LEGACY_BOT_USERNAMES.has(clean.toLowerCase())) {
    return ACTIVE_BOT_USERNAME;
  }
  return clean;
}

const FALLBACK_BOT_USERNAME = resolveActiveBotUsername(process.env.NEXT_PUBLIC_BOT_USERNAME);

export const DEFAULT_SOCIAL_LINKS: SocialLinks = {
  telegram_bot: `https://t.me/${FALLBACK_BOT_USERNAME}`,
  telegram_channel: (process.env.NEXT_PUBLIC_CHANNEL_URL || "https://t.me/MediaPlusOfficial").trim(),
  instagram: (process.env.NEXT_PUBLIC_INSTAGRAM_URL || "https://www.instagram.com/mediaplusofficialbot/").trim(),
  youtube: (process.env.NEXT_PUBLIC_YOUTUBE_URL || "https://www.youtube.com/@MediaPlusOfficialbot").trim(),
  facebook: (process.env.NEXT_PUBLIC_FACEBOOK_URL || "https://www.facebook.com/profile.php?id=1321205927744639").trim(),
  tiktok: (process.env.NEXT_PUBLIC_TIKTOK_URL || "https://www.tiktok.com/@mediaplusofficialbot").trim(),
};

export async function getPublicConfig(): Promise<PublicConfig> {
  const fallback: PublicConfig = {
    bot_username: FALLBACK_BOT_USERNAME,
    website_url: "https://kinochi-project-alpha.vercel.app",
    stream_enabled: false,
    social_links: DEFAULT_SOCIAL_LINKS,
  };
  try {
    const res = await fetch(`${API_URL}/auth/public-config`, {
      next: { revalidate: 60 },
    });
    if (!res.ok) return fallback;
    const data = await res.json();
    const rawBot = typeof data?.bot_username === "string" ? data.bot_username : "";
    const bot = resolveActiveBotUsername(rawBot || fallback.bot_username);
    const remoteLinks = data?.social_links && typeof data.social_links === "object" ? data.social_links : {};
    return {
      bot_username: bot,
      website_url: typeof data?.website_url === "string" && data.website_url ? data.website_url : fallback.website_url,
      stream_enabled: Boolean(data?.stream_enabled),
      social_links: {
        ...DEFAULT_SOCIAL_LINKS,
        ...remoteLinks,
        telegram_bot: `https://t.me/${bot}`,
      },
    };
  } catch {
    return fallback;
  }
}

export function readClientAdultPreference(): boolean {
  if (typeof window === "undefined") return false;
  try {
    const match = document.cookie.match(/(?:^|;\s*)kinochi_show_adult=([^;]*)/);
    if (match) return match[1] === "1";
    return localStorage.getItem("kinochi_show_adult") === "1";
  } catch {
    return false;
  }
}

async function resolveAdultPreference(): Promise<boolean> {
  if (typeof window !== "undefined") {
    return readClientAdultPreference();
  }
  try {
    const { cookies } = await import("next/headers");
    return cookies().get("kinochi_show_adult")?.value === "1";
  } catch {
    return false;
  }
}

function shouldAppendIncludeAdult(endpoint: string): boolean {
  if (!/^\/(movies|series|search\/live|pages\/home-bundle)(\/search|\?|$)/.test(endpoint)) {
    return false;
  }
  return !endpoint.includes("include_adult=");
}

export async function fetchApi(endpoint: string, options: RequestInit = {}) {
  let resolvedEndpoint = endpoint;
  if (shouldAppendIncludeAdult(endpoint)) {
    const includeAdult = await resolveAdultPreference();
    const sep = endpoint.includes("?") ? "&" : "?";
    resolvedEndpoint = `${endpoint}${sep}include_adult=${includeAdult ? "true" : "false"}`;
  }
  const url = `${API_URL}${resolvedEndpoint}`;
  
  // Get token and add to headers if exists
  const token = getToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string> || {}),
  };
  
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const defaultOptions: RequestInit = {
    headers,
    // Adding Next.js revalidation cache control
    next: { revalidate: 60 }, // Cache for 60 seconds
    ...options,
  };

  const res = await fetch(url, defaultOptions);
  
  if (!res.ok) {
    if (res.status === 401 && token) {
      clearToken();
      if (typeof window !== "undefined") {
        window.dispatchEvent(new Event("auth:unauthorized"));
      }
    }

    let errorMsg = "API Error";
    try {
      const errorData = await res.json();
      errorMsg = errorData.detail || errorMsg;
    } catch (e) {}
    throw new Error(errorMsg);
  }
  
  return res.json();
}
