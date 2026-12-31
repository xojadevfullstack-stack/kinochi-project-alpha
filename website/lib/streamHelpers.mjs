/**
 * Pure helper utilities for MTProto stream URL signing and browser playback fallback.
 */

function _cleanExternalUrl(raw) {
  const val = typeof raw === "string" ? raw.trim() : "";
  return val.startsWith("https://") ? val : null;
}

export function getStreamableTranslations(translations, options = {}) {
  if (!Array.isArray(translations)) return [];
  const allowVps = options?.allowVps !== false;
  return translations
    .filter((t) => {
      if (!t || !Number.isInteger(Number(t.id)) || Number(t.id) <= 0) return false;
      const extUrl = _cleanExternalUrl(t.external_stream_url);
      if (extUrl) return true;
      return (
        allowVps &&
        Number.isInteger(Number(t.storage_channel_message_id)) &&
        Number(t.storage_channel_message_id) > 0
      );
    })
    .sort((a, b) => {
      const pa = a.part_number != null ? Number(a.part_number) : Number.MAX_SAFE_INTEGER;
      const pb = b.part_number != null ? Number(b.part_number) : Number.MAX_SAFE_INTEGER;
      return pa !== pb ? pa - pb : Number(a.id) - Number(b.id);
    })
    .map((t) => {
      const baseLang = String(t.language || "").trim() || "Asl / Dublyaj";
      const extUrl = _cleanExternalUrl(t.external_stream_url);
      const msgId =
        Number.isInteger(Number(t.storage_channel_message_id)) && Number(t.storage_channel_message_id) > 0
          ? Number(t.storage_channel_message_id)
          : null;
      const label =
        t.part_number != null && !baseLang.toLowerCase().includes("qism")
          ? `${Number(t.part_number)}-qism · ${baseLang}`
          : baseLang;
      const item = {
        id: Number(t.id),
        language: label,
        storage_channel_message_id: msgId,
      };
      if (t.part_number != null) item.part_number = Number(t.part_number);
      if (extUrl) item.external_stream_url = extUrl;
      return item;
    });
}

export function buildStreamSignEndpoint(mediaType, translationId) {
  const safeType = mediaType === "episode" ? "episode" : "movie";
  const safeId = Number(translationId);
  return `/stream/url?media_type=${encodeURIComponent(safeType)}&translation_id=${safeId}`;
}

export function mapStreamErrorToUzbek(statusOrCode) {
  if (statusOrCode === 503) {
    return "Sayt playeri hozircha ishlab chiqilmoqda (tez kunda ishga tushadi). Hozircha Telegram bot orqali tomosha qilishingiz mumkin.";
  }
  if (statusOrCode === 404) {
    return "Ushbu dublyaj uchun video fayl serverda topilmadi. Telegram bot orqali ko'ring.";
  }
  if (statusOrCode === "codec") {
    return "Brauzer ushbu video formatini (MKV/HEVC) ocholmadi. Telegram bot orqali muammosiz ko'rishingiz mumkin.";
  }
  return "Video oqimini yuklashda xatolik yuz berdi. Telegram bot orqali ko'rishingiz mumkin.";
}

export function saveContinueWatching(item, storage) {
  const target = storage || (typeof window !== "undefined" ? window.localStorage : null);
  if (!target || !item || item.id == null) return;
  try {
    const entry = {
      ...item,
      last_watched_at: item.last_watched_at || new Date().toISOString(),
    };
    const raw = target.getItem("mediaplus_continue_watching");
    let list = raw ? JSON.parse(raw) : [];
    if (!Array.isArray(list)) list = [];
    list = [entry, ...list.filter((x) => String(x?.id) !== String(entry.id))].slice(0, 10);
    target.setItem("mediaplus_continue_watching", JSON.stringify(list));
    if (typeof window !== "undefined") {
      window.dispatchEvent(new Event("mediaplus_continue_watching_updated"));
    }
  } catch {}
}

export const PLAYBACK_SPEEDS = [0.75, 1, 1.25, 1.5, 2];

const PLAYBACK_PROGRESS_KEY = "mediaplus_playback_progress";
const PLAYBACK_PROGRESS_CAP = 100;

export function formatPlaybackTime(seconds) {
  const safe = Number(seconds);
  if (!Number.isFinite(safe) || safe <= 0) return "0:00";
  const total = Math.floor(safe);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const pad = (n) => String(n).padStart(2, "0");
  return h > 0 ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`;
}

export function clampSeekTime(target, duration) {
  const safeTarget = Number.isFinite(Number(target)) ? Math.max(0, Number(target)) : 0;
  const safeDuration = Number(duration);
  if (Number.isFinite(safeDuration) && safeDuration > 0) {
    return Math.min(safeTarget, safeDuration);
  }
  return safeTarget;
}

export function buildPlaybackKey(mediaType, translationId) {
  const safeType = mediaType === "episode" ? "episode" : "movie";
  return `${safeType}:${Number(translationId) || 0}`;
}

function _readProgressMap(target) {
  try {
    const raw = target.getItem(PLAYBACK_PROGRESS_KEY);
    const parsed = raw ? JSON.parse(raw) : {};
    return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : {};
  } catch {
    return {};
  }
}

export function savePlaybackProgress(key, currentTime, duration, storage) {
  const target = storage || (typeof window !== "undefined" ? window.localStorage : null);
  if (!target || !key) return;
  const pos = Number(currentTime);
  const dur = Number(duration);
  if (!Number.isFinite(pos) || pos < 0) return;
  try {
    const map = _readProgressMap(target);
    const isFinished = Number.isFinite(dur) && dur >= 60 && (pos / dur >= 0.95 || dur - pos <= 15);
    if (pos < 5 || isFinished) {
      delete map[key];
    } else {
      map[key] = { t: Math.floor(pos), u: Date.now() };
      const keys = Object.keys(map);
      if (keys.length > PLAYBACK_PROGRESS_CAP) {
        keys
          .sort((a, b) => Number(map[a]?.u || 0) - Number(map[b]?.u || 0))
          .slice(0, keys.length - PLAYBACK_PROGRESS_CAP)
          .forEach((oldKey) => delete map[oldKey]);
      }
    }
    target.setItem(PLAYBACK_PROGRESS_KEY, JSON.stringify(map));
  } catch {}
}

export function getPlaybackProgress(key, storage) {
  const target = storage || (typeof window !== "undefined" ? window.localStorage : null);
  if (!target || !key) return 0;
  const map = _readProgressMap(target);
  const entry = map[key];
  const saved = Number(entry?.t);
  return Number.isFinite(saved) && saved >= 5 ? Math.floor(saved) : 0;
}

export function clearPlaybackProgress(key, storage) {
  const target = storage || (typeof window !== "undefined" ? window.localStorage : null);
  if (!target || !key) return;
  try {
    const map = _readProgressMap(target);
    if (key in map) {
      delete map[key];
      target.setItem(PLAYBACK_PROGRESS_KEY, JSON.stringify(map));
    }
  } catch {}
}
