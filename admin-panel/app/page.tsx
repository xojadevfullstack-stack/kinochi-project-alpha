"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { fetchApi } from "@/lib/api";

interface RecentItem {
  id: number;
  title: string;
  type: "kino" | "serial";
  status: string;
  poster_url: string | null;
  created_at: string;
}

interface MediaBreakdownItem {
  key: "movie" | "series" | "dorama" | "multfilm" | "anime";
  label: string;
  count: number;
  share_pct: number;
  target_pct: number;
}

interface ActiveUploadItem {
  title: string;
  media_type: string;
  source: string;
  elapsed_sec: number;
  is_donor?: boolean;
  stage?: string | null;
  progress_pct?: number | null;
}

interface DonorActivityInfo {
  state: "running" | "idle";
  donor_id?: number | null;
  channel_ref?: string | null;
  channel_title?: string | null;
  title?: string | null;
  stage?: string | null;
  progress_pct: number;
  last_summary?: string | null;
  updated_at?: number | null;
}

interface DashboardStats {
  total_users: number;
  new_users_today: number;
  total_movies: number;
  total_series: number;
  total_catalog?: number;
  media_breakdown?: MediaBreakdownItem[];
  active_uploads?: ActiveUploadItem[];
  donor_activity?: DonorActivityInfo | null;
  recent_items: RecentItem[];
}

interface MissedSearchItem {
  query_norm: string;
  query_display: string;
  miss_count: number;
  last_searched_at?: string | null;
}

interface ActionCenterData {
  draft_movies_count: number;
  draft_series_count: number;
  missing_poster_movies: number;
  missing_trailer_movies: number;
  open_reports_count: number;
  pending_requests_count: number;
  rejected_count: number;
  donor_issues_count: number;
  top_missed_searches: MissedSearchItem[];
}

