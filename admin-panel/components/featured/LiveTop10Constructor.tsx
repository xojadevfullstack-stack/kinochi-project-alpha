"use client";

import { useState } from "react";
import { CATEGORIES, MAX_SLOTS } from "@/lib/featuredHelpers.mjs";
import type { DragPayload, FeaturedCategory, FeaturedMediaItem } from "./types";

interface LiveTop10ConstructorProps {
  section?: "top10" | "premieres" | "popular_search";
  title?: string;
  subtitle?: string;
  hideTabs?: boolean;
  category: FeaturedCategory;
  onCategoryChange: (cat: FeaturedCategory) => void;
  dirtyCategories: Partial<Record<FeaturedCategory, boolean>>;
  items: FeaturedMediaItem[];
  editMode: boolean;
  selectedPosition: number | null;
  activeDrag: DragPayload | null;
  onSelectSlotToPick: (position: number) => void;
  onDragStartSlot: (position: number, item: FeaturedMediaItem) => void;
  onDragEnd: () => void;
  onDropOnSlot: (targetPos: number, fallbackPayload?: DragPayload) => void;
  onMoveSlot: (fromPos: number, toPos: number) => void;
  onUnpinSlot: (position: number) => void;
}

export default function LiveTop10Constructor({
  section = "top10",
  title = "TOP 10",
  subtitle = "Eng sara va ommabop media asarlar reytingi.",
  hideTabs = false,
  category,
  onCategoryChange,
  dirtyCategories,
  items,
  editMode,
  selectedPosition,
  activeDrag,
  onSelectSlotToPick,
  onDragStartSlot,
  onDragEnd,
  onDropOnSlot,
  onMoveSlot,
  onUnpinSlot,
}: LiveTop10ConstructorProps) {
  const [hoverDropPos, setHoverDropPos] = useState<number | null>(null);
  const slotPositions = Array.from({ length: MAX_SLOTS }, (_, i) => i + 1);
  const manualCount = items.filter((it) => it.slot_source === "manual").length;

  const parseDragPayload = (e: React.DragEvent): DragPayload | undefined => {
    try {
      const raw = e.dataTransfer.getData("text/plain");
      if (!raw) return undefined;
      return JSON.parse(raw) as DragPayload;
    } catch {
      return undefined;
    }
  };

  return (
    <section className="space-y-3">
      {/* Website-Identical TOP 10 Header + 6 Tabs */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
        <div>
          <h2 className="text-2xl sm:text-3xl font-black text-white tracking-tight leading-none mb-1 flex items-center gap-2.5">
            <span>{title}</span>
            {editMode && (
              <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-white/10 text-zinc-300 tracking-normal">
                {manualCount}/{MAX_SLOTS} qo&apos;lda
              </span>
            )}
          </h2>
          <p className="text-xs text-zinc-400">
            {subtitle}
          </p>
        </div>

        {!hideTabs && (
        <div className="flex items-center gap-1 bg-[#121317] p-0.5 rounded-full border border-white/10 self-start sm:self-auto max-w-full overflow-x-auto custom-scrollbar whitespace-nowrap">
          {CATEGORIES.map((tab) => {
            const active = category === tab.key;
            const dirty = Boolean(dirtyCategories[tab.key as FeaturedCategory]);
            return (
              <button
                key={tab.key}
                type="button"
                onClick={() => onCategoryChange(tab.key as FeaturedCategory)}
                className={`px-3 py-1 rounded-full text-[11px] font-bold transition-all cursor-pointer shrink-0 flex items-center gap-1.5 ${
                  active
                    ? "bg-[#E50914] text-white shadow-sm"
                    : "text-zinc-400 hover:text-white"
                }`}
              >
                <span>{tab.label}</span>
                {dirty && (
                  <span
                    className={`w-1.5 h-1.5 rounded-full ${active ? "bg-white" : "bg-[#E50914]"}`}
                    title="Saqlanmagan o'zgarish bor"
                  />
                )}
              </button>
            );
          })}
        </div>
        )}
      </div>

      {/* Live Drag & Drop TOP 10 Cards Grid */}
      <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 gap-3 sm:gap-4 pt-1">
        {slotPositions.map((pos) => {
          const item = items.find((it) => it.slot_position === pos);
          const isManual = item?.slot_source === "manual";
          const isSelected = selectedPosition === pos;
          const isDropTarget = hoverDropPos === pos;
          const canAcceptDrop = Boolean(activeDrag);
          const rating = item?.imdb_rating || item?.tmdb_rating;

          return (
            <div
              key={pos}
              draggable={editMode && Boolean(item)}
              onDragStart={(e) => {
                if (!editMode || !item) return;
                e.dataTransfer.effectAllowed = "move";
                e.dataTransfer.setData(
                  "text/plain",
                  JSON.stringify({ origin: "slot", section, category, fromPos: pos, item })
                );
                onDragStartSlot(pos, item);
              }}
              onDragEnd={() => {
                setHoverDropPos(null);
                onDragEnd();
              }}
              onDragOver={(e) => {
                if (!editMode) return;
                e.preventDefault();
                setHoverDropPos(pos);
              }}
              onDragLeave={() => setHoverDropPos((prev) => (prev === pos ? null : prev))}
              onDrop={(e) => {
                if (!editMode) return;
                e.preventDefault();
                setHoverDropPos(null);
                onDropOnSlot(pos, parseDragPayload(e));
              }}
              className={`flex flex-col group select-none ${editMode ? "cursor-grab active:cursor-grabbing" : ""}`}
            >
              <div
                onClick={() => {
                  if (editMode) onSelectSlotToPick(pos);
                }}
                className={`aspect-[2/3] w-full rounded-xl sm:rounded-2xl overflow-hidden border transition duration-200 shadow-lg relative bg-[#121317] ${
                  isDropTarget
                    ? "border-[#E50914] ring-2 ring-[#E50914]/70 scale-[1.03]"
                    : isSelected
                    ? "border-[#E50914] ring-2 ring-[#E50914]/50"
                    : editMode && isManual
                    ? "border-[#E50914]/70 hover:border-[#E50914]"
                    : editMode && canAcceptDrop
                    ? "border-dashed border-white/30 hover:border-[#E50914]"
                    : "border-white/10 group-hover:border-[#E50914]"
                }`}
              >
                {item?.poster_url ? (
                  <img
                    src={item.poster_url}
                    alt={item.title}
                    className="w-full h-full object-cover group-hover:scale-105 transition duration-300"
                  />
                ) : (
                  <div className="w-full h-full flex flex-col items-center justify-center text-zinc-500 gap-1">
                    <span className="material-symbols-outlined text-3xl opacity-50">
                      {editMode ? "add_circle" : "movie"}
                    </span>
                    {editMode && <span className="text-[10px] font-bold">Qo&apos;shish</span>}
                  </div>
                )}

                {/* Rating badge — Gold allowed strictly for IMDb/TMDb ratings */}
                {rating ? (
                  <span className="absolute top-1.5 right-1.5 bg-black/80 backdrop-blur-md text-rating-gold text-[10px] font-bold px-1.5 py-0.5 rounded-md border border-white/15">
                    ★ {rating}
                  </span>
                ) : null}

                {/* Edit-mode source pill (Primary Red for QO'LDA, neutral for AVTO) */}
                {editMode && item && (
                  <span
                    className={`absolute top-1.5 left-1.5 px-1.5 py-0.5 rounded-md text-[9px] font-black uppercase tracking-wider border backdrop-blur-md ${
                      isManual
                        ? "bg-[#E50914] border-[#E50914] text-white"
                        : "bg-black/75 border-white/20 text-zinc-200"
                    }`}
                  >
                    {isManual ? "QO'LDA" : "AVTO"}
                  </span>
                )}

                {/* Hover Action Bar */}
                {editMode && (
                  <div className="absolute inset-x-0 bottom-0 p-2 bg-gradient-to-t from-black/95 via-black/70 to-transparent opacity-0 group-hover:opacity-100 transition flex items-center justify-between gap-1">
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onSelectSlotToPick(pos);
                      }}
                      className="flex-1 py-1 px-2 rounded-lg bg-[#E50914] hover:bg-[#B80710] text-white text-[10px] font-bold transition flex items-center justify-center gap-1"
                    >
                      <span className="material-symbols-outlined text-[13px]">swap_horiz</span>
                      {item ? "Almashtir" : "Tanlash"}
                    </button>
                    {isManual && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onUnpinSlot(pos);
                        }}
                        className="w-7 h-7 rounded-lg bg-white/15 hover:bg-[#E50914] text-white flex items-center justify-center transition"
                        title="Avtoga qaytarish"
                      >
                        <span className="material-symbols-outlined text-[15px]">close</span>
                      </button>
                    )}
                  </div>
                )}
              </div>

              <div className="flex items-center justify-between gap-1.5 mt-2 px-0.5 min-w-0">
                <div className="flex items-center gap-2 min-w-0 flex-1">
                  <span className="text-2xl sm:text-3xl font-black leading-none shrink-0 text-white">
                    {pos}
                  </span>
                  <h4 className="font-bold text-xs sm:text-sm text-white group-hover:text-[#E50914] transition truncate leading-snug min-w-0">
                    {item ? item.title : "Bo'sh o'rin"}
                  </h4>
                </div>
                {editMode && item && (
                  <div className="flex items-center gap-0.5 shrink-0">
                    <button
                      type="button"
                      disabled={pos <= 1}
                      onClick={() => onMoveSlot(pos, pos - 1)}
                      className="w-5 h-5 rounded bg-white/5 hover:bg-[#E50914] text-zinc-400 hover:text-white disabled:opacity-20 flex items-center justify-center transition"
                      aria-label="Oldinga surish"
                    >
                      <span className="material-symbols-outlined text-[14px]">chevron_left</span>
                    </button>
                    <button
                      type="button"
                      disabled={pos >= MAX_SLOTS}
                      onClick={() => onMoveSlot(pos, pos + 1)}
                      className="w-5 h-5 rounded bg-white/5 hover:bg-[#E50914] text-zinc-400 hover:text-white disabled:opacity-20 flex items-center justify-center transition"
                      aria-label="Orqaga surish"
                    >
                      <span className="material-symbols-outlined text-[14px]">chevron_right</span>
                    </button>
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
