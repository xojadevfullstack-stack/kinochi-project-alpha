"use client";

import MovieCard from "@/components/catalog/MovieCard";
import { CatalogItem } from "@/lib/api/catalog";

interface SectionCarouselRowProps {
  title: string;
  items: CatalogItem[];
}

export default function SectionCarouselRow({ title, items }: SectionCarouselRowProps) {
  if (!Array.isArray(items) || items.length === 0) return null;

  return (
    <section className="space-y-3">
      <h2 className="font-headline-md text-base sm:text-xl font-bold text-text-primary flex items-center gap-2 whitespace-nowrap">
        <span className="w-1 h-5 bg-[#E50914] rounded-full block shrink-0" />
        <span>{title}</span>
      </h2>
      <div className="flex gap-2.5 sm:gap-4 overflow-x-auto snap-x hide-scrollbar pb-2 pt-1">
        {items.map((item, idx) => (
          <div
            key={`${item.is_series ? "s" : "m"}-${item.id || item.code}-${idx}`}
            className="w-[calc((100%-12px)/2.5)] sm:w-[170px] md:w-[200px] shrink-0 snap-start"
          >
            <MovieCard item={item} />
          </div>
        ))}
      </div>
    </section>
  );
}
