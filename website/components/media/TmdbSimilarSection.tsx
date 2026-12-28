"use client";

import { useEffect, useState } from "react";
import { fetchApi } from "@/lib/api";
import MovieCard from "@/components/catalog/MovieCard";
import HomeCarouselRow from "@/components/home/HomeCarouselRow";
import { CatalogItem } from "@/lib/api/catalog";

export interface SimilarMediaItem extends CatalogItem {
  content_type?: "movie" | "series";
}

export default function TmdbSimilarSection({
  contentType,
  itemId,
  initialItems,
}: {
  contentType: "movie" | "series";
  itemId: number;
  initialItems?: SimilarMediaItem[];
}) {
  const [items, setItems] = useState<SimilarMediaItem[]>(initialItems ?? []);

  useEffect(() => {
    if (initialItems !== undefined) return;
    let alive = true;
    fetchApi(`/content-lookup/recommendations/${contentType}/${itemId}?limit=12`)
      .then((res) => {
        if (alive && Array.isArray(res)) setItems(res);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [contentType, itemId, initialItems]);

  if (items.length === 0) return null;

  return (
    <HomeCarouselRow
      title={contentType === "movie" ? "Bunga o'xshash kinolar" : "Bunga o'xshash seriallar"}
      sectionClassName="max-w-container-max mx-auto px-gutter my-8 sm:my-10 relative z-20"
    >
      {items.map((it) => (
        <div
          key={`${it.content_type || contentType}_${it.id}`}
          className="w-[calc((100%-12px)/2.5)] sm:w-[170px] md:w-[200px] shrink-0 snap-start"
        >
          <MovieCard
            item={{
              ...it,
              is_series: it.is_series ?? (it.content_type === "series" || contentType === "series"),
            }}
          />
        </div>
      ))}
    </HomeCarouselRow>
  );
}
