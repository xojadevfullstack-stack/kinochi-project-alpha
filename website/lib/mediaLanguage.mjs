function langMeta(raw) {
  const low = String(raw || "").trim().toLowerCase();
  if (low.includes("o'zbek") || low.includes("ozbek") || low.includes("uzbek") || low.includes("uzb") || low === "uz") {
    return { rank: 0, code: "UZ" };
  }
  if (low.includes("rus") || low.includes("рус") || low === "ru") {
    return { rank: 1, code: "RU" };
  }
  if (low.includes("ingliz") || low.includes("english") || low.includes("eng") || low === "en") {
    return { rank: 2, code: "EN" };
  }
  return null;
}

function qualityMeta(raw) {
  const low = String(raw || "").trim().toLowerCase();
  if (low.includes("4k") || low.includes("2160") || low.includes("uhd")) return { rank: 60, label: "4K", leak: false };
  if (low.includes("1080") || low.includes("fhd")) return { rank: 50, label: "1080p", leak: false };
  if (low.includes("720")) return { rank: 40, label: "720p", leak: false };
  if (low.includes("480") || low.includes("sd")) return { rank: 30, label: "480p", leak: false };
  if (low.includes("360")) return { rank: 20, label: "360p", leak: false };
  if (low.includes("cam")) return { rank: 10, label: "CAMRip", leak: true };
  if (low.includes("hdts") || low.includes("telesync") || low === "ts") return { rank: 10, label: "TS", leak: true };
  return { rank: -1, label: null, leak: false };
}

export function summarizeMediaLanguages(translations) {
  if (!Array.isArray(translations) || translations.length === 0) {
    return { codes: [], bestQuality: null, isLeakQuality: false };
  }
  const seen = new Map();
  let bestQ = { rank: -1, label: null, leak: false };
  for (const tr of translations) {
    if (!tr || typeof tr !== "object") continue;
    const lm = langMeta(tr.language);
    if (lm && (!seen.has(lm.code) || lm.rank < seen.get(lm.code))) {
      seen.set(lm.code, lm.rank);
    }
    const qm = qualityMeta(tr.quality || tr.language);
    if (qm.rank > bestQ.rank) {
      bestQ = qm;
    }
  }
  const codes = [...seen.entries()].sort((a, b) => a[1] - b[1]).map(([c]) => c);
  return {
    codes,
    bestQuality: bestQ.label,
    isLeakQuality: Boolean(bestQ.label && bestQ.leak),
  };
}
