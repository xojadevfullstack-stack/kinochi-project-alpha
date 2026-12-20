export const ALLOWED_VIDEO_EXTENSIONS = [
  ".mp4",
  ".mkv",
  ".mov",
  ".avi",
  ".webm",
  ".m4v",
  ".ts",
  ".flv",
  ".3gp",
];

export const MAX_VIDEO_SIZE_BYTES = 2048 * 1024 * 1024;

/**
 * Parse a Telegram message ID from either a raw positive integer string or a t.me link.
 * @param {string} input
 * @returns {number | null}
 */
export function parseTelegramMessageId(input) {
  const trimmed = String(input || "").trim();
  if (!trimmed) return null;

  if (/^\d+$/.test(trimmed)) {
    const num = Number.parseInt(trimmed, 10);
    return Number.isSafeInteger(num) && num > 0 ? num : null;
  }

  try {
    const url = new URL(trimmed);
    const parts = url.pathname.split("/").filter(Boolean);
    const last = parts[parts.length - 1];
    if (last && /^\d+$/.test(last)) {
      const num = Number.parseInt(last, 10);
      return Number.isSafeInteger(num) && num > 0 ? num : null;
    }
  } catch {
    return null;
  }

  return null;
}

/**
 * Validate a dropped/picked video file by MIME type, extension, and size (<= 2 GB).
 * @param {{ name?: string; type?: string; size?: number } | null | undefined} file
 * @returns {{ ok: boolean; error?: string }}
 */
export function validateVideoFile(file) {
  if (!file) {
    return { ok: false, error: "Iltimos, video faylni tanlang." };
  }

  const name = String(file.name || "").trim().toLowerCase();
  const mime = String(file.type || "").trim().toLowerCase();
  const dotIdx = name.lastIndexOf(".");
  const ext = dotIdx >= 0 ? name.slice(dotIdx) : "";

  const mimeOk = mime.startsWith("video/");
  const extOk = ALLOWED_VIDEO_EXTENSIONS.includes(ext);

  if (!mimeOk && !extOk) {
    return {
      ok: false,
      error: "Faqat video fayllar ruxsat etiladi (.mp4, .mkv, .mov, .webm, .avi).",
    };
  }

  if (typeof file.size === "number" && file.size > MAX_VIDEO_SIZE_BYTES) {
    return { ok: false, error: "Fayl hajmi 2 GB dan oshmasligi kerak." };
  }

  return { ok: true };
}

/**
 * Format byte size into a compact human-readable string.
 * @param {number} bytes
 * @returns {string}
 */
export function formatFileSize(bytes) {
  const value = Number(bytes || 0);
  if (!Number.isFinite(value) || value <= 0) return "0 B";
  if (value < 1024) return `${Math.round(value)} B`;
  if (value < 1024 * 1024) return `${Math.round(value / 1024)} KB`;
  if (value < 1024 * 1024 * 1024) return `${(value / (1024 * 1024)).toFixed(1)} MB`;
  return `${(value / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}
