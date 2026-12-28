"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import Image from "next/image";
import ThemedCollectionCard from "@/components/catalog/ThemedCollectionCard";
import PersonCollectionCard from "@/components/catalog/PersonCollectionCard";
import EmptyState from "@/components/ui/EmptyState";

export interface CollectionItem {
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
  initialCollections: CollectionItem[];
  initialCategory?: string | null;
}

const PERSON_TYPES = new Set(["actor", "director", "composer", "writer"]);

const CATEGORY_META: Array<{
  id: string;
  label: string;
  roleLabel: string;
  icon: string;
  description: string;
  unitLabel: string;
}> = [
  { id: "franchise", label: "Franshizalar", roleLabel: "Franshiza", icon: "auto_awesome_motion", description: "Mashhur kino koinotlari va barcha qismlari", unitLabel: "ta franshiza" },
  { id: "chronology", label: "Xronologiyalar", roleLabel: "Xronologiya", icon: "timeline", description: "Voqealar rivoji tartibida terilgan olamlar", unitLabel: "ta xronologiya" },
  { id: "actor", label: "Aktyorlar", roleLabel: "Aktyor", icon: "person", description: "Mashhur aktyorlar ishtirok etgan media", unitLabel: "ta aktyor" },
  { id: "director", label: "Rejissyorlar", roleLabel: "Rejissyor", icon: "movie_filter", description: "Taniqli rejissyorlarning sara asarlari", unitLabel: "ta rejissyor" },
  { id: "composer", label: "Bastakorlar", roleLabel: "Bastakor", icon: "music_note", description: "Afsonaviy kino bastakorlari to'plamlari", unitLabel: "ta bastakor" },
  { id: "writer", label: "Ssenaristlar", roleLabel: "Ssenarist", icon: "edit_note", description: "Mashhur ssenariy mualliflari filmlari", unitLabel: "ta ssenarist" },
  { id: "studio", label: "Studiyalar", roleLabel: "Studiya", icon: "domain", description: "Kino studiyalar bo'yicha saralangan ro'yxat", unitLabel: "ta studiya" },
  { id: "theme", label: "Mavzular", roleLabel: "Mavzu", icon: "category", description: "Maxsus mavzu va kayfiyat bo'yicha to'plamlar", unitLabel: "ta mavzu" },
];

function normalizeCategory(col: CollectionItem): string {
  const raw = (col.category_type || (col.is_franchise ? "franchise" : "theme")).toLowerCase();
  return raw === "thematic" ? "theme" : raw;
}

