"use client";

import { useEffect, useState } from "react";
import { CATEGORIES, MAX_SLOTS } from "@/lib/featuredHelpers.mjs";
import type { DragPayload, FeaturedCategory, FeaturedMediaItem } from "./types";

interface LiveHeroConstructorProps {
  category: FeaturedCategory;
  onCategoryChange: (cat: FeaturedCategory) => void;
  dirtyCategories: Partial<Record<FeaturedCategory, boolean>>;
  slides: FeaturedMediaItem[];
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

export default function LiveHeroConstructor({
  category,
  onCategoryChange,
  dirtyCategories,
  slides,
  editMode,
  selectedPosition,
  activeDrag,
  onSelectSlotToPick,
  onDragStartSlot,
  onDragEnd,
  onDropOnSlot,
  onMoveSlot,
  onUnpinSlot,
}: LiveHeroConstructorProps) {
  const [activeIdx, setActiveIdx] = useState(0);
  const [hoverDropPos, setHoverDropPos] = useState<number | null>(null);

  useEffect(() => {
    if (activeIdx >= slides.length && slides.length > 0) {
      setActiveIdx(slides.length - 1);
    }
  }, [slides.length, activeIdx]);

  const current = slides[activeIdx] || slides[0];
  const slotPositions = Array.from({ length: MAX_SLOTS }, (_, i) => i + 1);

  const goPrev = () => {
    if (slides.length > 1) setActiveIdx((prev) => (prev - 1 + slides.length) % slides.length);
  };
  const goNext = () => {
    if (slides.length > 1) setActiveIdx((prev) => (prev + 1) % slides.length);
  };

  const manualCount = slides.filter((s) => s.slot_source === "manual").length;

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
    <section className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
        <div>
          <h2 className="text-xl sm:text-2xl font-black text-white tracking-tight flex items-center gap-2">
            <span>HERO BANNERLAR</span>
            {editMode && (
              <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-white/10 text-zinc-300">
                {manualCount}/{MAX_SLOTS} qo&apos;lda
              </span>
            )}
          </h2>
          <p className="text-xs text-zinc-400">
            Maksimal 10 ta slayd. Bo&apos;sh o&apos;rinlarni tizim avtomatik to&apos;ldiradi.
          </p>
        </div>

        <div className="flex items-center gap-1 bg-[#121317] p-0.5 rounded-full border border-white/10 self-start sm:self-auto max-w-full overflow-x-auto custom-scrollbar whitespace-nowrap">
          {CATEGORIES.map((tab) => {
            const active = category === tab.key;
            const dirty = Boolean(dirtyCategories[tab.key as FeaturedCategory]);
            return (
              <button
                key={tab.key}
                type="button"
                onClick={() => {
                  onCategoryChange(tab.key as FeaturedCategory);
                  setActiveIdx(0);
                }}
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
      </div>

      {/* Live Website-Identical Hero Stage */}
      {current ? (
        <div className="relative w-full rounded-2xl sm:rounded-3xl overflow-hidden border border-white/10 bg-[#0E0F13] h-[250px] sm:h-[300px] md:h-[340px] flex items-center shadow-2xl">
          {/* Backdrop */}
          <div className="absolute inset-0 z-0 pointer-events-none">
            {current.poster_url ? (
              <img
                src={current.poster_url}
                alt={current.title}
                className="w-full h-full object-cover opacity-65 transition-all duration-500"
                style={{ objectPosition: "center 20%" }}
              />
            ) : null}
            <div className="absolute inset-0 bg-gradient-to-t from-[#0E0F13]/75 via-transparent to-transparent" />
            <div className="absolute inset-0 bg-gradient-to-r from-[#0E0F13]/85 via-[#0E0F13]/45 to-transparent" />
          </div>

          {/* Slot Status Badge + Quick Actions in Edit Mode */}
          {editMode && (
            <div className="absolute top-3 left-3 sm:left-5 z-20 flex items-center gap-2">
              <span
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[10px] font-bold uppercase tracking-wider border backdrop-blur-md ${
                  current.slot_source === "manual"
                    ? "bg-[#E50914]/90 border-[#E50914] text-white"
                    : "bg-black/70 border-white/20 text-zinc-200"
                }`}
              >
                <span className="font-mono">#{activeIdx + 1}</span>
                <span>{current.slot_source === "manual" ? "QO'LDA" : "AVTO"}</span>
              </span>
              <button
                type="button"
                onClick={() => onSelectSlotToPick(activeIdx + 1)}
                className="px-2.5 py-1 rounded-full bg-black/70 hover:bg-[#E50914] border border-white/20 hover:border-[#E50914] text-[10px] font-bold text-white transition backdrop-blur-md flex items-center gap-1"
              >
                <span className="material-symbols-outlined text-[13px]">swap_horiz</span>
                Almashtirish
              </button>
              {current.slot_source === "manual" && (
                <button
                  type="button"
                  onClick={() => onUnpinSlot(activeIdx + 1)}
                  className="px-2.5 py-1 rounded-full bg-black/70 hover:bg-white/20 border border-white/20 text-[10px] font-bold text-zinc-200 transition backdrop-blur-md flex items-center gap-1"
                >
                  <span className="material-symbols-outlined text-[13px]">restart_alt</span>
                  Avtoga
                </button>
              )}
            </div>
          )}

          {/* Arrows */}
          {slides.length > 1 && (
            <>
              <button
                type="button"
                onClick={goPrev}
                aria-label="Oldingi slayd"
                className="flex absolute left-2 sm:left-3 top-1/2 -translate-y-1/2 z-20 w-8 h-8 rounded-full bg-black/60 hover:bg-[#E50914] text-white items-center justify-center transition border border-white/15 cursor-pointer backdrop-blur-sm"
              >
                <span className="material-symbols-outlined text-[18px]">chevron_left</span>
              </button>
              <button
                type="button"
                onClick={goNext}
                aria-label="Keyingi slayd"
                className="flex absolute right-2 sm:right-3 top-1/2 -translate-y-1/2 z-20 w-8 h-8 rounded-full bg-black/60 hover:bg-[#E50914] text-white items-center justify-center transition border border-white/15 cursor-pointer backdrop-blur-sm"
              >
                <span className="material-symbols-outlined text-[18px]">chevron_right</span>
              </button>
            </>
          )}

          {/* Foreground Slide Content */}
          <div className="relative z-10 w-full px-11 pt-8 pb-6 sm:px-14 sm:py-7 md:px-16 md:py-8 flex items-center justify-between gap-6">
            <div className="flex-1 max-w-lg min-w-0">
              <div className="flex flex-nowrap items-center gap-2 mb-1.5 text-xs overflow-hidden whitespace-nowrap">
                <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-white/10 border border-white/15 text-[10px] font-bold uppercase tracking-wider text-white shrink-0">
                  <span className="w-1.5 h-1.5 rounded-full bg-[#E50914]" />
                  <span>{current.is_series ? "Serial" : "Premyera"}</span>
                </span>
                {(current.imdb_rating || current.tmdb_rating) ? (
                  <span className="text-rating-gold font-bold shrink-0">
                    ★ {current.imdb_rating || current.tmdb_rating}
                  </span>
                ) : null}
                {current.release_year ? (
                  <>
                    <span className="text-zinc-400">•</span>
                    <span className="text-zinc-200 font-medium">{current.release_year}</span>
                  </>
                ) : null}
                <span className="text-zinc-400">•</span>
                <span className="text-zinc-200 font-medium truncate">
                  {current.is_series
                    ? current.categories?.[0]?.name || "Serial"
                    : current.genres?.split(",")?.[0]?.trim() || "Kino"}
                </span>
              </div>

              <h3 className="text-xl sm:text-3xl md:text-4xl font-extrabold text-white tracking-tight leading-tight mb-2 line-clamp-2">
                {current.title}
              </h3>

              <p className="text-zinc-300 text-xs sm:text-sm leading-relaxed mb-4 line-clamp-2 max-w-md">
                {current.description ||
                  "Telegram tarmog'idagi eng katta va qulay kino bazasi. Sevimli filmlaringizni bepul tomosha qiling."}
              </p>

              <div className="flex items-center gap-2">
                <span className="inline-flex items-center gap-1.5 bg-[#E50914] text-white px-5 py-2.5 rounded-xl font-bold text-xs uppercase tracking-wider shadow-lg">
                  <span className="material-symbols-outlined text-[17px]" style={{ fontVariationSettings: "'FILL' 1" }}>
                    play_circle
                  </span>
                  KO&apos;RISH
                </span>
                <span className="w-9 h-9 rounded-xl bg-white/10 text-white flex items-center justify-center border border-white/15 shrink-0">
                  <span className="material-symbols-outlined text-[17px]">share</span>
                </span>
              </div>
            </div>

            {current.poster_url && (
              <div className="w-28 sm:w-36 md:w-40 shrink-0 hidden sm:block">
                <div className="aspect-[2/3] w-full rounded-xl overflow-hidden border border-white/15 shadow-2xl bg-zinc-900">
                  <img
                    src={current.poster_url}
                    alt={current.title}
                    className="w-full h-full object-cover"
                  />
                </div>
              </div>
            )}
          </div>

          {/* Slide Dots */}
          {slides.length > 1 && (
            <div className="absolute bottom-3 left-1/2 -translate-x-1/2 z-20 flex items-center gap-1.5">
              {slides.map((s, idx) => (
                <button
                  key={`${s.is_series ? "s" : "m"}-${s.id}-${idx}`}
                  type="button"
                  onClick={() => setActiveIdx(idx)}
                  aria-label={`Slayd ${idx + 1}`}
                  className={`h-1.5 rounded-full transition-all cursor-pointer ${
                    idx === activeIdx
                      ? "w-6 bg-[#E50914]"
                      : s.slot_source === "manual" && editMode
                      ? "w-2 bg-white/80 hover:bg-white"
                      : "w-1.5 bg-white/35 hover:bg-white/70"
                  }`}
                />
              ))}
            </div>
          )}
        </div>
      ) : (
        <div className="rounded-2xl border border-dashed border-white/15 bg-black/30 px-6 py-12 text-center text-sm text-zinc-400">
          Bu kategoriyada hozircha nashr etilgan media yo&apos;q.
        </div>
      )}

      {/* Interactive 10-slot Drag & Drop Filmstrip directly beneath the live Hero */}
      {editMode && (
        <div className="grid grid-cols-2 sm:grid-cols-5 lg:grid-cols-10 gap-2">
          {slotPositions.map((pos) => {
            const slide = slides.find((s) => s.slot_position === pos);
            const isActive = activeIdx === pos - 1;
            const isManual = slide?.slot_source === "manual";
            const isSelected = selectedPosition === pos;
            const isDropTarget = hoverDropPos === pos;
            const canAcceptDrop = Boolean(activeDrag);

            return (
              <div
                key={pos}
                draggable={Boolean(slide)}
                onDragStart={(e) => {
                  if (!slide) return;
                  e.dataTransfer.effectAllowed = "move";
                  e.dataTransfer.setData(
                    "text/plain",
                    JSON.stringify({ origin: "slot", section: "hero", category, fromPos: pos, item: slide })
                  );
                  onDragStartSlot(pos, slide);
                }}
                onDragEnd={() => {
                  setHoverDropPos(null);
                  onDragEnd();
                }}
                onDragOver={(e) => {
                  e.preventDefault();
                  setHoverDropPos(pos);
                }}
                onDragLeave={() => setHoverDropPos((prev) => (prev === pos ? null : prev))}
                onDrop={(e) => {
                  e.preventDefault();
                  setHoverDropPos(null);
                  onDropOnSlot(pos, parseDragPayload(e));
                }}
                onClick={() => {
                  if (slide) setActiveIdx(pos - 1);
                  else onSelectSlotToPick(pos);
                }}
                className={`group relative rounded-xl overflow-hidden border transition cursor-pointer select-none bg-[#121317] ${
                  isDropTarget
                    ? "border-[#E50914] ring-2 ring-[#E50914]/60 scale-[1.03]"
                    : isSelected
                    ? "border-[#E50914] ring-1 ring-[#E50914]/50"
                    : isActive
                    ? "border-[#E50914]"
                    : isManual
                    ? "border-[#E50914]/45 hover:border-[#E50914]"
                    : canAcceptDrop
                    ? "border-dashed border-white/30 hover:border-[#E50914]"
                    : "border-white/10 hover:border-white/30"
                }`}
              >
                <div className="aspect-[16/10] w-full relative overflow-hidden bg-zinc-900">
                  {slide?.poster_url ? (
                    <img
                      src={slide.poster_url}
                      alt={slide.title}
                      className="w-full h-full object-cover"
                    />
                  ) : (
                    <div className="w-full h-full flex items-center justify-center text-zinc-600">
                      <span className="material-symbols-outlined text-lg">add</span>
                    </div>
                  )}
                  <div className="absolute inset-0 bg-gradient-to-t from-black/85 via-black/20 to-transparent" />

                  <span
                    className={`absolute top-1 left-1 px-1.5 py-0.5 rounded text-[9px] font-black leading-none ${
                      isManual ? "bg-[#E50914] text-white" : "bg-black/75 text-zinc-300 border border-white/15"
                    }`}
                  >
                    #{pos} {isManual ? "Q" : "A"}
                  </span>

                  {slide && (
                    <div className="absolute top-1 right-1 flex items-center gap-0.5 opacity-0 group-hover:opacity-100 transition">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onSelectSlotToPick(pos);
                        }}
                        className="w-5 h-5 rounded bg-black/80 hover:bg-[#E50914] text-white flex items-center justify-center"
                        title="Almashtirish"
                      >
                        <span className="material-symbols-outlined text-[12px]">edit</span>
                      </button>
                      {isManual && (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onUnpinSlot(pos);
                          }}
                          className="w-5 h-5 rounded bg-black/80 hover:bg-[#E50914] text-white flex items-center justify-center"
                          title="Avtoga qaytarish"
                        >
                          <span className="material-symbols-outlined text-[12px]">close</span>
                        </button>
                      )}
                    </div>
                  )}

                  <div className="absolute bottom-1 left-1.5 right-1.5 flex items-center justify-between gap-1">
                    <span className="text-[9px] font-bold text-white truncate">
                      {slide ? slide.title : "Qo'shish"}
                    </span>
                  </div>
                </div>

                {/* Mobile / touch quick reorder */}
                {slide && (
                  <div className="flex items-center justify-between px-1 py-0.5 bg-black/60 border-t border-white/5 text-zinc-400">
                    <button
                      type="button"
                      disabled={pos <= 1}
                      onClick={(e) => {
                        e.stopPropagation();
                        onMoveSlot(pos, pos - 1);
                      }}
                      className="disabled:opacity-25 hover:text-white"
                      aria-label="Chapga surish"
                    >
                      <span className="material-symbols-outlined text-[14px]">chevron_left</span>
                    </button>
                    <span className="text-[9px] font-semibold">
                      {isManual ? "Qo'lda" : "Avto"}
                    </span>
                    <button
                      type="button"
                      disabled={pos >= MAX_SLOTS}
                      onClick={(e) => {
                        e.stopPropagation();
                        onMoveSlot(pos, pos + 1);
                      }}
                      className="disabled:opacity-25 hover:text-white"
                      aria-label="O'ngga surish"
                    >
                      <span className="material-symbols-outlined text-[14px]">chevron_right</span>
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
