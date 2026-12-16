const TAPS_ALLOWED_RE = /^https:\/\/taps\.so\/[A-Za-z0-9_.-]+/i;

export function parseTapsGoalFromHtml(html) {
  if (!html || typeof html !== "string") return null;
  const normalized = html.replace(/\\"/g, '"');
  const pairMatch = normalized.match(
    /"targetAmount"\s*:\s*(\d+)[\s\S]{0,200}?"currentBalance"\s*:\s*(\d+)/
  );
  if (pairMatch) {
    const goalAmount = Number(pairMatch[1]);
    const currentAmount = Number(pairMatch[2]);
    if (Number.isFinite(goalAmount) && goalAmount >= 0 && Number.isFinite(currentAmount) && currentAmount >= 0) {
      return { currentAmount, goalAmount };
    }
  }
  return null;
}

export async function fetchLiveTapsGoal(url = "https://taps.so/mediaplusofficialbot") {
  if (!url || !TAPS_ALLOWED_RE.test(url.trim())) return null;
  try {
    const res = await fetch(url.trim(), {
      headers: { "User-Agent": "Mozilla/5.0" },
      cache: "no-store",
      signal: AbortSignal.timeout(4000),
    });
    if (!res.ok) return null;
    const html = await res.text();
    return parseTapsGoalFromHtml(html);
  } catch {
    return null;
  }
}
