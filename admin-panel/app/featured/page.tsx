"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { fetchApi } from "@/lib/api";
import {
  CATEGORIES,
  MAX_SLOTS,
  extractPinnedMap,
  isTabDirty,
  mediaKey,
  mergePreviewSlots,
  placeItemAtPosition,
  reorderSlotsInDraft,
  serializePinnedItems,
  unpinPosition,
} from "@/lib/featuredHelpers.mjs";
import LiveHeroConstructor from "@/components/featured/LiveHeroConstructor";
import LiveTop10Constructor from "@/components/featured/LiveTop10Constructor";
import MediaPickerDrawer from "@/components/featured/MediaPickerDrawer";
import type {
  DragPayload,
  FeaturedCategory,
  FeaturedMediaItem,
  FeaturedSection,
  PickerTarget,
  PinnedMap,
  SectionCategoryMap,
} from "@/components/featured/types";

function makeEmptySectionMap<T>(factory: () => T): Record<FeaturedSection, SectionCategoryMap<T>> {
  const build = (): SectionCategoryMap<T> => ({
    all: factory(),
    movie: factory(),
    series: factory(),
    anime: factory(),
    dorama: factory(),
    cartoon: factory(),
  });
  return { hero: build(), top10: build() };
}

export default function FeaturedConstructorPage() {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const [editMode, setEditMode] = useState(true);
  const [heroCat, setHeroCat] = useState<FeaturedCategory>("all");
  const [top10Cat, setTop10Cat] = useState<FeaturedCategory>("all");

  const [savedPinned, setSavedPinned] = useState<Record<FeaturedSection, SectionCategoryMap<PinnedMap>>>(() =>
    makeEmptySectionMap(() => ({}))
  );
  const [draftPinned, setDraftPinned] = useState<Record<FeaturedSection, SectionCategoryMap<PinnedMap>>>(() =>
    makeEmptySectionMap(() => ({}))
  );
  const [autoPools, setAutoPools] = useState<Record<FeaturedSection, SectionCategoryMap<FeaturedMediaItem[]>>>(() =>
    makeEmptySectionMap(() => [])
  );

  const [pickerTarget, setPickerTarget] = useState<PickerTarget | null>(null);
  const [activeDrag, setActiveDrag] = useState<DragPayload | null>(null);

  const showToast = useCallback((type: "ok" | "err", text: string) => {
    setToast({ type, text });
    setTimeout(() => {
      setToast((prev) => (prev?.text === text ? null : prev));
    }, 3500);
  }, []);

  const loadResolved = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchApi("/featured/resolved");
      const nextSaved = makeEmptySectionMap<PinnedMap>(() => ({}));
      const nextDraft = makeEmptySectionMap<PinnedMap>(() => ({}));
      const nextPools = makeEmptySectionMap<FeaturedMediaItem[]>(() => []);

      for (const sec of ["hero", "top10"] as FeaturedSection[]) {
        for (const { key } of CATEGORIES) {
          const cat = key as FeaturedCategory;
          const items: FeaturedMediaItem[] = Array.isArray(data?.[sec]?.[cat]) ? data[sec][cat] : [];
          const pinned = extractPinnedMap(items) as PinnedMap;
          nextSaved[sec][cat] = { ...pinned };
          nextDraft[sec][cat] = { ...pinned };
          nextPools[sec][cat] = items;
        }
      }
      setSavedPinned(nextSaved);
      setDraftPinned(nextDraft);
      setAutoPools(nextPools);
    } catch (err: any) {
      setError(err?.message || "Ma'lumotlarni yuklashda xatolik yuz berdi.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadResolved();
  }, [loadResolved]);

  const dirtyList = useMemo(() => {
    const out: { section: FeaturedSection; category: FeaturedCategory }[] = [];
    for (const sec of ["hero", "top10"] as FeaturedSection[]) {
      for (const { key } of CATEGORIES) {
        const cat = key as FeaturedCategory;
        if (isTabDirty(draftPinned[sec][cat], savedPinned[sec][cat])) {
          out.push({ section: sec, category: cat });
        }
      }
    }
    return out;
  }, [draftPinned, savedPinned]);

  const hasUnsaved = dirtyList.length > 0;

  useEffect(() => {
    if (!hasUnsaved) return;
    const handler = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [hasUnsaved]);

  const heroDirtyMap = useMemo(() => {
    const map: Partial<Record<FeaturedCategory, boolean>> = {};
    for (const d of dirtyList) if (d.section === "hero") map[d.category] = true;
    return map;
  }, [dirtyList]);

  const top10DirtyMap = useMemo(() => {
    const map: Partial<Record<FeaturedCategory, boolean>> = {};
    for (const d of dirtyList) if (d.section === "top10") map[d.category] = true;
    return map;
  }, [dirtyList]);

  const heroSlides: FeaturedMediaItem[] = useMemo(
    () => mergePreviewSlots(draftPinned.hero[heroCat], autoPools.hero[heroCat], MAX_SLOTS),
    [draftPinned.hero, autoPools.hero, heroCat]
  );

  const top10Items: FeaturedMediaItem[] = useMemo(
    () => mergePreviewSlots(draftPinned.top10[top10Cat], autoPools.top10[top10Cat], MAX_SLOTS),
    [draftPinned.top10, autoPools.top10, top10Cat]
  );

  const activePickerPositions = useMemo(() => {
    if (!pickerTarget) return {};
    const list = pickerTarget.section === "hero" ? heroSlides : top10Items;
    const map: Record<string, number> = {};
    for (const item of list) {
      if (item.slot_position) map[mediaKey(item)] = item.slot_position;
    }
    return map;
  }, [pickerTarget, heroSlides, top10Items]);

  const applyPlace = useCallback(
    (section: FeaturedSection, category: FeaturedCategory, pos: number, item: FeaturedMediaItem) => {
      setDraftPinned((prev) => ({
        ...prev,
        [section]: {
          ...prev[section],
          [category]: placeItemAtPosition(prev[section][category], pos, item, MAX_SLOTS),
        },
      }));
    },
    []
  );

  const applyReorder = useCallback(
    (section: FeaturedSection, category: FeaturedCategory, fromPos: number, toPos: number) => {
      const currentResolved =
        section === "hero"
          ? mergePreviewSlots(draftPinned.hero[category], autoPools.hero[category], MAX_SLOTS)
          : mergePreviewSlots(draftPinned.top10[category], autoPools.top10[category], MAX_SLOTS);
      setDraftPinned((prev) => ({
        ...prev,
        [section]: {
          ...prev[section],
          [category]: reorderSlotsInDraft(prev[section][category], currentResolved, fromPos, toPos, MAX_SLOTS),
        },
      }));
    },
    [draftPinned, autoPools]
  );

  const applyUnpin = useCallback((section: FeaturedSection, category: FeaturedCategory, pos: number) => {
    setDraftPinned((prev) => ({
      ...prev,
      [section]: {
        ...prev[section],
        [category]: unpinPosition(prev[section][category], pos),
      },
    }));
  }, []);

  const handleDropOnSlot = useCallback(
    (
      section: FeaturedSection,
      category: FeaturedCategory,
      targetPos: number,
      fallbackPayload?: DragPayload
    ) => {
      const payload = fallbackPayload || activeDrag;
      setActiveDrag(null);
      if (!payload?.item) return;
      if (payload.origin === "slot" && payload.section === section && payload.category === category && payload.fromPos) {
        applyReorder(section, category, payload.fromPos, targetPos);
      } else {
        applyPlace(section, category, targetPos, payload.item);
      }
    },
    [activeDrag, applyPlace, applyReorder]
  );

  const handleSaveAll = async () => {
    if (!hasUnsaved) return;
    setSaving(true);
    try {
      const nextSaved = { hero: { ...savedPinned.hero }, top10: { ...savedPinned.top10 } };
      const nextDraft = { hero: { ...draftPinned.hero }, top10: { ...draftPinned.top10 } };
      const nextPools = { hero: { ...autoPools.hero }, top10: { ...autoPools.top10 } };

      for (const { section, category } of dirtyList) {
        const itemsPayload = serializePinnedItems(draftPinned[section][category]);
        const res = await fetchApi(`/featured/${section}/${category}`, {
          method: "PUT",
          body: JSON.stringify({ items: itemsPayload }),
        });
        const resolvedItems: FeaturedMediaItem[] = Array.isArray(res?.items) ? res.items : [];
        const syncedPinned = extractPinnedMap(resolvedItems) as PinnedMap;
        nextSaved[section][category] = { ...syncedPinned };
        nextDraft[section][category] = { ...syncedPinned };
        nextPools[section][category] = resolvedItems;
      }

      setSavedPinned(nextSaved);
      setDraftPinned(nextDraft);
      setAutoPools(nextPools);
      showToast("ok", `${dirtyList.length} ta bo'lim muvaffaqiyatli saqlandi va saytda yangilandi.`);
    } catch (err: any) {
      showToast("err", err?.message || "Saqlashda xatolik yuz berdi.");
    } finally {
      setSaving(false);
    }
  };

  const handleRevertDraft = () => {
    const reverted = makeEmptySectionMap<PinnedMap>(() => ({}));
    for (const sec of ["hero", "top10"] as FeaturedSection[]) {
      for (const { key } of CATEGORIES) {
        const cat = key as FeaturedCategory;
        reverted[sec][cat] = { ...savedPinned[sec][cat] };
      }
    }
    setDraftPinned(reverted);
    showToast("ok", "Saqlanmagan o'zgarishlar bekor qilindi.");
  };

  const handleClearCurrentToAuto = (section: FeaturedSection, category: FeaturedCategory) => {
    setDraftPinned((prev) => ({
      ...prev,
      [section]: {
        ...prev[section],
        [category]: {},
      },
    }));
    showToast("ok", "Tozalandi — saqlasangiz to'liq aqlli avto rejimga qaytadi.");
  };

  const handlePickerSelect = (item: FeaturedMediaItem) => {
    if (!pickerTarget) return;
    applyPlace(pickerTarget.section, pickerTarget.category, pickerTarget.position, item);
    showToast("ok", `"${item.title}" #${pickerTarget.position} o'ringa qo'yildi (Saqlash ni bosing).`);
  };

  return (
    <div className="min-h-screen bg-[#09090B] text-white pb-16">
      {/* Sticky Constructor Control Bar (NO mode toggle — automatic 3-mode smart logic!) */}
      <div className="sticky top-0 z-30 bg-[#09090B]/95 backdrop-blur-xl border-b border-white/10 -mx-4 sm:-mx-6 lg:-mx-8 px-4 sm:px-6 lg:px-8 py-3 mb-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-9 h-9 rounded-xl bg-[#E50914]/15 border border-[#E50914]/40 flex items-center justify-center shrink-0">
              <span className="material-symbols-outlined text-[#E50914] text-xl">view_carousel</span>
            </div>
            <div className="min-w-0">
              <h1 className="text-base sm:text-lg font-extrabold tracking-tight leading-none">
                Vitrina &amp; TOP 10 Konstruktori
              </h1>
              <p className="text-[11px] text-zinc-400 mt-1 truncate">
                {hasUnsaved ? (
                  <span className="text-[#E50914] font-bold">
                    Saqlanmagan o&apos;zgarishlar: {dirtyList.length} ta bo&apos;lim
                  </span>
                ) : (
                  "Saytda qanday ko'rinsa — shu yerda real vaqtda tahrirlang."
                )}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            <button
              type="button"
              onClick={() => setEditMode((v) => !v)}
              className="px-3 py-2 rounded-xl bg-white/5 hover:bg-white/10 border border-white/10 text-xs font-bold text-white flex items-center gap-1.5 transition"
            >
              <span className="material-symbols-outlined text-[16px]">
                {editMode ? "visibility" : "edit"}
              </span>
              {editMode ? "Ko'rish" : "Tahrirlash"}
            </button>

            <button
              type="button"
              onClick={() =>
                setPickerTarget({
                  section: "top10",
                  category: top10Cat,
                  position: 1,
                })
              }
              className="px-3 py-2 rounded-xl bg-white/5 hover:bg-white/10 border border-white/10 text-xs font-bold text-white flex items-center gap-1.5 transition"
            >
              <span className="material-symbols-outlined text-[16px] text-[#E50914]">add</span>
              Bazadan qidirish
            </button>

            <button
              type="button"
              disabled={!hasUnsaved || saving}
              onClick={handleRevertDraft}
              className="px-3 py-2 rounded-xl bg-white/5 hover:bg-white/10 border border-white/10 text-xs font-bold text-zinc-300 disabled:opacity-35 transition"
            >
              Bekor qilish
            </button>

            <button
              type="button"
              disabled={!hasUnsaved || saving}
              onClick={handleSaveAll}
              className="px-4 py-2 rounded-xl bg-[#E50914] hover:bg-[#B80710] disabled:opacity-40 text-white text-xs font-black uppercase tracking-wider flex items-center gap-1.5 shadow-lg transition"
            >
              <span className="material-symbols-outlined text-[16px]">save</span>
              {saving ? "Saqlanmoqda..." : "Saqlash"}
            </button>
          </div>
        </div>
      </div>

      {/* Toast Notification */}
      {toast && (
        <div
          className={`fixed bottom-5 right-5 z-50 px-4 py-3 rounded-xl border shadow-2xl text-xs font-bold flex items-center gap-2 ${
            toast.type === "ok"
              ? "bg-[#121317] border-[#E50914]/60 text-white"
              : "bg-red-950/90 border-red-500 text-red-100"
          }`}
        >
          <span className="material-symbols-outlined text-base text-[#E50914]">
            {toast.type === "ok" ? "check_circle" : "error"}
          </span>
          <span>{toast.text}</span>
        </div>
      )}

      {loading ? (
        <div className="space-y-8">
          <div className="h-[320px] rounded-3xl bg-white/5 animate-pulse" />
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-4">
            {Array.from({ length: 10 }).map((_, idx) => (
              <div key={idx} className="aspect-[2/3] rounded-2xl bg-white/5 animate-pulse" />
            ))}
          </div>
        </div>
      ) : error ? (
        <div className="rounded-2xl border border-red-500/40 bg-red-500/10 p-6 text-center space-y-3">
          <p className="text-sm text-red-200">{error}</p>
          <button
            type="button"
            onClick={loadResolved}
            className="px-4 py-2 rounded-xl bg-[#E50914] text-white text-xs font-bold"
          >
            Qayta yuklash
          </button>
        </div>
      ) : (
        <div className={`space-y-12 transition-all ${pickerTarget ? "xl:pr-[390px]" : ""}`}>
          {/* 1. Live Hero Banner Constructor */}
          <div className="space-y-2">
            <LiveHeroConstructor
              category={heroCat}
              onCategoryChange={setHeroCat}
              dirtyCategories={heroDirtyMap}
              slides={heroSlides}
              editMode={editMode}
              selectedPosition={
                pickerTarget?.section === "hero" && pickerTarget?.category === heroCat
                  ? pickerTarget.position
                  : null
              }
              activeDrag={activeDrag}
              onSelectSlotToPick={(position) =>
                setPickerTarget({ section: "hero", category: heroCat, position })
              }
              onDragStartSlot={(fromPos, item) =>
                setActiveDrag({ origin: "slot", section: "hero", category: heroCat, fromPos, item })
              }
              onDragEnd={() => setActiveDrag(null)}
              onDropOnSlot={(pos, payload) => handleDropOnSlot("hero", heroCat, pos, payload)}
              onMoveSlot={(fromPos, toPos) => applyReorder("hero", heroCat, fromPos, toPos)}
              onUnpinSlot={(pos) => applyUnpin("hero", heroCat, pos)}
            />
            {editMode && Object.keys(draftPinned.hero[heroCat] || {}).length > 0 && (
              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={() => handleClearCurrentToAuto("hero", heroCat)}
                  className="text-[11px] font-bold text-zinc-400 hover:text-[#E50914] flex items-center gap-1 transition"
                >
                  <span className="material-symbols-outlined text-[14px]">restart_alt</span>
                  Hero ({CATEGORIES.find((c) => c.key === heroCat)?.label}) ni to&apos;liq avtoga qaytarish
                </button>
              </div>
            )}
          </div>

          <div className="border-t border-white/10" />

          {/* 2. Live TOP 10 Constructor */}
          <div className="space-y-2">
            <LiveTop10Constructor
              category={top10Cat}
              onCategoryChange={setTop10Cat}
              dirtyCategories={top10DirtyMap}
              items={top10Items}
              editMode={editMode}
              selectedPosition={
                pickerTarget?.section === "top10" && pickerTarget?.category === top10Cat
                  ? pickerTarget.position
                  : null
              }
              activeDrag={activeDrag}
              onSelectSlotToPick={(position) =>
                setPickerTarget({ section: "top10", category: top10Cat, position })
              }
              onDragStartSlot={(fromPos, item) =>
                setActiveDrag({ origin: "slot", section: "top10", category: top10Cat, fromPos, item })
              }
              onDragEnd={() => setActiveDrag(null)}
              onDropOnSlot={(pos, payload) => handleDropOnSlot("top10", top10Cat, pos, payload)}
              onMoveSlot={(fromPos, toPos) => applyReorder("top10", top10Cat, fromPos, toPos)}
              onUnpinSlot={(pos) => applyUnpin("top10", top10Cat, pos)}
            />
            {editMode && Object.keys(draftPinned.top10[top10Cat] || {}).length > 0 && (
              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={() => handleClearCurrentToAuto("top10", top10Cat)}
                  className="text-[11px] font-bold text-zinc-400 hover:text-[#E50914] flex items-center gap-1 transition"
                >
                  <span className="material-symbols-outlined text-[14px]">restart_alt</span>
                  TOP 10 ({CATEGORIES.find((c) => c.key === top10Cat)?.label}) ni to&apos;liq avtoga qaytarish
                </button>
              </div>
            )}
          </div>
        </div>
      )}

      {/* DB Media Search Drawer */}
      <MediaPickerDrawer
        open={Boolean(pickerTarget)}
        onClose={() => setPickerTarget(null)}
        target={pickerTarget}
        activePositions={activePickerPositions}
        onSelect={handlePickerSelect}
        onDragStartItem={(item) => setActiveDrag({ origin: "picker", item })}
        onDragEndItem={() => setActiveDrag(null)}
      />
    </div>
  );
}