export default function CollectionsClientView({
  initialCollections = [],
  initialCategory = null,
}: CollectionsClientViewProps) {
  const [searchQuery, setSearchQuery] = useState("");

  const activeCollections = useMemo(
    () =>
      (initialCollections || []).filter(
        (col) => col.is_active !== false && (col.items_count === undefined || col.items_count > 0)
      ),
    [initialCollections]
  );

  const grouped = useMemo(() => {
    const map: Record<string, CollectionItem[]> = {};
    for (const col of activeCollections) {
      const cat = normalizeCategory(col);
      if (!map[cat]) map[cat] = [];
      map[cat].push(col);
    }
    return map;
  }, [activeCollections]);

  const activeCategories = useMemo(
    () => CATEGORY_META.filter((c) => (grouped[c.id]?.length || 0) > 0),
    [grouped]
  );

  const selectedMeta = initialCategory
    ? CATEGORY_META.find((c) => c.id === initialCategory.toLowerCase()) || null
    : null;

  const trimmedQuery = searchQuery.trim().toLowerCase();

  // Mode 1: Category Drill-Down View (`/collections?type=...`)
  if (selectedMeta) {
    const items = (grouped[selectedMeta.id] || []).filter((col) => {
      if (!trimmedQuery) return true;
      return (
        col.name.toLowerCase().includes(trimmedQuery) ||
        (col.description || "").toLowerCase().includes(trimmedQuery)
      );
    });
    const isPersonCategory = PERSON_TYPES.has(selectedMeta.id);

    return (
      <div className="space-y-4 sm:space-y-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 bg-white dark:bg-white/5 border border-slate-200 dark:border-white/10 p-3 sm:p-4 rounded-2xl shadow-sm">
          <div className="flex items-center gap-2.5 min-w-0">
            <Link
              href="/collections"
              className="inline-flex items-center justify-center w-9 h-9 rounded-xl bg-slate-100 dark:bg-white/10 hover:bg-[#E50914] hover:text-white text-slate-700 dark:text-white transition-colors shrink-0"
              aria-label="Barcha bo'limlarga qaytish"
            >
              <span className="material-symbols-outlined text-[18px]">arrow_back</span>
            </Link>
            <span className="material-symbols-outlined text-[20px] text-[#E50914] shrink-0">
              {selectedMeta.icon}
            </span>
            <h2 className="font-bold text-base sm:text-xl text-slate-900 dark:text-white truncate">
              {selectedMeta.label}
            </h2>
            <span className="px-2 py-0.5 rounded-full text-[11px] font-bold bg-red-50 dark:bg-[#E50914]/15 text-[#D20A13] dark:text-[#ff4d57] border border-red-200 dark:border-[#E50914]/30 shrink-0">
              {items.length} ta
            </span>
          </div>

          <div className="relative sm:min-w-[240px]">
            <span className="material-symbols-outlined absolute left-3 top-1/2 -translate-y-1/2 text-slate-400 dark:text-text-secondary text-lg pointer-events-none">
              search
            </span>
            <input
              type="text"
              placeholder={`${selectedMeta.label} ichidan qidirish...`}
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full bg-slate-50 dark:bg-white/5 border border-slate-300 dark:border-white/10 rounded-xl pl-9 pr-3 py-2 text-slate-900 dark:text-white text-xs outline-none focus:border-[#E50914] transition-colors"
            />
          </div>
        </div>

        {items.length === 0 ? (
          <EmptyState
            icon="folder_off"
            title="Hech narsa topilmadi"
            description="Qidiruv so'rovingizni o'zgartirib ko'ring."
            actionLabel="Tozalash"
            onAction={() => setSearchQuery("")}
            compact
          />
        ) : isPersonCategory ? (
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-2.5 sm:gap-4">
            {items.map((col) => (
              <PersonCollectionCard
                key={col.id}
                title={col.name}
                count={col.items_count}
                href={`/collections/${col.slug}`}
                portraitUrl={col.poster_url}
                roleLabel={selectedMeta.roleLabel}
              />
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-2.5 sm:gap-5">
            {items.map((col) => {
              const fallbackPoster = col.poster_url || col.banner_url || "";
              const posterList =
                col.posters && col.posters.length > 0
                  ? [...col.posters]
                  : fallbackPoster
                    ? [fallbackPoster]
                    : [];
              while (posterList.length < 3 && fallbackPoster) {
                posterList.push(fallbackPoster);
              }
              return (
                <ThemedCollectionCard
                  key={col.id}
                  title={col.name}
                  count={`${col.items_count} ta qism`}
                  href={`/collections/${col.slug}`}
                  posters={posterList.slice(0, 3)}
                  description={col.description || "Ushbu to'plamdagi barcha filmlar va ularning tartibi."}
                />
              );
            })}
          </div>
        )}
      </div>
    );
  }

  // Mode 2: Root Hub View (`/collections`) — Category cards only (no flat collection dump!)
  if (activeCategories.length === 0) {
    return (
      <EmptyState
        icon="folder_off"
        title="Hozircha kolleksiyalar yo'q"
        description="Tez kunda yangi franshizalar va to'plamlar qo'shiladi."
        compact
      />
    );
  }

  return (
    <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3 sm:gap-5">
      {activeCategories.map((cat) => {
        const list = grouped[cat.id] || [];
        const isPerson = PERSON_TYPES.has(cat.id);
        const previewPosters = list
          .flatMap((c) => (c.posters && c.posters.length > 0 ? [c.posters[0]] : c.poster_url ? [c.poster_url] : []))
          .slice(0, 3);
        const previewPortraits = list.slice(0, 3);

        return (
          <Link
            key={cat.id}
            href={`/collections?type=${cat.id}`}
            className="group relative flex flex-col justify-between bg-white hover:bg-slate-50 dark:bg-[#121317] dark:hover:bg-[#171921] border border-slate-200 dark:border-white/10 hover:border-[#E50914] rounded-2xl p-3.5 sm:p-5 transition-all duration-300 hover:-translate-y-0.5 hover:shadow-xl dark:hover:shadow-black/60 shadow-sm cursor-pointer overflow-hidden"
          >
            {/* Preview Visual: Circular portraits for people, mini poster stack for collections */}
            <div className="relative h-24 sm:h-28 mb-3 flex items-center justify-center select-none">
              {isPerson ? (
                <div className="flex items-center -space-x-4 sm:-space-x-5">
                  {previewPortraits.map((person, idx) => (
                    <div
                      key={person.id}
                      className={`relative rounded-full overflow-hidden border-2 border-white dark:border-[#121317] group-hover:border-[#E50914]/70 transition-colors bg-slate-100 dark:bg-[#1e2029] shadow-lg flex items-center justify-center ${
                        idx === 1 ? "w-16 h-16 sm:w-20 sm:h-20 z-10" : "w-12 h-12 sm:w-16 sm:h-16 opacity-85"
                      }`}
                    >
                      {person.poster_url ? (
                        <Image
                          src={person.poster_url}
                          alt={person.name}
                          fill
                          unoptimized
                          className="object-cover object-top"
                        />
                      ) : (
                        <span className="material-symbols-outlined text-xl sm:text-2xl text-slate-400 dark:text-white/35">
                          person
                        </span>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <div className="relative w-full h-full flex items-center justify-center">
                  {previewPosters.map((src, idx) => {
                    const posClass =
                      idx === 0
                        ? "w-12 sm:w-14 -rotate-12 -translate-x-7 sm:-translate-x-9 opacity-80"
                        : idx === 1
                          ? "w-14 sm:w-16 z-10 group-hover:scale-105"
                          : "w-12 sm:w-14 rotate-12 translate-x-7 sm:translate-x-9 opacity-80";
                    return (
                      <div
                        key={`${cat.id}-${idx}`}
                        className={`absolute aspect-[2/3] rounded-lg overflow-hidden border border-white/15 shadow-lg transition-transform duration-300 bg-slate-200 dark:bg-[#1e2029] ${posClass}`}
                      >
                        <Image src={src} alt="" fill unoptimized className="object-cover" />
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Info */}
            <div className="space-y-1">
              <div className="flex items-center gap-1.5">
                <span className="material-symbols-outlined text-[18px] text-[#E50914] shrink-0">
                  {cat.icon}
                </span>
                <h3 className="font-black text-sm sm:text-base text-slate-900 dark:text-white group-hover:text-[#D20A13] dark:group-hover:text-white transition-colors truncate">
                  {cat.label}
                </h3>
              </div>
              <p className="text-[11px] sm:text-xs text-slate-600 dark:text-zinc-400 line-clamp-2 leading-snug">
                {cat.description}
              </p>
              <div className="pt-1.5 flex items-center justify-between text-[11px] sm:text-xs">
                <span className="font-bold text-[#D20A13] dark:text-[#ff4d57]">
                  {list.length} {cat.unitLabel}
                </span>
                <span className="material-symbols-outlined text-[16px] text-slate-400 dark:text-zinc-500 group-hover:text-[#E50914] group-hover:translate-x-0.5 transition-all">
                  arrow_forward
                </span>
              </div>
            </div>
          </Link>
        );
      })}
    </div>
  );
}
