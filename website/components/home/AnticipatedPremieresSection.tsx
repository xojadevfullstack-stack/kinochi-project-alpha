"use client";

import { useState } from "react";
import Link from "next/link";
import { API_URL } from "@/lib/api";

export interface AnticipatedPremiereItem {
  tmdb_id: number;
  media_type?: "movie" | "series";
  title: string;
  original_title?: string | null;
  release_date?: string | null;
  release_year?: number | null;
  poster_url?: string | null;
  overview?: string | null;
  popularity?: number;
  vote_average?: number;
  in_library?: boolean;
  library_id?: number | null;
  library_code?: string | null;
  is_requested?: boolean;
  request_count?: number;
}

export function formatReleaseDateUz(raw?: string | null): string {
  if (!raw) return "Tez kunda";
  const months = ["yan", "fev", "mar", "apr", "may", "iyn", "iyl", "avg", "sen", "okt", "noy", "dek"];
  const parts = String(raw).split("-");
  if (parts.length !== 3) return raw;
  const year = parts[0];
  const monthIdx = Number(parts[1]) - 1;
  const day = Number(parts[2]);
  if (!Number.isInteger(monthIdx) || monthIdx < 0 || monthIdx > 11 || !Number.isInteger(day)) {
    return raw;
  }
  return `${day} ${months[monthIdx]} ${year}`;
}

export default function AnticipatedPremieresSection({
  items,
  title = "Tez kunda",
  hideViewAll = false,
}: {
  items: AnticipatedPremiereItem[];
  title?: string;
  hideViewAll?: boolean;
}) {
  const [requestedMap, setRequestedMap] = useState<Record<string, number>>(() => {
    const initial: Record<string, number> = {};
    for (const item of items || []) {
      const key = `${item.media_type || "movie"}:${item.tmdb_id}`;
      if (item?.is_requested) initial[key] = item.request_count || 1;
    }
    return initial;
  });
  const [busyKey, setBusyKey] = useState<string | null>(null);

  if (!Array.isArray(items) || items.length === 0) return null;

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
      // ignore transient network error
    } finally {
      setBusyKey(null);
    }
  };

  return (
    <section className="max-w-container-max mx-auto px-gutter mb-12 sm:mb-16 mt-4">
      {/* Minimal header matching Image 6 ("Premyeralar va yangiliklar | Barchasi ->") */}
      <div className="flex items-center justify-between mb-4 gap-2">
        <h2 className="font-headline-md text-base sm:text-xl md:text-2xl text-text-primary flex items-center gap-2 font-bold whitespace-nowrap">
          <span className="w-1 h-5 bg-[#E50914] rounded-full block shrink-0" />
          <span>{title}</span>
        </h2>

        {!hideViewAll && (
          <Link
            href="/premieres"
            className="text-xs sm:text-sm font-semibold text-text-secondary hover:text-[#E50914] transition-colors flex items-center gap-1 whitespace-nowrap shrink-0"
          >
            <span>Barchasi</span>
            <span className="material-symbols-outlined text-[16px]">arrow_forward</span>
          </Link>
        )}
      </div>

      <div className="flex gap-2 sm:gap-4 overflow-x-auto snap-x hide-scrollbar pb-4 pt-1">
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
            <div
              key={key}
              className="w-[calc((100%-12px)/2.5)] sm:w-[170px] md:w-[200px] shrink-0 snap-start flex flex-col group"
            >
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
    </section>
  );
}
