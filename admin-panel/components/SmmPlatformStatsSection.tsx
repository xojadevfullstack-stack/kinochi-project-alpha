"use client";

import { useEffect, useState } from "react";
import { fetchApi } from "@/lib/api";
import { computeBarHeightPct } from "@/lib/analyticsHelpers.mjs";

export interface SmmDailyPoint {
  date: string;
  views: number;
  likes: number;
  comments: number;
  shares: number;
  posts: number;
}

export interface SmmPlatformStat {
  connected: boolean;
  reason?: string | null;
  views: number;
  likes: number;
  comments: number;
  shares: number;
  saves: number;
  posts_with_stats: number;
  published_posts: number;
  daily_trend?: SmmDailyPoint[];
}

export interface SmmStatsPayload {
  days?: number;
  totals: {
    views: number;
    likes: number;
    comments: number;
    shares: number;
    saves: number;
    posts_with_stats: number;
  };
  platforms: Record<string, SmmPlatformStat>;
  last_synced_at?: string | null;
}

const PLATFORMS_ORDER = [
  { key: "telegram", label: "Telegram", icon: "send" },
  { key: "instagram", label: "Instagram", icon: "photo_camera" },
  { key: "tiktok", label: "TikTok", icon: "music_note" },
  { key: "facebook", label: "Facebook", icon: "public" },
  { key: "youtube", label: "YouTube", icon: "smart_display" },
] as const;

const PERIOD_OPTIONS = [
  { val: 1, label: "Bugun" },
  { val: 7, label: "7 kun" },
  { val: 30, label: "30 kun" },
  { val: 0, label: "Barchasi" },
] as const;

