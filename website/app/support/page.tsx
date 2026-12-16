import type { Metadata } from "next";
import { fetchApi, getPublicConfig } from "@/lib/api";
import { fetchLiveTapsGoal } from "@/lib/tapsGoal";
import SupportClientView, { SupportConfig } from "@/components/support/SupportClientView";
import { BreadcrumbTitle } from "@/components/BreadcrumbContext";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Yangi yil sovg'asi & Qo'llab-quvvatlash - MediaPlus",
  description: "MediaPlus VPS serveri va Web Player loyihasini qo'llab-quvvatlang.",
};

const DEFAULT_SUPPORT: SupportConfig = {
  is_enabled: true,
  title: "Yangi yil sovg'asi",
  description:
    "Sayt yanada tez ishlashi va kinolarni to'g'ridan-to'g'ri HD sifatda ko'rish imkoniyati uchun qo'llab-quvvatlang.",
  goal_amount: 1500000,
  current_amount: 0,
  currency: "so'm",
  donors_count: 0,
  progress_pct: 0,
  card_number: null,
  card_holder: null,
  bank_name: null,
  telegram_stars_url: null,
  payme_url: null,
  click_url: null,
  taps_donate_url: "https://taps.so/mediaplusofficialbot",
};

export default async function SupportPage() {
  const [supportData, publicConfig, liveTaps] = await Promise.all([
    fetchApi("/support").catch(() => null),
    getPublicConfig().catch(() => ({ bot_username: "MediaPlusOfficialBot" })),
    fetchLiveTapsGoal(DEFAULT_SUPPORT.taps_donate_url || undefined).catch(() => null),
  ]);

  const baseConfig: SupportConfig = supportData && typeof supportData === "object"
    ? {
        ...DEFAULT_SUPPORT,
        ...supportData,
        taps_donate_url: supportData.taps_donate_url || DEFAULT_SUPPORT.taps_donate_url,
      }
    : DEFAULT_SUPPORT;

  const alreadySynced = Boolean(supportData && supportData.taps_synced);
  const tapsTargetUrl = baseConfig.taps_donate_url || DEFAULT_SUPPORT.taps_donate_url || undefined;
  const resolvedTaps =
    !alreadySynced && tapsTargetUrl !== DEFAULT_SUPPORT.taps_donate_url
      ? await fetchLiveTapsGoal(tapsTargetUrl).catch(() => liveTaps)
      : liveTaps;

  let config: SupportConfig = baseConfig;
  if (!alreadySynced && resolvedTaps) {
    const goalAmount = resolvedTaps.goalAmount > 0 ? resolvedTaps.goalAmount : baseConfig.goal_amount;
    const currentAmount = Math.max(0, Number(baseConfig.current_amount || 0)) + resolvedTaps.currentAmount;
    const progressPct =
      goalAmount > 0 ? Math.min(100, Math.round((currentAmount / goalAmount) * 1000) / 10) : 0;
    config = {
      ...baseConfig,
      goal_amount: goalAmount,
      current_amount: currentAmount,
      progress_pct: progressPct,
      donors_count:
        baseConfig.donors_count === 0 && currentAmount > 0 ? 1 : baseConfig.donors_count,
    };
  }

  return (
    <>
      <BreadcrumbTitle path="/support" title="Sovg'a" />
      <SupportClientView
        config={config}
        botUsername={publicConfig?.bot_username || "MediaPlusOfficialBot"}
      />
    </>
  );
}
