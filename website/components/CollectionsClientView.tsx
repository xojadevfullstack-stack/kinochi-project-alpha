"use client";

import React, { useState } from "react";
import ThemedCollectionCard from "@/components/catalog/ThemedCollectionCard";
import { CURATED_CATALOG_THEMES, CatalogTheme } from "@/lib/catalogThemes";
import EmptyState from "@/components/ui/EmptyState";

interface Collection {
  id: number;
  name: string;
  slug: string;
  description?: string | null;
  poster_url?: string | null;
  banner_url?: string | null;
  is_franchise: boolean;
  category_type?: string;
  is_active: boolean;
  sort_order: number;
  items_count: number;
  posters?: string[];
}

interface CollectionsClientViewProps {
  initialCollections: Collection[];
}

export default function CollectionsClientView({
  initialCollections = [],
}: CollectionsClientViewProps) {
  const [selectedCategory, setSelectedCategory] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState<string>("");

  const categories = [
    { id: "all", label: "Barchasi" },
    { id: "franchise", label: "Franshizalar" },
    { id: "chronology", label: "Xronologiyalar" },
    { id: "actor", label: "Aktyorlar" },
    { id: "director", label: "Rejissyorlar" },
    { id: "composer", label: "Bastakorlar" },
    { id: "writer", label: "Ssenaristlar" },
    { id: "studio", label: "Studiyalar" },
    { id: "theme", label: "Mavzular" },
  ];

  // Map backend collections into theme card format (strictly real collections with items_count > 0)
  const baseCollections = (initialCollections && initialCollections.length > 0)
    ? initialCollections.filter((col) => col.is_active !== false && (col.items_count === undefined || col.items_count > 0))
    : [];

  const allThemes: CatalogTheme[] = baseCollections.length > 0
    ? baseCollections.map((col) => {
        const fallbackPoster = col.poster_url || col.banner_url || "https://image.tmdb.org/t/p/w500/wuMc08IPKEatf9rnMNXvIDxqP4W.jpg";
        const posterList = col.posters && col.posters.length > 0 ? [...col.posters] : [fallbackPoster];
        while (posterList.length < 3) {
          posterList.push(fallbackPoster);
        }

        const countText = col.items_count
          ? `${col.items_count} ta qism`
          : "Sara to'plam";

        const rawType = (col.category_type || (col.is_franchise ? "franchise" : "theme")).toLowerCase();
        const normalizedType = rawType === "thematic" ? "theme" : rawType;

        return {
          id: `col-${col.id}`,
          title: col.name,
          count: countText,
          href: `/collections/${col.slug}`,
          category: normalizedType as any,
          description: col.description || "Ushbu to'plamdagi barcha filmlar va ularning tartibi.",
          posters: posterList.slice(0, 3)
        };
      })
    : CURATED_CATALOG_THEMES;

  const filtered = allThemes.filter((item) => {
    // Category filter
    if (selectedCategory !== "all" && item.category !== selectedCategory) {
      return false;
    }

    // Search filter
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      const matchTitle = item.title.toLowerCase().includes(q);
      const matchDesc = item.description?.toLowerCase().includes(q);
      return matchTitle || matchDesc;
    }

    return true;
  });

  return (
    <div className="space-y-6">
      {/* Header Description & Search Bar */}
      <div className="flex flex-col md:flex-row items-stretch md:items-center justify-between gap-4 bg-white dark:bg-white/5 border border-slate-200 dark:border-white/10 p-4 sm:p-5 rounded-2xl shadow-sm dark:shadow-xl">
        {/* Categories Filter Tabs */}
        <div className="flex items-center gap-1.5 overflow-x-auto pb-1 md:pb-0 scrollbar-none">
          {categories.map((cat) => (
            <button
              key={cat.id}
              onClick={() => setSelectedCategory(cat.id)}
              className={`px-3.5 py-2 rounded-full text-xs font-semibold whitespace-nowrap transition-all cursor-pointer ${
                selectedCategory === cat.id
                  ? "bg-[#D20A13] dark:bg-[#E50914] text-white font-bold border border-[#D20A13] dark:border-[#E50914] shadow-sm"
                  : "bg-slate-100 dark:bg-white/5 text-slate-700 dark:text-text-secondary hover:text-slate-900 dark:hover:text-white hover:bg-slate-200 dark:hover:bg-white/10 border border-slate-200 dark:border-white/5"
              }`}
            >
              {cat.label}
            </button>
          ))}
        </div>

        {/* Live Search */}
        <div className="relative min-w-[240px]">
          <span className="material-symbols-outlined absolute left-3 top-1/2 -translate-y-1/2 text-slate-400 dark:text-text-secondary text-lg pointer-events-none">
            search
          </span>
          <input
            type="text"
            placeholder="To'plam yoki mavzuni qidirish..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full bg-slate-50 dark:bg-white/5 border border-slate-300 dark:border-white/10 rounded-xl pl-10 pr-4 py-2 text-slate-900 dark:text-white text-xs outline-none focus:border-[#E50914] transition-colors"
          />
        </div>
      </div>

      {/* Grid of Themed Collections with Fanned 3-Poster Decks (Iconic Asilmedia Layout) */}
      {filtered.length === 0 ? (
        <EmptyState
          icon="folder_off"
          title="Hech qanday to'plam topilmadi"
          description="Qidiruv so'rovingizni o'zgartirib ko'ring yoki boshqa toifani tanlang."
          actionLabel="Barchasini ko'rsatish"
          onAction={() => {
            setSearchQuery("");
            setSelectedCategory("all");
          }}
          compact
        />
      ) : (
        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-2.5 sm:gap-5">
          {filtered.map((item) => (
            <ThemedCollectionCard
              key={item.id}
              title={item.title}
              count={item.count}
              href={item.href}
              posters={item.posters}
              description={item.description}
            />
          ))}
        </div>
      )}
    </div>
  );
}
