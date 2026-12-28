"use client";

import { useEffect, useState } from "react";
import { fetchApi } from "@/lib/api";
import { CATEGORIES, mediaKey } from "@/lib/featuredHelpers.mjs";
import type { FeaturedCategory, FeaturedMediaItem, PickerTarget } from "./types";

interface MediaPickerDrawerProps {
  open: boolean;
  onClose: () => void;
  target: PickerTarget | null;
  activePositions: Record<string, number>;
  onSelect: (item: FeaturedMediaItem) => void;
  onDragStartItem: (item: FeaturedMediaItem) => void;
  onDragEndItem: () => void;
}

export default function MediaPickerDrawer({
  open,
  onClose,
  target,
  activePositions,
  onSelect,
  onDragStartItem,
  onDragEndItem,
}: MediaPickerDrawerProps) {
  const [query, setQuery] = useState("");
  const [categoryFilter, setCategoryFilter] = useState<FeaturedCategory>("all");
  const [items, setItems] = useState<FeaturedMediaItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open && target) {
      setCategoryFilter(target.category);
    }
  }, [open, target?.section, target?.category]);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    const timer = setTimeout(async () => {
      setLoading(true);
      setError(null);
      try {
        const params = new URLSearchParams({
          q: query.trim(),
          category: categoryFilter,
          limit: "30",
        });
        const data = await fetchApi(`/featured/media-search?${params.toString()}`);
        if (!cancelled) {
          setItems(Array.isArray(data?.items) ? data.items : []);
        }
      } catch (err: any) {
        if (!cancelled) {
          setError(err?.message || "Qidiruvda xatolik");
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }, 220);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [open, query, categoryFilter]);

  if (!open) return null;

  const targetSectionLabel =
    target?.section === "hero"
      ? "Hero Banner"
      : target?.section === "premieres"
      ? "Premyeralar"
      : target?.section === "popular_search"
      ? "Ommabop qidiruv"
      : "TOP 10";
  const targetCatLabel = CATEGORIES.find((c) => c.key === target?.category)?.label || "Barchasi";

  return (
    <aside className="fixed inset-y-0 right-0 z-50 w-full max-w-[380px] bg-[#111216]/95 backdrop-blur-xl border-l border-white/10 shadow-2xl flex flex-col">
      <div className="p-4 border-b border-white/10 flex items-center justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-sm font-bold text-white flex items-center gap-2">
            <span className="material-symbols-outlined text-[#E50914] text-lg">search</span>
            Bazadan media qo&apos;shish
          </h3>
          {target && (
            <p className="text-[11px] text-zinc-400 mt-0.5 truncate">
              Maqsad: <span className="text-white font-semibold">{targetSectionLabel}</span> • {targetCatLabel} •{" "}
              <span className="text-[#E50914] font-bold">#{target.position}</span>
            </p>
          )}
        </div>
        <button
          type="button"
          onClick={onClose}
          className="w-8 h-8 rounded-lg bg-white/5 hover:bg-white/10 text-zinc-300 flex items-center justify-center transition"
          aria-label="Panelni yopish"
        >
          <span className="material-symbols-outlined text-lg">close</span>
        </button>
      </div>

      <div className="p-3 border-b border-white/10 space-y-2.5">
        <div className="relative">
          <span className="material-symbols-outlined text-zinc-400 text-lg absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none">
            search
          </span>
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Nom, kod yoki ID bo'yicha qidiring..."
            autoFocus
            className="w-full pl-9 pr-3 py-2 rounded-xl bg-black/50 border border-white/15 focus:border-[#E50914] outline-none text-xs text-white placeholder:text-zinc-500 transition"
          />
        </div>

        <div className="flex items-center gap-1 overflow-x-auto custom-scrollbar pb-0.5">
          {CATEGORIES.map((cat) => {
            const active = categoryFilter === cat.key;
            return (
              <button
                key={cat.key}
                type="button"
                onClick={() => setCategoryFilter(cat.key as FeaturedCategory)}
                className={`px-2.5 py-1 rounded-full text-[10px] font-bold whitespace-nowrap transition shrink-0 ${
                  active
                    ? "bg-[#E50914] text-white"
                    : "bg-white/5 text-zinc-400 hover:text-white hover:bg-white/10"
                }`}
              >
                {cat.label}
              </button>
            );
          })}
        </div>

        <p className="text-[10px] text-zinc-400 flex items-center gap-1">
          <span className="material-symbols-outlined text-[13px] text-[#E50914]">drag_indicator</span>
          Kartochkani slotga sudrab tashlang yoki 1 klik bilan qo&apos;ying.
        </p>
      </div>

      <div className="flex-1 overflow-y-auto custom-scrollbar p-3 space-y-2">
        {loading ? (
          <div className="space-y-2">
            {Array.from({ length: 6 }).map((_, idx) => (
              <div key={idx} className="h-16 rounded-xl bg-white/5 animate-pulse" />
            ))}
          </div>
        ) : error ? (
          <div className="rounded-xl border border-red-500/30 bg-red-500/10 p-3 text-xs text-red-300">
            {error}
          </div>
        ) : items.length === 0 ? (
          <div className="text-center py-10 text-xs text-zinc-400">
            Hech narsa topilmadi. Boshqa so&apos;z yoki kategoriya tanlab ko&apos;ring.
          </div>
        ) : (
          items.map((item) => {
            const key = mediaKey(item);
            const usedAt = activePositions[key];
            const rating = item.imdb_rating || item.tmdb_rating;
            return (
              <div
                key={key}
                draggable
                onDragStart={(e) => {
                  e.dataTransfer.effectAllowed = "copy";
                  e.dataTransfer.setData("text/plain", JSON.stringify({ origin: "picker", item }));
                  onDragStartItem(item);
                }}
                onDragEnd={onDragEndItem}
                onClick={() => onSelect(item)}
                className={`group flex items-center gap-3 p-2 rounded-xl border transition cursor-pointer select-none ${
                  usedAt
                    ? "bg-[#E50914]/10 border-[#E50914]/40 hover:border-[#E50914]"
                    : "bg-white/[0.03] border-white/10 hover:border-[#E50914] hover:bg-white/[0.06]"
                }`}
              >
                <span className="material-symbols-outlined text-zinc-500 group-hover:text-white text-base shrink-0 cursor-grab">
                  drag_indicator
                </span>
                <div className="w-10 h-14 rounded-lg overflow-hidden bg-zinc-800 shrink-0 border border-white/10">
                  {item.poster_url ? (
                    <img src={item.poster_url} alt={item.title} className="w-full h-full object-cover" />
                  ) : (
                    <div className="w-full h-full flex items-center justify-center text-zinc-600">
                      <span className="material-symbols-outlined text-base">
                        {item.is_series ? "live_tv" : "movie"}
                      </span>
                    </div>
                  )}
                </div>
                <div className="min-w-0 flex-1">
                  <div className="text-xs font-bold text-white truncate group-hover:text-[#E50914] transition">
                    {item.title}
                  </div>
                  <div className="flex items-center gap-1.5 mt-1 text-[10px] text-zinc-400 flex-wrap">
                    <span className="px-1.5 py-0.5 rounded bg-white/10 text-white font-semibold uppercase">
                      {item.is_series ? "Serial" : "Kino"}
                    </span>
                    {item.release_year ? <span>{item.release_year}</span> : null}
                    {rating ? <span className="text-rating-gold font-bold">★ {rating}</span> : null}
                    {item.code ? <span className="font-mono text-zinc-500">#{item.code}</span> : null}
                  </div>
                  {usedAt ? (
                    <div className="mt-1 inline-flex items-center gap-1 text-[10px] font-bold text-[#E50914]">
                      <span className="w-1.5 h-1.5 rounded-full bg-[#E50914]" />
                      #{usedAt} da turibdi
                    </div>
                  ) : null}
                </div>
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onSelect(item);
                  }}
                  className="px-2 py-1.5 rounded-lg bg-[#E50914] hover:bg-[#B80710] text-white text-[10px] font-bold shrink-0 transition"
                >
                  {usedAt ? "Ko'chir" : "+ Qo'y"}
                </button>
              </div>
            );
          })
        )}
      </div>
    </aside>
  );
}
