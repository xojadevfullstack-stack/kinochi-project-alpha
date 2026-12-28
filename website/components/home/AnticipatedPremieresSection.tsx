"use client";

import { useState } from "react";
import Link from "next/link";
import { API_URL } from "@/lib/api";

export interface AnticipatedPremiereItem {
  tmdb_id: number;
  title: string;
  original_title?: string | null;
  release_date?: string | null;
  release_year?: number | null;
  poster_url?: string | null;
  overview?: string | null;
  popularity?: number;
  vote_average?: number;
  in_library?: boolean;
  library_code?: string | null;
  is_requested?: boolean;
  request_count?: number;
}

function formatReleaseDateUz(raw?: string | null): string {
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
  title = "Eng kutilgan premyeralar",
  subtitle = "Dunyoda eng ko'p kutilayotgan kelasi premyeralar.",
}: {
  items: AnticipatedPremiereItem[];
  title?: string;
  subtitle?: string;
}) {
  const [requestedMap, setRequestedMap] = useState<Record<number, number>>(() => {
    const initial: Record<number, number> = {};
    for (const item of items || []) {
      if (item?.is_requested) initial[item.tmdb_id] = item.request_count || 1;
    }
    return initial;
  });
  const [busyId, setBusyId] = useState<number | null>(null);

  if (!Array.isArray(items) || items.length === 0) return null;

  const handleRequestWait = async (item: AnticipatedPremiereItem) => {
    if (busyId === item.tmdb_id || requestedMap[item.tmdb_id]) return;
    setBusyId(item.tmdb_id);
    try {
      const resp = await fetch(`${API_URL}/content-requests`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: item.title,
          original_title: item.original_title || null,
          media_type: "movie",
          release_year: item.release_year || null,
          poster_url: item.poster_url || null,
          overview: item.overview || null,
          tmdb_id: item.tmdb_id,
          preferred_language: "uz",
        }),
      });
      if (resp.ok) {
        setRequestedMap((prev) => ({ ...prev, [item.tmdb_id]: (prev[item.tmdb_id] || 0) + 1 }));
      }
    } catch {
      // ignore transient network error
    } finally {
      setBusyId(null);
    }
  };

  return (
    <section className="max-w-container-max mx-auto px-gutter my-6 sm:my-10">
      <div className="flex items-end justify-between gap-3 mb-3">
        <div>
          <div className="flex items-center gap-2 mb-0.5">
            <h2 className="font-heading text-xl sm:text-2xl font-black text-slate-900 dark:text-white tracking-tight">
              {title}
            </h2>
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-[#E50914]/15 border border-[#E50914]/35 text-[10px] font-bold uppercase tracking-wider text-[#E50914]">
              <span className="w-1.5 h-1.5 rounded-full bg-[#E50914] animate-pulse" />
              Tez kunda
            </span>
          </div>
          <p className="text-xs text-slate-500 dark:text-gray-400">{subtitle}</p>
        </div>

        <Link
          href="/premieres"
          className="text-xs font-bold text-[#E50914] hover:underline shrink-0 flex items-center gap-0.5"
        >
          <span>Barchasi</span>
          <span className="material-symbols-outlined text-[15px]">chevron_right</span>
        </Link>
      </div>

      <div className="flex gap-3 sm:gap-4 overflow-x-auto hide-scrollbar snap-x pb-3 pt-1">
        {items.map((item) => {
          const isWaiting = Boolean(requestedMap[item.tmdb_id]);
          const waitCount = requestedMap[item.tmdb_id] || 0;
          return (
            <div
              key={item.tmdb_id}
              className="w-[148px] sm:w-[175px] md:w-[195px] shrink-0 snap-start flex flex-col group"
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
                    <span className="material-symbols-outlined text-3xl opacity-30">movie</span>
                  </div>
                )}

                <span className="preserve-white absolute top-1.5 left-1.5 px-2 py-0.5 rounded-md bg-black/80 backdrop-blur-md border border-white/15 text-[10px] font-bold text-white">
                  {formatReleaseDateUz(item.release_date)}
                </span>

                <div className="absolute inset-x-0 bottom-0 p-2 bg-gradient-to-t from-black/95 via-black/60 to-transparent">
                  {item.in_library && item.library_code ? (
                    <Link
                      href={`/movie/${item.library_code}`}
                      className="w-full py-1.5 rounded-lg bg-[#E50914] hover:bg-[#B80710] text-white text-[10px] font-bold uppercase tracking-wider flex items-center justify-center gap-1 transition"
                    >
                      <span className="material-symbols-outlined text-[14px]">play_circle</span>
                      Ko&apos;rish
                    </Link>
                  ) : (
                    <button
                      type="button"
                      disabled={busyId === item.tmdb_id || isWaiting}
                      onClick={() => handleRequestWait(item)}
                      className={`w-full py-1.5 rounded-lg text-[10px] font-bold uppercase tracking-wider flex items-center justify-center gap-1 transition ${
                        isWaiting
                          ? "bg-white/15 border border-white/20 text-white"
                          : "bg-[#E50914] hover:bg-[#B80710] text-white"
                      }`}
                    >
                      <span className="material-symbols-outlined text-[14px]">
                        {isWaiting ? "check" : "notifications_active"}
                      </span>
                      {busyId === item.tmdb_id
                        ? "..."
                        : isWaiting
                        ? `Kutilmoqda (${waitCount})`
                        : "Kutaman"}
                    </button>
                  )}
                </div>
              </div>

              <h3 className="mt-2 px-0.5 font-bold text-xs sm:text-sm text-slate-900 dark:text-white group-hover:text-[#E50914] transition line-clamp-1">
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
