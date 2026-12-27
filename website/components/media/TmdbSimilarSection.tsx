"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { fetchApi } from "@/lib/api";

interface RecItem {
  id: number;
  content_type: "movie" | "series";
  title: string;
  code?: string | null;
  poster_url?: string | null;
  release_year?: number | null;
  imdb_rating?: number | null;
  age_rating?: string | null;
}

export default function TmdbSimilarSection({
  contentType,
  itemId,
}: {
  contentType: "movie" | "series";
  itemId: number;
}) {
  const [items, setItems] = useState<RecItem[]>([]);

  useEffect(() => {
    let alive = true;
    fetchApi(`/content-lookup/recommendations/${contentType}/${itemId}?limit=10`)
      .then((res) => {
        if (alive && Array.isArray(res)) setItems(res);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [contentType, itemId]);

  if (items.length === 0) return null;

  return (
    <section className="max-w-container-max mx-auto px-gutter my-8 relative z-20">
      <div className="flex items-center gap-2 mb-4">
        <span className="w-1 h-5 rounded-full bg-[#E50914]" />
        <h2 className="text-lg sm:text-xl font-black text-slate-900 dark:text-white tracking-tight">
          {contentType === "movie" ? "Bunga o'xshash kinolar" : "Bunga o'xshash seriallar"}
        </h2>
      </div>
      <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-5 gap-3 sm:gap-4">
        {items.map((it) => {
          const href = it.content_type === "movie" && it.code ? `/movie/${it.code}` : `/series/${it.id}`;
          return (
            <Link
              key={`${it.content_type}_${it.id}`}
              href={href}
              className="group rounded-2xl overflow-hidden bg-slate-900/60 border border-white/10 hover:border-[#E50914] transition-all"
            >
              <div className="aspect-[2/3] relative bg-slate-800 overflow-hidden">
                {it.poster_url ? (
                  <img
                    src={it.poster_url}
                    alt={it.title}
                    className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
                    loading="lazy"
                  />
                ) : (
                  <div className="w-full h-full flex items-center justify-center text-white/30">
                    <span className="material-symbols-outlined text-4xl">movie</span>
                  </div>
                )}
                {it.age_rating && (
                  <span className="absolute top-2 left-2 px-1.5 py-0.5 rounded bg-black/75 border border-white/15 text-[10px] font-bold text-white">
                    {it.age_rating}
                  </span>
                )}
                {it.imdb_rating ? (
                  <span className="absolute top-2 right-2 px-1.5 py-0.5 rounded bg-black/75 border border-white/15 text-[10px] font-bold text-rating-gold">
                    ★ {Number(it.imdb_rating).toFixed(1)}
                  </span>
                ) : null}
              </div>
              <div className="p-2.5">
                <div className="text-xs sm:text-sm font-bold text-white truncate group-hover:text-[#E50914] transition-colors">
                  {it.title}
                </div>
                {it.release_year && (
                  <div className="text-[11px] text-white/50">{it.release_year}</div>
                )}
              </div>
            </Link>
          );
        })}
      </div>
    </section>
  );
}