export default function SmmPlatformStatsSection() {
  const [periodByPlat, setPeriodByPlat] = useState<Record<string, number>>({
    telegram: 7,
    instagram: 7,
    tiktok: 7,
    facebook: 7,
    youtube: 7,
  });
  const [cacheByDays, setCacheByDays] = useState<Record<number, SmmStatsPayload>>({});
  const [loadingDays, setLoadingDays] = useState<Record<number, boolean>>({});
  const [syncing, setSyncing] = useState(false);
  const [syncError, setSyncError] = useState<string | null>(null);

  const loadForDays = async (days: number, forceReload = false) => {
    if (!forceReload && cacheByDays[days]) return;
    setLoadingDays((prev) => ({ ...prev, [days]: true }));
    try {
      const res: SmmStatsPayload = await fetchApi(`/smm/stats?days=${days}`);
      if (res && res.platforms) {
        setCacheByDays((prev) => ({ ...prev, [days]: res }));
      }
    } catch (err: any) {
      setSyncError(err?.message || "SMM statistikasini yuklab bo'lmadi");
    } finally {
      setLoadingDays((prev) => ({ ...prev, [days]: false }));
    }
  };

  useEffect(() => {
    loadForDays(7, true);
  }, []);

  const handleSelectPeriod = (platKey: string, daysVal: number) => {
    setPeriodByPlat((prev) => ({ ...prev, [platKey]: daysVal }));
    loadForDays(daysVal);
  };

  const handleLiveSync = async () => {
    setSyncing(true);
    setSyncError(null);
    try {
      await fetchApi("/smm/stats/sync?force=true&include_make=true", { method: "POST" });
      setCacheByDays({});
      const uniqueDays = Array.from(new Set(Object.values(periodByPlat)));
      await Promise.all(uniqueDays.map((d) => loadForDays(d, true)));
    } catch (err: any) {
      setSyncError(err?.message || "Jonli sinxronlashda xatolik");
    } finally {
      setSyncing(false);
    }
  };

  const summarySource = cacheByDays[7] || Object.values(cacheByDays)[0];

  return (
    <section className="rounded-2xl border border-white/10 bg-[#12141a] p-5 space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base sm:text-lg font-bold text-white flex items-center gap-2">
            <span className="material-symbols-outlined text-[#E50914]">hub</span>
            <span>Ijtimoiy Tarmoqlar Statistikasi (SMM)</span>
          </h2>
          <p className="text-xs text-zinc-400 mt-0.5">
            Har bir tarmoq uchun alohida kunlik grafik va davr kesimi (Bugun / 7 kun / 30 kun / Barchasi)
            {summarySource?.last_synced_at
              ? ` • Oxirgi sinxron: ${new Date(summarySource.last_synced_at).toLocaleString("uz-UZ")}`
              : ""}
          </p>
        </div>

        <button
          onClick={handleLiveSync}
          disabled={syncing}
          className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white/5 hover:bg-[#E50914] border border-white/10 text-xs font-semibold text-white transition disabled:opacity-50"
        >
          <span className={`material-symbols-outlined text-[16px] ${syncing ? "animate-spin" : ""}`}>
            sync
          </span>
          <span>{syncing ? "Sinxronlanmoqda..." : "Tarmoqlarni yangilash"}</span>
        </button>
      </div>

      {syncError && (
        <div className="p-3 rounded-xl bg-red-500/10 border border-red-500/30 text-red-300 text-xs">
          {syncError}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {PLATFORMS_ORDER.map(({ key, label, icon }) => {
          const activeDays = periodByPlat[key] ?? 7;
          const payload = cacheByDays[activeDays] || summarySource;
          const stat = payload?.platforms?.[key];
          const trend = stat?.daily_trend || [];
          const maxViews = Math.max(...trend.map((d) => d.views), 0);
          const isLoading = Boolean(loadingDays[activeDays]) && !cacheByDays[activeDays];
          const compactStep = trend.length > 14 ? Math.ceil(trend.length / 10) : 1;

          return (
            <div
              key={key}
              data-testid={`smm-platform-card-${key}`}
              className="rounded-2xl border border-white/10 bg-[#0b0d12] p-4 flex flex-col justify-between gap-4"
            >
              {/* Card Header & 4 Period Pills */}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="material-symbols-outlined text-[#E50914] text-[20px]">
                    {icon}
                  </span>
                  <span className="font-bold text-white text-sm">{label}</span>
                  <span
                    className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                      stat?.connected
                        ? "bg-emerald-500/15 text-emerald-400 border border-emerald-500/30"
                        : "bg-white/5 text-zinc-400 border border-white/10"
                    }`}
                    title={stat?.reason || undefined}
                  >
                    {stat?.connected ? "Ulangan" : stat?.reason || "Ulanmagan"}
                  </span>
                </div>

                {/* Exact 4-button Period Pill Switcher */}
                <div
                  role="group"
                  aria-label={`${label} davr filtri`}
                  className="flex items-center gap-1 bg-[#12141a] border border-white/10 p-1 rounded-xl"
                >
                  {PERIOD_OPTIONS.map((p) => (
                    <button
                      key={p.val}
                      type="button"
                      onClick={() => handleSelectPeriod(key, p.val)}
                      className={`px-2.5 py-1 rounded-lg text-[11px] font-bold transition ${
                        activeDays === p.val
                          ? "bg-[#E50914] text-white"
                          : "text-zinc-400 hover:text-white hover:bg-white/5"
                      }`}
                    >
                      {p.label}
                    </button>
                  ))}
                </div>
              </div>

              {/* Metrics Strip */}
              <div className="grid grid-cols-4 gap-2 text-center bg-[#12141a] border border-white/5 rounded-xl p-2.5">
                <div>
                  <div className="text-[10px] text-zinc-400 uppercase font-semibold">Ko&apos;rish</div>
                  <div className="text-sm font-black text-white mt-0.5">
                    {isLoading ? "…" : (stat?.views ?? 0).toLocaleString()}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] text-zinc-400 uppercase font-semibold">Layk</div>
                  <div className="text-sm font-black text-white mt-0.5">
                    {isLoading ? "…" : (stat?.likes ?? 0).toLocaleString()}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] text-zinc-400 uppercase font-semibold">Izoh/Ulash</div>
                  <div className="text-sm font-black text-white mt-0.5">
                    {isLoading ? "…" : ((stat?.comments ?? 0) + (stat?.shares ?? 0)).toLocaleString()}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] text-zinc-400 uppercase font-semibold">Postlar</div>
                  <div className="text-sm font-black text-white mt-0.5">
                    {isLoading ? "…" : (stat?.published_posts ?? 0).toLocaleString()}
                  </div>
                </div>
              </div>

              {/* Per-Platform Daily Chart */}
              <div>
                <div className="flex items-center justify-between text-[11px] text-zinc-400 mb-2">
                  <span>Kunlik ko&apos;rishlar grafigi</span>
                  <span>
                    Maksimum: <strong className="text-white">{maxViews.toLocaleString()}</strong>
                  </span>
                </div>
                {trend.length === 0 ? (
                  <div className="h-28 flex items-center justify-center text-xs text-zinc-500 border border-dashed border-white/10 rounded-xl">
                    Bu davrda hali statistika yo&apos;q
                  </div>
                ) : (
                  <div className="flex items-end gap-1 h-28 pt-2">
                    {trend.map((pt, idx) => {
                      const pct = computeBarHeightPct(pt.views, maxViews);
                      const showLabel = idx % compactStep === 0 || idx === trend.length - 1;
                      return (
                        <div
                          key={pt.date}
                          className="flex-1 flex flex-col items-center gap-1 h-full justify-end group min-w-[4px]"
                          title={`${pt.date}: ${pt.views} ko'rish • ${pt.likes} layk • ${pt.posts} post`}
                        >
                          <div
                            className="w-full max-w-[24px] rounded-t-sm bg-white/5 overflow-hidden flex flex-col justify-end transition-all"
                            style={{ height: `${pct || 4}%` }}
                          >
                            <div
                              className={`w-full h-full ${pt.views > 0 ? "bg-[#E50914] group-hover:bg-[#ff1e2b]" : "bg-white/5"}`}
                            />
                          </div>
                          <span className="text-[9px] text-zinc-500 h-3 leading-3 truncate max-w-full">
                            {showLabel ? pt.date.slice(5) : ""}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
