"use client";

import { useEffect, useState } from "react";
import { fetchApi } from "@/lib/api";
import MovieCard from "@/components/catalog/MovieCard";
import { CatalogItem } from "@/lib/api/catalog";

interface RecItem extends CatalogItem {
  content_type?: "movie" | "series";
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
        <span className="w-1 h-5 rounded-full bg-[#E50914] shrink-0" />
        <h2 className="text-lg sm:text-xl font-black text-slate-900 dark:text-white tracking-tight">
          {contentType === "movie" ? "Bunga o'xshash kinolar" : "Bunga o'xshash seriallar"}
        </h2>
      </div>
      <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-3 sm:gap-4">
        {items.map((it) => (
          <MovieCard
            key={`${it.content_type || contentType}_${it.id}`}
            item={{ ...it, is_series: it.is_series ?? (it.content_type === "series" || contentType === "series") }}
          />
        ))}
      </div>
    </section>
  );
}