export default function Dashboard() {
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [actionCenter, setActionCenter] = useState<ActionCenterData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadStats = async (silent = false) => {
    if (!silent) setLoading(true);
    setError(null);
    try {
      const [data, acData] = await Promise.all([
        fetchApi("/statistics/dashboard"),
        fetchApi("/statistics/action-center").catch(() => null),
      ]);
      setStats(data);
      if (acData) setActionCenter(acData);
    } catch (err: any) {
      if (!silent) setError(err.message || "Statistikalarni yuklab bo'lmadi");
    } finally {
      if (!silent) setLoading(false);
    }
  };

  const hasLiveUpload = Boolean((stats?.active_uploads || []).length > 0 || stats?.donor_activity?.state === "running");

  useEffect(() => {
    loadStats();
  }, []);

  useEffect(() => {
    const ms = hasLiveUpload ? 8000 : 15000;
    const timer = setInterval(() => loadStats(true), ms);
    return () => clearInterval(timer);
  }, [hasLiveUpload]);

  const formatDate = (dateStr: string) => {
    try {
      return new Date(dateStr).toLocaleDateString("uz-UZ", {
        day: "numeric",
        month: "short",
        year: "numeric",
      });
    } catch {
      return dateStr;
    }
  };

  return (
    <div className="p-4 sm:p-6 lg:p-8 max-w-7xl mx-auto text-text-primary">
      {/* Header */}
      <header className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 mb-6 sm:mb-8">
        <div>
          <h2 className="font-display text-2xl sm:text-4xl font-black text-text-primary tracking-tighter">
            Umumiy ko'rsatkichlar
          </h2>
          <p className="font-sans text-sm sm:text-base text-text-secondary mt-1">
            Xush kelibsiz, Boshqaruvchi. Real vaqtdagi tizim holati.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <button
            onClick={() => loadStats(false)}
            disabled={loading}
            title="Yangilash"
            className="glass-panel p-2 sm:px-3 sm:py-2 rounded-full flex items-center gap-1.5 text-text-secondary hover:text-text-primary hover:bg-white/10 transition-colors text-xs sm:text-sm"
          >
            <span className={`material-symbols-outlined text-[18px] ${loading ? "animate-spin" : ""}`}>
              refresh
            </span>
            <span className="hidden sm:inline font-sans">Yangilash</span>
          </button>
          <div className="glass-panel px-3.5 py-1.5 sm:px-4 sm:py-2 rounded-full flex items-center gap-2 text-text-secondary text-xs sm:text-sm">
            <span className="material-symbols-outlined text-[18px] sm:text-[20px]">
              calendar_today
            </span>
            <span className="font-sans" suppressHydrationWarning>
              {new Date().toLocaleDateString("uz-UZ", {
                month: "short",
                day: "numeric",
                year: "numeric",
              })}
            </span>
          </div>
        </div>
      </header>

      {/* Error notification if any */}
      {error && (
        <div className="mb-6 p-4 rounded-xl bg-red-500/10 border border-red-500/20 text-red-400 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <span className="material-symbols-outlined text-xl">error</span>
            <span className="text-sm font-sans">{error}</span>
          </div>
          <button
            onClick={() => loadStats(false)}
            className="text-xs uppercase tracking-wider font-bold underline hover:text-red-300"
          >
            Qayta urinish
          </button>
        </div>
      )}

      {/* Operator Quick-Launch Strip */}
      <section className="mb-6 sm:mb-8">
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-3">
          <Link
            href="/movies?new=1"
            className="p-4 rounded-2xl bg-primary-container text-white hover:opacity-95 active:scale-[0.99] transition-all shadow-lg shadow-primary-container/20 flex items-center gap-3"
          >
            <span className="w-10 h-10 rounded-xl bg-black/20 flex items-center justify-center shrink-0">
              <span className="material-symbols-outlined text-2xl">add_circle</span>
            </span>
            <div className="min-w-0">
              <div className="font-bold text-sm leading-tight">+ Kino yuklash</div>
              <div className="text-[11px] text-white/80 truncate mt-0.5">TMDb + Video fayl</div>
            </div>
          </Link>

          <Link
            href="/series?new=1"
            className="p-4 rounded-2xl bg-surface-container-lowest border border-white/10 hover:border-primary-container/60 text-white transition-all flex items-center gap-3"
          >
            <span className="w-10 h-10 rounded-xl bg-primary-container/15 text-primary-container flex items-center justify-center shrink-0">
              <span className="material-symbols-outlined text-2xl">live_tv</span>
            </span>
            <div className="min-w-0">
              <div className="font-bold text-sm leading-tight">+ Serial &amp; Qism</div>
              <div className="text-[11px] text-text-secondary truncate mt-0.5">Mavsum va 1..N qism</div>
            </div>
          </Link>

          <Link
            href="/movies?status=pending"
            className="p-4 rounded-2xl bg-surface-container-lowest border border-white/10 hover:border-primary-container/60 text-white transition-all flex items-center gap-3"
          >
            <span className="w-10 h-10 rounded-xl bg-red-500/15 text-red-400 flex items-center justify-center shrink-0">
              <span className="material-symbols-outlined text-2xl">pending_actions</span>
            </span>
            <div className="min-w-0">
              <div className="font-bold text-sm leading-tight">Videosiz / Qoralama</div>
              <div className="text-[11px] text-text-secondary truncate mt-0.5">Video ulanmaganlar</div>
            </div>
          </Link>

          <Link
            href="/requests"
            className="p-4 rounded-2xl bg-surface-container-lowest border border-white/10 hover:border-primary-container/60 text-white transition-all flex items-center gap-3"
          >
            <span className="w-10 h-10 rounded-xl bg-white/5 text-white flex items-center justify-center shrink-0">
              <span className="material-symbols-outlined text-2xl">add_to_queue</span>
            </span>
            <div className="min-w-0">
              <div className="font-bold text-sm leading-tight">Kino So&apos;rovlari</div>
              <div className="text-[11px] text-text-secondary truncate mt-0.5">Obunachilar so&apos;ragan</div>
            </div>
          </Link>
        </div>

        <div className="px-4 py-2.5 rounded-xl bg-white/[0.03] border border-white/10 text-xs text-text-secondary flex flex-wrap items-center gap-2">
          <span className="font-bold text-primary-container">Qo&apos;llanma:</span>
          <span>1) Kino nomini TMDb qidiruvda bosing</span>
          <span className="text-white/30">•</span>
          <span>2) Saqlashni bosing</span>
          <span className="text-white/30">•</span>
          <span>3) Video faylni sudrab tashlang</span>
        </div>
      </section>

      {/* Action Center ("Diqqat talab qiladi") + Top Missed Searches */}
      {actionCenter && (
        <section className="glass-panel rounded-2xl p-4 sm:p-5 mb-6 sm:mb-8 border border-[#E50914]/20">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <h3 className="font-display text-base sm:text-lg font-bold text-text-primary flex items-center gap-2">
              <span className="material-symbols-outlined text-[#E50914] text-xl">notifications_active</span>
              Diqqat talab qiladi
            </h3>
            <Link
              href="/featured"
              className="text-[11px] font-bold uppercase tracking-wider text-[#E50914] hover:underline flex items-center gap-1"
            >
              Vitrina &amp; TOP 10
              <span className="material-symbols-outlined text-[15px]">arrow_forward</span>
            </Link>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5">
            {[
              { label: "Qoralama kinolar", count: actionCenter.draft_movies_count, href: "/movies?status=pending", icon: "movie" },
              { label: "Qoralama seriallar", count: actionCenter.draft_series_count, href: "/series", icon: "live_tv" },
              { label: "Ochiq shikoyatlar", count: actionCenter.open_reports_count, href: "/reports", icon: "report_problem" },
              { label: "Yangi so'rovlar", count: actionCenter.pending_requests_count, href: "/requests", icon: "add_to_queue" },
              { label: "Rad etilganlar", count: actionCenter.rejected_count, href: "/rejected", icon: "rule_folder" },
              { label: "Donor xatolari", count: actionCenter.donor_issues_count, href: "/donor-channels", icon: "hub" },
            ].map((item) => {
              const hot = item.count > 0;
              return (
                <Link
                  key={item.label}
                  href={item.href}
                  className={`p-3 rounded-xl border transition flex flex-col gap-1 ${
                    hot
                      ? "bg-[#E50914]/10 border-[#E50914]/35 hover:border-[#E50914]"
                      : "bg-white/[0.02] border-white/10 hover:border-white/25"
                  }`}
                >
                  <div className="flex items-center justify-between gap-1">
                    <span className={`material-symbols-outlined text-base ${hot ? "text-[#E50914]" : "text-text-secondary"}`}>
                      {item.icon}
                    </span>
                    <span className={`font-display text-lg font-black leading-none ${hot ? "text-white" : "text-text-secondary"}`}>
                      {item.count}
                    </span>
                  </div>
                  <span className="text-[11px] font-medium text-text-secondary truncate">{item.label}</span>
                </Link>
              );
            })}
          </div>

          <div className="mt-3 pt-3 border-t border-white/5 flex flex-wrap items-center justify-between gap-3 text-xs">
            <div className="flex items-center gap-3 text-text-secondary flex-wrap">
              <Link href="/audit" className="hover:text-white transition">
                Postersiz kinolar: <strong className="text-white">{actionCenter.missing_poster_movies}</strong>
              </Link>
              <span className="text-white/20">•</span>
              <Link href="/audit" className="hover:text-white transition">
                Treylersiz kinolar: <strong className="text-white">{actionCenter.missing_trailer_movies}</strong>
              </Link>
            </div>

            {actionCenter.top_missed_searches.length > 0 && (
              <div className="flex items-center gap-1.5 flex-wrap">
                <span className="text-[10px] font-bold uppercase tracking-wider text-text-secondary">Topilmagan qidiruvlar:</span>
                {actionCenter.top_missed_searches.slice(0, 6).map((m) => (
                  <Link
                    key={m.query_norm}
                    href="/requests"
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-white/5 hover:bg-[#E50914]/20 border border-white/10 hover:border-[#E50914]/50 text-[11px] text-white transition"
                  >
                    <span className="truncate max-w-[140px]">{m.query_display}</span>
                    <span className="text-[#E50914] font-bold">×{m.miss_count}</span>
                  </Link>
                ))}
              </div>
            )}
          </div>
        </section>
      )}

      {/* Metrics Grid */}
      <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 sm:gap-6 mb-6 sm:mb-8">
        {/* Metric 1: Users */}
        <div className="metric-card p-5 sm:p-6 rounded-2xl flex flex-col justify-between">
          <div className="flex justify-between items-start mb-4">
            <div className="w-12 h-12 rounded-xl bg-surface-container-highest flex items-center justify-center text-primary-container">
              <span
                className="material-symbols-outlined"
                style={{ fontVariationSettings: "'FILL' 1" }}
              >
                group
              </span>
            </div>
            {loading ? (
              <div className="w-16 h-6 bg-white/5 rounded-full animate-pulse" />
            ) : stats && stats.new_users_today > 0 ? (
              <span className="text-[#0072d7] flex items-center gap-1 font-sans text-xs uppercase tracking-widest font-bold bg-[#0072d7]/10 px-2.5 py-1 rounded-full">
                <span className="material-symbols-outlined text-[14px]">trending_up</span>
                +{stats.new_users_today} bugun
              </span>
            ) : (
              <span className="text-text-secondary flex items-center font-sans text-xs uppercase tracking-widest font-bold bg-white/5 px-2.5 py-1 rounded-full">
                Faol
              </span>
            )}
          </div>
          <div>
            <p className="font-sans text-xs uppercase tracking-widest font-bold text-text-secondary mb-1">
              Jami Foydalanuvchilar
            </p>
            {loading ? (
              <div className="w-24 h-9 bg-white/10 rounded-lg animate-pulse" />
            ) : (
              <h3 className="font-display text-2xl sm:text-3xl font-bold text-text-primary">
                {stats ? stats.total_users.toLocaleString() : "0"}
              </h3>
            )}
          </div>
        </div>

        {/* Metric 2: Movies */}
        <div className="metric-card p-5 sm:p-6 rounded-2xl flex flex-col justify-between">
          <div className="flex justify-between items-start mb-4">
            <div className="w-12 h-12 rounded-xl bg-surface-container-highest flex items-center justify-center text-primary-container">
              <span
                className="material-symbols-outlined"
                style={{ fontVariationSettings: "'FILL' 1" }}
              >
                movie
              </span>
            </div>
            <Link
              href="/movies"
              className="text-[#0072d7] hover:underline flex items-center gap-1 font-sans text-xs uppercase tracking-widest font-bold bg-[#0072d7]/10 px-2.5 py-1 rounded-full transition-colors"
            >
              Boshqarish
              <span className="material-symbols-outlined text-[14px]">arrow_forward</span>
            </Link>
          </div>
          <div>
            <p className="font-sans text-xs uppercase tracking-widest font-bold text-text-secondary mb-1">
              Jami Kinolar
            </p>
            {loading ? (
              <div className="w-24 h-9 bg-white/10 rounded-lg animate-pulse" />
            ) : (
              <h3 className="font-display text-2xl sm:text-3xl font-bold text-text-primary">
                {stats ? stats.total_movies.toLocaleString() : "0"}
              </h3>
            )}
          </div>
        </div>

        {/* Metric 3: Series */}
        <div className="metric-card p-5 sm:p-6 rounded-2xl flex flex-col justify-between sm:col-span-2 lg:col-span-1">
          <div className="flex justify-between items-start mb-4">
            <div className="w-12 h-12 rounded-xl bg-surface-container-highest flex items-center justify-center text-primary-container">
              <span
                className="material-symbols-outlined"
                style={{ fontVariationSettings: "'FILL' 1" }}
              >
                tv
              </span>
            </div>
            <Link
              href="/series"
              className="text-primary-container hover:underline flex items-center gap-1 font-sans text-xs uppercase tracking-widest font-bold bg-primary-container/10 px-2.5 py-1 rounded-full transition-colors"
            >
              Boshqarish
              <span className="material-symbols-outlined text-[14px]">arrow_forward</span>
            </Link>
          </div>
          <div>
            <p className="font-sans text-xs uppercase tracking-widest font-bold text-text-secondary mb-1">
              Jami Seriallar
            </p>
            {loading ? (
              <div className="w-24 h-9 bg-white/10 rounded-lg animate-pulse" />
            ) : (
              <h3 className="font-display text-2xl sm:text-3xl font-bold text-text-primary">
                {stats ? stats.total_series.toLocaleString() : "0"}
              </h3>
            )}
          </div>
        </div>
      </section>

      {/* Catalog Media Balance (5 Categories) */}
      <section className="mb-6 sm:mb-8">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <div>
            <h3 className="font-display text-lg sm:text-xl font-bold text-text-primary">
              Katalog balansi (5 ta media turi)
            </h3>
            <p className="text-xs text-text-secondary">
              Avtopilot muvozanati — jami nashr qilingan bazaning ({(stats?.total_catalog ?? 0).toLocaleString()} ta) ulushi va maqsadi
            </p>
          </div>
          <Link
            href="/scraper"
            className="text-xs font-sans uppercase tracking-widest font-bold text-[#E50914] hover:underline flex items-center gap-1"
          >
            Avtopilot holati <span className="material-symbols-outlined text-[15px]">arrow_forward</span>
          </Link>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 sm:gap-4">
          {loading
            ? Array.from({ length: 5 }).map((_, idx) => (
                <div key={idx} className="metric-card p-4 rounded-2xl animate-pulse">
                  <div className="h-4 w-20 bg-white/10 rounded mb-3" />
                  <div className="h-7 w-16 bg-white/10 rounded mb-2" />
                  <div className="h-1.5 w-full bg-white/5 rounded-full" />
                </div>
              ))
            : (stats?.media_breakdown || []).map((item) => {
                const isDeficit = item.share_pct < item.target_pct;
                const fillPct = Math.min(100, item.target_pct > 0 ? (item.share_pct / item.target_pct) * 100 : 0);
                return (
                  <div key={item.key} className="metric-card p-4 rounded-2xl flex flex-col justify-between gap-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-sans text-xs uppercase tracking-widest font-bold text-text-secondary">
                        {item.label}
                      </span>
                      <span
                        className={`text-[10px] font-sans uppercase tracking-wider font-bold px-2 py-0.5 rounded-full ${
                          isDeficit
                            ? "bg-[#E50914]/15 text-[#E50914] border border-[#E50914]/30"
                            : "bg-emerald-500/15 text-emerald-400 border border-emerald-500/30"
                        }`}
                      >
                        {isDeficit ? "Kamomad" : "Yetarli"}
                      </span>
                    </div>

                    <div className="flex items-baseline justify-between gap-2">
                      <span className="font-display text-2xl font-bold text-text-primary">
                        {item.count.toLocaleString()}
                      </span>
                      <span className="font-sans text-sm font-bold text-text-primary">
                        {item.share_pct.toFixed(1)}%
                      </span>
                    </div>

                    <div>
                      <div className="w-full h-1.5 rounded-full bg-white/10 overflow-hidden mb-1.5">
                        <div
                          className="h-full rounded-full bg-[#E50914] transition-all"
                          style={{ width: `${fillPct.toFixed(1)}%` }}
                        />
                      </div>
                      <div className="flex justify-between text-[11px] font-sans text-text-secondary">
                        <span>Bazadagi ulush</span>
                        <span>Maqsad: {item.target_pct.toFixed(0)}%</span>
                      </div>
                    </div>
                  </div>
                );
              })}
        </div>
      </section>

      {/* Active Autopilot Uploads (Live Progress) */}
      <section className="glass-panel rounded-2xl p-4 sm:p-5 mb-6 sm:mb-8">
        <div className="flex items-center justify-between gap-2 mb-3">
          <div className="flex items-center gap-2">
            <span className="w-2.5 h-2.5 rounded-full bg-[#E50914] animate-pulse" />
            <h3 className="font-display text-base sm:text-lg font-bold text-text-primary">
              Jarayonda yuklanmoqda
            </h3>
          </div>
          <span className="text-[11px] font-sans text-text-secondary">
            Har {hasLiveUpload ? "8s" : "15s"} da avtomatik yangilanadi
          </span>
        </div>
        {(stats?.active_uploads || []).length === 0 ? (
          <p className="text-xs sm:text-sm font-sans text-text-secondary">
            Hozircha navbatda faol yuklanayotgan media yo'q (avtopilot keyingi tickni kutmoqda).
          </p>
        ) : (
          <div className="space-y-3">
            {(stats?.active_uploads || []).map((up, i) => {
              const typeLabels: Record<string, string> = {
                movie: "Kino",
                series: "Serial",
                dorama: "Dorama",
                multfilm: "Multfilm",
                anime: "Anime",
              };
              const pct = up.progress_pct
                ? Math.min(98, Math.max(12, up.progress_pct))
                : Math.min(92, Math.max(18, Math.round((up.elapsed_sec / 120) * 100)));
              const isDonor = Boolean(up.is_donor);
              return (
                <div key={`${up.title}-${i}`} className={`bg-white/[0.03] border rounded-xl p-3 ${isDonor ? "border-cyan-500/30" : "border-white/5"}`}>
                  <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <span className={`text-[10px] font-sans uppercase tracking-wider font-bold px-2 py-0.5 rounded-full border ${
                        isDonor
                          ? "bg-cyan-500/15 text-cyan-300 border-cyan-500/30"
                          : "bg-[#E50914]/15 text-[#E50914] border-[#E50914]/30"
                      }`}>
                        {isDonor ? `📡 Donor · ${typeLabels[up.media_type] || up.media_type}` : (typeLabels[up.media_type] || up.media_type)}
                      </span>
                      <span className="font-sans text-sm font-semibold text-text-primary truncate">
                        {up.title}
                      </span>
                    </div>
                    <span className="text-xs font-sans text-text-secondary">
                      {isDonor && up.stage ? `${up.stage} • ` : ""}{up.source} • {up.elapsed_sec}s · {pct}%
                    </span>
                  </div>
                  <div className="w-full h-1.5 rounded-full bg-white/10 overflow-hidden">
                    <div
                      className={`h-full rounded-full transition-all duration-500 ${isDonor ? "bg-cyan-400" : "bg-[#E50914]"}`}
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        )}
        {stats?.donor_activity && !(stats?.active_uploads || []).some((u) => u.is_donor) && (
          <div className="mt-3 pt-3 border-t border-white/5 flex flex-wrap items-center justify-between gap-2 text-xs font-sans">
            <div className="flex items-center gap-2">
              <span className="px-2 py-0.5 rounded-full bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 font-bold text-[10px] uppercase tracking-wider">
                📡 Donor
              </span>
              <span className="text-text-secondary">
                {stats.donor_activity.stage || "Keyingi avtomatik tik kutilmoqda"}
              </span>
            </div>
            {stats.donor_activity.last_summary && (
              <span className="text-text-secondary truncate max-w-full">
                {stats.donor_activity.last_summary}
                {stats.donor_activity.updated_at
                  ? ` · ${Math.max(1, Math.floor((Date.now() / 1000 - stats.donor_activity.updated_at) / 60))} daq oldin`
                  : ""}
              </span>
            )}
          </div>
        )}
      </section>

      {/* Data Table Section */}
      <section className="glass-panel rounded-2xl overflow-hidden shadow-2xl">
        <div className="p-4 sm:p-6 border-b border-white/5 flex justify-between items-center bg-[#1a0908]/80">
          <div>
            <h3 className="font-display text-lg sm:text-xl font-bold text-text-primary">
              So'nggi qo'shilganlar
            </h3>
            <p className="text-xs text-text-secondary mt-0.5">
              Eng so'nggi qo'shilgan kino va seriallar ro'yxati
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Link
              href="/movies"
              className="text-text-secondary hover:text-primary-container transition-colors font-sans text-xs uppercase tracking-widest font-bold flex items-center gap-1"
            >
              Kinolar <span className="material-symbols-outlined text-[16px]">arrow_forward</span>
            </Link>
            <span className="text-white/20">•</span>
            <Link
              href="/series"
              className="text-text-secondary hover:text-primary-container transition-colors font-sans text-xs uppercase tracking-widest font-bold flex items-center gap-1"
            >
              Seriallar <span className="material-symbols-outlined text-[16px]">arrow_forward</span>
            </Link>
          </div>
        </div>

        <div className="overflow-x-auto custom-scrollbar">
          <table className="w-full text-left border-collapse min-w-[600px]">
            <thead>
              <tr className="bg-[#1a0908]/50 border-b border-white/10">
                <th className="p-3.5 sm:p-4 font-sans text-xs uppercase tracking-widest text-text-secondary font-medium">
                  Nomi
                </th>
                <th className="p-3.5 sm:p-4 font-sans text-xs uppercase tracking-widest text-text-secondary font-medium">
                  Turi
                </th>
                <th className="p-3.5 sm:p-4 font-sans text-xs uppercase tracking-widest text-text-secondary font-medium">
                  Holati
                </th>
                <th className="p-3.5 sm:p-4 font-sans text-xs uppercase tracking-widest text-text-secondary font-medium">
                  Qo'shilgan sana
                </th>
                <th className="p-3.5 sm:p-4 font-sans text-xs uppercase tracking-widest text-text-secondary font-medium text-right">
                  Amal
                </th>
              </tr>
            </thead>
            <tbody className="font-sans text-sm sm:text-base divide-y divide-white/5">
              {loading ? (
                // Loading skeleton rows
                [...Array(4)].map((_, i) => (
                  <tr key={i} className="animate-pulse">
                    <td className="p-3.5 sm:p-4">
                      <div className="flex items-center gap-3">
                        <div className="w-10 h-14 bg-white/5 rounded shrink-0" />
                        <div className="w-36 h-4 bg-white/10 rounded" />
                      </div>
                    </td>
                    <td className="p-3.5 sm:p-4">
                      <div className="w-16 h-4 bg-white/5 rounded" />
                    </td>
                    <td className="p-3.5 sm:p-4">
                      <div className="w-14 h-5 bg-white/5 rounded-full" />
                    </td>
                    <td className="p-3.5 sm:p-4">
                      <div className="w-24 h-4 bg-white/5 rounded" />
                    </td>
                    <td className="p-3.5 sm:p-4 text-right">
                      <div className="w-8 h-8 bg-white/5 rounded-full ml-auto" />
                    </td>
                  </tr>
                ))
              ) : !stats || stats.recent_items.length === 0 ? (
                // Empty state
                <tr>
                  <td colSpan={5} className="p-8 text-center text-text-secondary">
                    <div className="flex flex-col items-center justify-center gap-2">
                      <span className="material-symbols-outlined text-4xl text-white/20">
                        movie_filter
                      </span>
                      <p className="font-medium text-text-primary">
                        Hozircha kontent mavjud emas
                      </p>
                      <p className="text-xs text-text-secondary">
                        Kino yoki serial qo'shish uchun tegishli bo'limga o'ting.
                      </p>
                      <div className="flex gap-2 mt-3">
                        <Link
                          href="/movies"
                          className="px-3.5 py-1.5 bg-primary-container text-white text-xs rounded-xl font-bold hover:bg-opacity-90 transition-opacity"
                        >
                          + Kino qo'shish
                        </Link>
                        <Link
                          href="/series"
                          className="px-3.5 py-1.5 bg-surface-container-highest text-white text-xs rounded-xl font-bold hover:bg-white/10 transition-colors"
                        >
                          + Serial qo'shish
                        </Link>
                      </div>
                    </div>
                  </td>
                </tr>
              ) : (
                // Real data rows
                stats.recent_items.map((item) => (
                  <tr key={`${item.type}-${item.id}`} className="data-table-row">
                    <td className="p-3.5 sm:p-4">
                      <div className="flex items-center gap-3">
                        <div className="w-10 h-14 bg-surface-container-highest rounded overflow-hidden relative shrink-0 border border-white/10">
                          {item.poster_url ? (
                            <img
                              src={item.poster_url}
                              alt={item.title}
                              className="w-full h-full object-cover"
                              onError={(e) => {
                                // fallback to icon if image fails to load
                                (e.target as HTMLElement).style.display = "none";
                              }}
                            />
                          ) : (
                            <div className="w-full h-full flex items-center justify-center text-text-secondary">
                              <span className="material-symbols-outlined text-xl opacity-60">
                                {item.type === "kino" ? "movie" : "tv"}
                              </span>
                            </div>
                          )}
                        </div>
                        <span className="text-text-primary font-medium line-clamp-1">
                          {item.title}
                        </span>
                      </div>
                    </td>
                    <td className="p-3.5 sm:p-4 text-text-secondary text-sm">
                      {item.type === "kino" ? (
                        <span className="inline-flex items-center gap-1.5 font-medium text-primary-container">
                          <span className="material-symbols-outlined text-[16px]">movie</span>
                          Kino
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1.5 font-medium text-cyan-400">
                          <span className="material-symbols-outlined text-[16px]">tv</span>
                          Serial
                        </span>
                      )}
                    </td>
                    <td className="p-3.5 sm:p-4">
                      <span
                        className={`px-2.5 py-1 rounded-full text-xs uppercase tracking-widest font-bold ${
                          item.status === "Faol"
                            ? "bg-[#0072d7]/20 text-[#0072d7]"
                            : item.status === "Jarayonda"
                            ? "bg-cyan-500/15 text-cyan-300 border border-cyan-500/30"
                            : "bg-emerald-500/20 text-emerald-400"
                        }`}
                      >
                        {item.status}
                      </span>
                    </td>
                    <td className="p-3.5 sm:p-4 text-text-secondary text-sm">
                      {formatDate(item.created_at)}
                    </td>
                    <td className="p-3.5 sm:p-4 text-right">
                      <Link
                        href={item.type === "kino" ? "/movies" : "/series"}
                        className="inline-flex items-center gap-1 text-text-secondary hover:text-text-primary p-2 rounded-xl hover:bg-white/10 transition-colors text-xs font-medium"
                        title="Tahrirlash / Ko'rish"
                      >
                        <span className="material-symbols-outlined text-[18px]">open_in_new</span>
                      </Link>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
