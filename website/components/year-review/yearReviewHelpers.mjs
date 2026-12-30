export const YEAR_REVIEW_YEAR = 2026;
export const YEAR_REVIEW_STORAGE_KEY = `mediaplus_year_review_${YEAR_REVIEW_YEAR}_done`;

export function hasYearReviewCompleted(storage) {
  try {
    return Boolean(storage && storage.getItem(YEAR_REVIEW_STORAGE_KEY) === "1");
  } catch {
    return false;
  }
}

export function markYearReviewCompleted(storage) {
  try {
    if (storage) storage.setItem(YEAR_REVIEW_STORAGE_KEY, "1");
  } catch {
    // ignore storage errors in restricted webviews
  }
}

export function isPreviewQuery(search) {
  if (!search) return false;
  const params = new URLSearchParams(search);
  return params.get("sarhisob_preview") === "1";
}

export function shouldAutoOpenYearReview(payload, { alreadyDone = false, preview = false } = {}) {
  if (!payload || !payload.unlocked) return false;
  if (preview) return true;
  if (alreadyDone) return false;
  return Boolean(payload.auto_open);
}

export function buildYearReviewShareText(payload) {
  const mode = payload?.mode || "guest";
  const year = payload?.year || YEAR_REVIEW_YEAR;
  const nextYear = year + 1;
  if (mode === "personal" && payload?.personal) {
    const p = payload.personal;
    return `MediaPlus ${year}-yil sarhisobim: ${p.total_items} ta asar, ≈${p.min_hours} soat! ${nextYear}-yil muborak!`;
  }
  const added = payload?.platform?.added_total ?? 0;
  return `MediaPlus ${year}-yil sarhisobi: +${added} yangi kino, serial, anime, dorama va multfilm! ${nextYear}-yil muborak!`;
}
