"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { API_URL } from "@/lib/api";
import {
  AnticipatedPremiereItem,
  formatReleaseDateUz,
} from "@/components/home/AnticipatedPremieresSection";

interface PremieresClientViewProps {
  initialItems: AnticipatedPremiereItem[];
  initialHasMore: boolean;
}

export default function PremieresClientView({
  initialItems,
  initialHasMore,
}: PremieresClientViewProps) {
  const [query, setQuery] = useState("");
  const [items, setItems] = useState<AnticipatedPremiereItem[]>(initialItems);
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(initialHasMore);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);

  const [requestedMap, setRequestedMap] = useState<Record<string, number>>(() => {
    const initial: Record<string, number> = {};
    for (const item of initialItems || []) {
      const key = `${item.media_type || "movie"}:${item.tmdb_id}`;
      if (item?.is_requested) initial[key] = item.request_count || 1;
    }
    return initial;
  });
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const sentinelRef = useRef<HTMLDivElement | null>(null);

  const fetchPremieresPage = useCallback(async (targetPage: number, q: string, append: boolean) => {
    if (append) setLoadingMore(true);
    else setLoading(true);
    try {
      const params = new URLSearchParams({
        page: String(targetPage),
        limit: q.trim() ? "40" : "30",
        include_tv: "true",
      });
      if (q.trim()) params.set("q", q.trim());
      const resp = await fetch(`${API_URL}/featured/anticipated?${params.toString()}`);
      if (!resp.ok) return;
      const data = await resp.json();
      const nextItems: AnticipatedPremiereItem[] = Array.isArray(data?.items) ? data.items : [];
      setItems((prev) => {
        if (!append) return nextItems;
        const seen = new Set(prev.map((x) => `${x.media_type || "movie"}:${x.tmdb_id}`));
        return [...prev, ...nextItems.filter((x) => !seen.has(`${x.media_type || "movie"}:${x.tmdb_id}`))];
      });
      setHasMore(Boolean(data?.has_more));
      setPage(targetPage);
      setRequestedMap((prev) => {
        const merged = { ...prev };
        for (const item of nextItems) {
          const key = `${item.media_type || "movie"}:${item.tmdb_id}`;
          if (item.is_requested && !merged[key]) merged[key] = item.request_count || 1;
        }
        return merged;
      });
    } catch {
      // keep existing items on transient error
    } finally {
      setLoading(false);
      setLoadingMore(false);
    }
  }, []);

  // Debounced search against upcoming TMDb premieres
  useEffect(() => {
    const trimmed = query.trim();
    if (!trimmed) {
      setItems(initialItems);
      setHasMore(initialHasMore);
      setPage(1);
      return;
    }
    const timer = setTimeout(() => {
      fetchPremieresPage(1, trimmed, false);
    }, 300);
    return () => clearTimeout(timer);
  }, [query, initialItems, initialHasMore, fetchPremieresPage]);

  // Real vertical infinite scroll
  useEffect(() => {
    const el = sentinelRef.current;
    if (!el || !hasMore || loadingMore || loading || query.trim()) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0]?.isIntersecting) {
          fetchPremieresPage(page + 1, "", true);
        }
      },
      { rootMargin: "300px" }
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, [hasMore, loadingMore, loading, page, query, fetchPremieresPage]);

  const handleRequestWait = async (item: AnticipatedPremiereItem) => {
    const mtype = item.media_type === "series" ? "series" : "movie";
    const key = `${mtype}:${item.tmdb_id}`;
    if (busyKey === key || requestedMap[key]) return;
    setBusyKey(key);
    try {
      const resp = await fetch(`${API_URL}/content-requests`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: item.title,
          original_title: item.original_title || null,
          media_type: mtype,
          release_year: item.release_year || null,
          poster_url: item.poster_url || null,
          overview: item.overview || null,
          tmdb_id: item.tmdb_id,
          preferred_language: "uz",
        }),
      });
      if (resp.ok) {
        setRequestedMap((prev) => ({ ...prev, [key]: (prev[key] || 0) + 1 }));
      }
    } catch {
      // ignore transient error
    } finally {
      setBusyKey(null);
    }
  };

  return (
    <div className="min-h-screen pt-24 sm:pt-28 pb-28 xl:pb-16 px-4 md:px-8 bg-background-obsidian text-text-primary">
      <div className="max-w-container-max mx-auto space-y-6">
        {/* Clean Header + Search ONLY (no filters, no redundant Barchasi) */}
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 pb-3 border-b border-white/10">
          <h1 className="font-headline-md text-xl sm:text-2xl md:text-3xl font-black text-slate-900 dark:text-white tracking-tight flex items-center gap-2.5">
            <span className="w-1 h-6 bg-[#E50914] rounded-full block shrink-0" />
            <span>Tez kunda</span>
          </h1>

          <div className="relative w-full md:w-80">
            <span className="material-symbols-outlined text-slate-400 text-lg absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none">
              search
            </span>
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Premyera qidirish..."
              className="w-full pl-10 pr-8 py-2.5 rounded-full bg-slate-100 dark:bg-white/5 border border-slate-300 dark:border-white/10 focus:border-[#E50914] outline-none text-xs sm:text-sm text-slate-900 dark:text-white placeholder:text-slate-400 transition"
            />
            {query && (
              <button
                type="button"
                onClick={() => setQuery("")}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-white text-xs"
                aria-label="Tozalash"
              >
                ✕
              </button>
            )}
          </div>
        </div>

        {/* Vertical Responsive Premieres Grid */}
        {loading ? (
          <div className="grid grid-cols-3 sm:grid-cols-4 md:grid-cols-5 lg:grid-cols-6 gap-2.5 sm:gap-4">
            {Array.from({ length: 12 }).map((_, idx) => (
              <div key={idx} className="aspect-[2/3] rounded-xl sm:rounded-2xl bg-white/5 animate-pulse" />
            ))}
          </div>
        ) : items.length === 0 ? (
          <div className="py-16 text-center text-sm text-slate-500 dark:text-gray-400">
            {query.trim()
              ? `"${query}" bo'yicha kelasi premyeralar topilmadi.`
              : "Hozircha kelasi premyeralar mavjud emas."}
          </div>
        ) : (
          <div className="grid grid-cols-3 sm:grid-cols-4 md:grid-cols-5 lg:grid-cols-6 gap-2.5 sm:gap-4">
            {items.map((item) => {
              const mtype = item.media_type === "series" ? "series" : "movie";
              const key = `${mtype}:${item.tmdb_id}`;
              const isWaiting = Boolean(requestedMap[key]);
              const waitCount = requestedMap[key] || 0;
              const watchHref =
                mtype === "series" && item.library_id
                  ? `/series/${item.library_id}`
                  : item.library_code
                  ? `/movie/${item.library_code}`
                  : null;

              return (
                <div key={key} className="flex flex-col group min-w-0">
                  <div className="aspect-[2/3] w-full rounded-xl sm:rounded-2xl overflow-hidden border border-slate-200 dark:border-white/10 group-hover:border-[#E50914] transition relative bg-surface-container-high shadow-lg">
                    {item.poster_url ? (
                      <img
                        src={item.poster_url}
                        alt={item.title}
                        className="w-full h-full object-cover group-hover:scale-105 transition duration-500"
                        loading="lazy"
                      />
                    ) : (
                      <div className="w-full h-full flex items-center justify-center text-gray-500">
                        <span className="material-symbols-outlined text-3xl opacity-30">
                          {mtype === "series" ? "live_tv" : "movie"}
                        </span>
                      </div>
                    )}

                    <span className="preserve-white absolute top-1.5 left-1.5 px-1.5 py-0.5 rounded-md bg-black/80 backdrop-blur-md border border-white/15 text-[9px] sm:text-[10px] font-bold text-white">
                      {formatReleaseDateUz(item.release_date)}
                    </span>

                    <div className="absolute inset-x-0 bottom-0 p-1.5 sm:p-2 bg-gradient-to-t from-black/95 via-black/60 to-transparent">
                      {item.in_library && watchHref ? (
                        <Link
                          href={watchHref}
                          className="w-full py-1 sm:py-1.5 rounded-lg bg-[#E50914] hover:bg-[#B80710] text-white text-[9px] sm:text-[10px] font-bold uppercase tracking-wider flex items-center justify-center gap-1 transition"
                        >
                          <span className="material-symbols-outlined text-[13px]">play_circle</span>
                          Ko&apos;rish
                        </Link>
                      ) : (
                        <button
                          type="button"
                          disabled={busyKey === key || isWaiting}
                          onClick={() => handleRequestWait(item)}
                          className={`w-full py-1 sm:py-1.5 rounded-lg text-[9px] sm:text-[10px] font-bold uppercase tracking-wider flex items-center justify-center gap-1 transition ${
                            isWaiting
                              ? "bg-white/15 border border-white/20 text-white"
                              : "bg-[#E50914] hover:bg-[#B80710] text-white"
                          }`}
                        >
                          <span className="material-symbols-outlined text-[13px]">
                            {isWaiting ? "check" : "notifications_active"}
                          </span>
                          {busyKey === key
                            ? "..."
                            : isWaiting
                            ? `${waitCount}`
                            : "Kutaman"}
                        </button>
                      )}
                    </div>
                  </div>

                  <h3 className="mt-1.5 px-0.5 font-bold text-[11px] sm:text-sm text-slate-900 dark:text-white group-hover:text-[#E50914] transition line-clamp-1">
                    {item.title}
                  </h3>
                  {item.original_title && item.original_title !== item.title ? (
                    <p className="px-0.5 text-[10px] text-slate-500 dark:text-gray-400 truncate">
                      {item.original_title}
                    </p>
                  ) : null}
                </div>
              );
            })}
          </div>
        )}

        {/* Infinite scroll sentinel & manual fallback */}
        <div ref={sentinelRef} className="py-4 flex justify-center">
          {loadingMore ? (
            <span className="text-xs text-slate-400 flex items-center gap-2">
              <span className="w-4 h-4 border-2 border-[#E50914] border-t-transparent rounded-full animate-spin" />
              Yuklanmoqda...
            </span>
          ) : hasMore && !query.trim() ? (
            <button
              type="button"
              onClick={() => fetchPremieresPage(page + 1, "", true)}
              className="px-5 py-2 rounded-full bg-white/5 hover:bg-[#E50914] border border-white/15 hover:border-[#E50914] text-xs font-bold text-white transition"
            >
              Yana ko&apos;rsatish
            </button>
          ) : null}
        </div>
      </div>
    </div>
  );
}
