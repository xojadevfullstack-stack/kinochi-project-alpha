"use client";

import React, { useEffect, useMemo, useState } from "react";
import DraggableModal from "@/components/DraggableModal";
import { CollectionRecord } from "@/components/CollectionFormModal";
import TmdbCollectionModal from "@/components/TmdbCollectionModal";
import { fetchApi } from "@/lib/api";
import {
  filterCollectionItemsByQuery,
  reorderItemsByDrag,
  resolveCollectionMode,
  sortCollectionItemsByYear,
} from "@/lib/collectionHelpers.mjs";

export interface CollectionItemRecord {
  id: number;
  collection_id: number;
  movie_id?: number | null;
  series_id?: number | null;
  chronological_order: number;
  release_order: number;
  timeline_event_desc?: string | null;
  is_locked: boolean;
  movie?: {
    id: number;
    title: string;
    code: string;
    release_year?: number | null;
  } | null;
  series?: {
    id: number;
    title: string;
    release_year?: number | null;
  } | null;
}

interface SearchCandidate {
  key: string;
  kind: "movie" | "series";
  id: number;
  title: string;
  code?: string;
  year?: number | null;
  poster_url?: string | null;
}

interface CollectionItemsModalProps {
  collection: CollectionRecord | null;
  onClose: () => void;
  onChanged: () => void;
  onNotify: (msg: string) => void;
}

const CANON_PRESETS = [
  "mcu",
  "harry-potter",
  "middle-earth",
  "transformers",
  "fast-and-furious",
  "dceu",
  "dune",
  "winter-vibe",
];

export default function CollectionItemsModal({
  collection,
  onClose,
  onChanged,
  onNotify,
}: CollectionItemsModalProps) {
  const [items, setItems] = useState<CollectionItemRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [dragIdx, setDragIdx] = useState<number | null>(null);
  const [reordering, setReordering] = useState(false);
  const [autoFilling, setAutoFilling] = useState(false);
  const [tmdbModalOpen, setTmdbModalOpen] = useState(false);

  // Inline item editor state
  const [editingItemId, setEditingItemId] = useState<number | null>(null);
  const [editDraft, setEditDraft] = useState({
    chronological_order: 1,
    release_order: 1,
    timeline_event_desc: "",
  });
  const [savingItem, setSavingItem] = useState(false);

  // Search & batch add state
  const [mediaQuery, setMediaQuery] = useState("");
  const [mediaResults, setMediaResults] = useState<SearchCandidate[]>([]);
  const [searchingMedia, setSearchingMedia] = useState(false);
  const [selectedCands, setSelectedCands] = useState<Record<string, SearchCandidate>>({});
  const [batchAdding, setBatchAdding] = useState(false);
  const [itemFilter, setItemFilter] = useState("");

  const mode = collection
    ? resolveCollectionMode(collection.category_type, collection.is_franchise)
    : "franchise";
  const isChronology = mode === "chronology";

  const existingKeys = useMemo(() => {
    const keys = new Set<string>();
    for (const it of items) {
      if (it.movie_id) keys.add(`movie_${it.movie_id}`);
      if (it.series_id) keys.add(`series_${it.series_id}`);
    }
    return keys;
  }, [items]);

  const loadItems = async (colId: number) => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const data = await fetchApi(`/collections/admin/${colId}/detail`);
      setItems(data.items || []);
    } catch (e: any) {
      setErrorMsg("Elementlarni yuklashda xato: " + (e.message || "Noma'lum"));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!collection) {
      setItems([]);
      setMediaQuery("");
      setMediaResults([]);
      setSelectedCands({});
      setEditingItemId(null);
      return;
    }
    loadItems(collection.id);
    setMediaQuery("");
    setItemFilter("");
    setMediaResults([]);
    setSelectedCands({});
    setEditingItemId(null);
  }, [collection]);

  useEffect(() => {
    const q = mediaQuery.trim();
    if (!collection || q.length < 2) {
      setMediaResults([]);
      return;
    }
    const timer = setTimeout(async () => {
      setSearchingMedia(true);
      try {
        const [mRes, sRes] = await Promise.all([
          fetchApi(`/movies?search=${encodeURIComponent(q)}&limit=10&publish_status=all`).catch(
            () => ({ items: [] })
          ),
          fetchApi(`/series?search=${encodeURIComponent(q)}&limit=6&publish_status=all`).catch(
            () => ({ items: [] })
          ),
        ]);
        const moviesList: SearchCandidate[] = (mRes?.items || []).map((m: any) => ({
          key: `movie_${m.id}`,
          kind: "movie",
          id: m.id,
          title: m.title,
          code: m.code,
          year: m.release_year,
          poster_url: m.poster_url,
        }));
        const seriesList: SearchCandidate[] = (sRes?.items || []).map((s: any) => ({
          key: `series_${s.id}`,
          kind: "series",
          id: s.id,
          title: s.title,
          code: `s_${s.id}`,
          year: s.release_year,
          poster_url: s.poster_url,
        }));
        setMediaResults([...moviesList, ...seriesList]);
      } finally {
        setSearchingMedia(false);
      }
    }, 300);
    return () => clearTimeout(timer);
  }, [mediaQuery, collection]);

  const persistReorder = async (nextItems: CollectionItemRecord[]) => {
    if (!collection) return;
    const normalized = nextItems.map((it, idx) => ({ ...it, chronological_order: idx + 1 }));
    setItems(normalized);
    setReordering(true);
    setErrorMsg(null);
    try {
      await fetchApi(`/collections/${collection.id}/reorder`, {
        method: "PUT",
        body: JSON.stringify({ item_ids: normalized.map((i) => i.id) }),
      });
    } catch (e: any) {
      setErrorMsg("Tartibni saqlashda xato: " + e.message);
      await loadItems(collection.id);
    } finally {
      setReordering(false);
    }
  };

  const handleSortByYear = async () => {
    if (items.length < 2) return;
    const sorted = sortCollectionItemsByYear(items);
    await persistReorder(sorted);
    onChanged();
    onNotify("Yil bo'yicha tartiblandi.");
  };

  const handleNormalizeNumbers = async () => {
    if (items.length === 0) return;
    await persistReorder(items);
    onChanged();
    onNotify("Raqamlar 1.." + items.length + " ko'rinishida tartiblandi.");
  };

  const handleAutoFillCanon = async () => {
    if (!collection) return;
    setAutoFilling(true);
    setErrorMsg(null);
    try {
      const res = await fetchApi(`/collections/${collection.id}/auto-fill-canon`, {
        method: "POST",
      });
      await loadItems(collection.id);
      onChanged();
      onNotify(`Canon: ${res.added} ta yangi qo'shildi (${res.matched}/${res.total_blueprint} mos).`);
    } catch (e: any) {
      setErrorMsg(e.message || "Avto-to'ldirishda xatolik");
    } finally {
      setAutoFilling(false);
    }
  };

  const handleSaveInlineEdit = async (itemId: number) => {
    if (!collection || savingItem) return;
    setSavingItem(true);
    setErrorMsg(null);
    try {
      await fetchApi(`/collections/items/${itemId}`, {
        method: "PUT",
        body: JSON.stringify({
          chronological_order: Number(editDraft.chronological_order) || 1,
          release_order: Number(editDraft.release_order) || 1,
          timeline_event_desc: editDraft.timeline_event_desc.trim() || null,
        }),
      });
      setEditingItemId(null);
      await loadItems(collection.id);
      onNotify("Element yangilandi.");
    } catch (e: any) {
      setErrorMsg("Tahrirlashda xato: " + e.message);
    } finally {
      setSavingItem(false);
    }
  };

  const handleToggleLock = async (item: CollectionItemRecord) => {
    try {
      await fetchApi(`/collections/items/${item.id}`, {
        method: "PUT",
        body: JSON.stringify({ is_locked: !item.is_locked }),
      });
      setItems((prev) =>
        prev.map((it) => (it.id === item.id ? { ...it, is_locked: !it.is_locked } : it))
      );
    } catch (e: any) {
      setErrorMsg("Statusni o'zgartirishda xato: " + e.message);
    }
  };

  const handleDeleteItem = async (itemId: number) => {
    try {
      await fetchApi(`/collections/items/${itemId}`, { method: "DELETE" });
      setItems((prev) => prev.filter((it) => it.id !== itemId));
      onChanged();
    } catch (e: any) {
      setErrorMsg("O'chirishda xato: " + e.message);
    }
  };

  const handleAddCandidates = async (candidates: SearchCandidate[]) => {
    if (!collection || candidates.length === 0 || batchAdding) return;
    setBatchAdding(true);
    setErrorMsg(null);
    try {
      const res = await fetchApi(`/collections/${collection.id}/items/batch`, {
        method: "POST",
        body: JSON.stringify({
          items: candidates.map((c) => ({
            movie_id: c.kind === "movie" ? c.id : null,
            series_id: c.kind === "series" ? c.id : null,
            timeline_event_desc: isChronology && c.year ? `${c.year}-yil` : null,
            is_locked: isChronology,
          })),
        }),
      });
      setSelectedCands({});
      await loadItems(collection.id);
      onChanged();
      onNotify(`${res.added} ta qo'shildi${res.skipped ? ` (${res.skipped} ta mavjud edi)` : ""}.`);
    } catch (e: any) {
      setErrorMsg("Qo'shishda xato: " + e.message);
    } finally {
      setBatchAdding(false);
    }
  };

  const toggleCandidate = (cand: SearchCandidate) => {
    setSelectedCands((prev) => {
      const next = { ...prev };
      if (next[cand.key]) delete next[cand.key];
      else next[cand.key] = cand;
      return next;
    });
  };

  const visibleItems = useMemo(
    () => filterCollectionItemsByQuery(items, itemFilter),
    [items, itemFilter]
  );
  const selectedList = Object.values(selectedCands);
  const modeTitle =
    mode === "theme" ? "Mavzu elementlari" : mode === "chronology" ? "Xronologiya tartibi" : "Franshiza elementlari";

  return (
    <DraggableModal
      isOpen={Boolean(collection)}
      onClose={onClose}
      title={collection ? `${collection.name} — ${modeTitle}` : modeTitle}
      subtitle={
        isChronology
          ? "Sudrab yoki yil bo'yicha tartiblang, voqea davrini inline tahrirlang"
          : "Bir nechta kino/serial belgilab qo'shing va tartibini sudrab sozlang"
      }
      maxWidthClass="max-w-4xl"
      headerExtra={
        collection ? (
          <div className="flex items-center gap-1.5">
            {items.length > 0 && (
              <button
                type="button"
                onClick={handleNormalizeNumbers}
                disabled={reordering}
                className="px-2.5 py-1.5 rounded-xl bg-white/5 hover:bg-white/10 border border-white/10 text-white text-xs font-semibold"
                title="Dublikat va uzilgan raqamlarni 1..N ga to'g'rilash"
              >
                🔢 1..N
              </button>
            )}
            {items.length > 1 && (
              <button
                type="button"
                onClick={handleSortByYear}
                disabled={reordering}
                className="px-2.5 py-1.5 rounded-xl bg-white/5 hover:bg-white/10 border border-white/10 text-white text-xs font-semibold"
                title="Chiqish yili bo'yicha saralash"
              >
                📅 Yil bo&apos;yicha
              </button>
            )}
            {CANON_PRESETS.includes(collection.slug) && (
              <button
                type="button"
                onClick={handleAutoFillCanon}
                disabled={autoFilling}
                className="px-3 py-1.5 rounded-xl bg-primary-container/20 hover:bg-primary-container border border-primary-container/40 text-white text-xs font-bold transition-colors disabled:opacity-50"
              >
                {autoFilling ? "..." : "✨ Canon Avto"}
              </button>
            )}
            <button
              type="button"
              onClick={() => setTmdbModalOpen(true)}
              className="px-3 py-1.5 rounded-xl bg-primary-container hover:opacity-90 text-white text-xs font-bold transition-opacity"
            >
              🎬 TMDb Avto
            </button>
          </div>
        ) : null
      }
    >
      <div className="space-y-5">
        {errorMsg && (
          <div className="p-3 rounded-xl bg-red-500/15 border border-red-500/30 text-xs text-red-200">
            {errorMsg}
          </div>
        )}

        {/* Current Items List */}
        <div>
          <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
            <span className="text-xs text-text-secondary">
              Elementlar ({items.length}) • Tartiblash uchun sudrang
            </span>
            <div className="flex items-center gap-2">
              {items.length > 4 && (
                <input
                  type="text"
                  value={itemFilter}
                  onChange={(e) => setItemFilter(e.target.value)}
                  placeholder="Ichidan qidirish..."
                  className="bg-surface-container border border-white/10 rounded-lg px-2.5 py-1 text-xs text-white focus:border-primary-container outline-none w-44"
                />
              )}
              {reordering && (
                <span className="text-[11px] text-primary-container font-semibold">
                  Tartib saqlanmoqda...
                </span>
              )}
            </div>
          </div>

          {loading ? (
            <div className="text-center py-8 text-text-secondary text-sm">Yuklanmoqda...</div>
          ) : items.length === 0 ? (
            <div className="text-center py-8 text-text-secondary text-sm border border-dashed border-white/10 rounded-xl">
              Hali film yoki serial qo&apos;shilmagan. Pastdan qidirib bir nechta tanlang.
            </div>
          ) : visibleItems.length === 0 ? (
            <div className="text-center py-6 text-text-secondary text-xs border border-dashed border-white/10 rounded-xl">
              &quot;{itemFilter}&quot; bo&apos;yicha ushbu ro&apos;yxatda topilmadi.
            </div>
          ) : (
            <div className="space-y-2">
              {visibleItems.map((item) => {
                const idx = items.findIndex((x) => x.id === item.id);
                const isEditing = editingItemId === item.id;
                return (
                  <div
                    key={item.id}
                    draggable={!isEditing}
                    onDragStart={() => !isEditing && setDragIdx(idx)}
                    onDragOver={(e) => e.preventDefault()}
                    onDrop={() => {
                      if (!isEditing && dragIdx !== null && dragIdx !== idx) {
                        persistReorder(reorderItemsByDrag(items, dragIdx, idx));
                      }
                      setDragIdx(null);
                    }}
                    className={`p-3 rounded-xl border transition-colors ${
                      dragIdx === idx
                        ? "bg-primary-container/15 border-primary-container"
                        : "bg-white/[0.03] hover:bg-white/[0.06] border-white/10"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2.5 min-w-0">
                        <span className="material-symbols-outlined text-text-secondary text-base shrink-0 cursor-grab">
                          drag_indicator
                        </span>
                        <div className="w-7 h-7 rounded-lg bg-primary-container/20 text-white font-black text-xs flex items-center justify-center shrink-0">
                          #{item.chronological_order}
                        </div>
                        <div className="min-w-0">
                          <div className="font-bold text-white text-xs sm:text-sm truncate">
                            {item.movie?.title || item.series?.title || "Noma'lum kontent"}
                            {item.series && (
                              <span className="ml-1.5 text-[10px] px-1.5 py-0.5 rounded bg-white/10 text-text-secondary">
                                Serial
                              </span>
                            )}
                          </div>
                          <div className="text-[11px] text-text-secondary flex flex-wrap items-center gap-2">
                            {item.movie?.code && <span className="font-mono">#{item.movie.code}</span>}
                            {(item.movie?.release_year || item.series?.release_year) && (
                              <span>{item.movie?.release_year || item.series?.release_year}</span>
                            )}
                            {isChronology && <span>Premyera: #{item.release_order}</span>}
                            {item.timeline_event_desc && (
                              <span className="text-primary-container truncate max-w-xs">
                                • {item.timeline_event_desc}
                              </span>
                            )}
                          </div>
                        </div>
                      </div>

                      <div className="flex items-center gap-1 shrink-0">
                        <button
                          type="button"
                          disabled={idx === 0}
                          onClick={() => persistReorder(reorderItemsByDrag(items, idx, idx - 1))}
                          className="p-1.5 rounded-lg bg-white/5 text-text-secondary hover:text-white disabled:opacity-25"
                          title="Yuqoriga"
                        >
                          <span className="material-symbols-outlined text-sm">arrow_upward</span>
                        </button>
                        <button
                          type="button"
                          disabled={idx === items.length - 1}
                          onClick={() => persistReorder(reorderItemsByDrag(items, idx, idx + 1))}
                          className="p-1.5 rounded-lg bg-white/5 text-text-secondary hover:text-white disabled:opacity-25"
                          title="Pastga"
                        >
                          <span className="material-symbols-outlined text-sm">arrow_downward</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            if (isEditing) {
                              setEditingItemId(null);
                            } else {
                              setEditingItemId(item.id);
                              setEditDraft({
                                chronological_order: item.chronological_order,
                                release_order: item.release_order,
                                timeline_event_desc: item.timeline_event_desc || "",
                              });
                            }
                          }}
                          className={`p-1.5 rounded-lg ${
                            isEditing
                              ? "bg-primary-container text-white"
                              : "bg-white/5 text-text-secondary hover:text-white"
                          }`}
                          title="Tartib va izohni tahrirlash"
                        >
                          <span className="material-symbols-outlined text-sm">edit</span>
                        </button>
                        {isChronology && (
                          <button
                            type="button"
                            onClick={() => handleToggleLock(item)}
                            className={`p-1.5 rounded-lg text-xs ${
                              item.is_locked
                                ? "bg-primary-container/20 text-white border border-primary-container/40"
                                : "bg-white/5 text-text-secondary"
                            }`}
                            title={item.is_locked ? "Tartib qulflangan" : "Tartib ochiq"}
                          >
                            <span className="material-symbols-outlined text-sm">
                              {item.is_locked ? "lock" : "lock_open"}
                            </span>
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => handleDeleteItem(item.id)}
                          className="p-1.5 rounded-lg text-red-400 hover:bg-red-500/20"
                          title="Olib tashlash"
                        >
                          <span className="material-symbols-outlined text-base">close</span>
                        </button>
                      </div>
                    </div>

                    {/* Inline Editor */}
                    {isEditing && (
                      <div className="mt-3 pt-3 border-t border-white/10 grid grid-cols-1 sm:grid-cols-12 gap-2 items-end">
                        <div className="sm:col-span-2">
                          <label className="block text-[10px] text-text-secondary mb-1">
                            {isChronology ? "Xrono #" : "Tartib #"}
                          </label>
                          <input
                            type="number"
                            min={1}
                            value={editDraft.chronological_order}
                            onChange={(e) =>
                              setEditDraft({
                                ...editDraft,
                                chronological_order: parseInt(e.target.value, 10) || 1,
                              })
                            }
                            className="w-full bg-surface-container border border-white/10 rounded-lg px-2.5 py-1.5 text-xs text-white"
                          />
                        </div>
                        {isChronology && (
                          <div className="sm:col-span-2">
                            <label className="block text-[10px] text-text-secondary mb-1">Premyera #</label>
                            <input
                              type="number"
                              min={1}
                              value={editDraft.release_order}
                              onChange={(e) =>
                                setEditDraft({
                                  ...editDraft,
                                  release_order: parseInt(e.target.value, 10) || 1,
                                })
                              }
                              className="w-full bg-surface-container border border-white/10 rounded-lg px-2.5 py-1.5 text-xs text-white"
                            />
                          </div>
                        )}
                        <div className={isChronology ? "sm:col-span-6" : "sm:col-span-8"}>
                          <label className="block text-[10px] text-text-secondary mb-1">
                            {isChronology ? "Voqea davri / Izoh" : "Qisqa izoh (ixtiyoriy)"}
                          </label>
                          <input
                            type="text"
                            value={editDraft.timeline_event_desc}
                            onChange={(e) =>
                              setEditDraft({ ...editDraft, timeline_event_desc: e.target.value })
                            }
                            placeholder={isChronology ? "Masalan: 1942 • Ikkinchi jahon urushi" : "Izoh..."}
                            className="w-full bg-surface-container border border-white/10 rounded-lg px-2.5 py-1.5 text-xs text-white"
                          />
                        </div>
                        <div className="sm:col-span-2 flex gap-1.5">
                          <button
                            type="button"
                            disabled={savingItem}
                            onClick={() => handleSaveInlineEdit(item.id)}
                            className="flex-1 bg-primary-container text-white py-1.5 px-2.5 rounded-lg text-xs font-bold min-h-[32px]"
                          >
                            {savingItem ? "..." : "Saqlash"}
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Multi-Select Live Search & Batch Add */}
        <div className="pt-4 border-t border-white/10 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="font-bold text-sm text-white flex items-center gap-1.5">
              <span className="material-symbols-outlined text-primary-container text-lg">playlist_add</span>
              <span>Bir nechta Kino / Serial tanlab qo&apos;shish</span>
            </h4>
            {selectedList.length > 0 && (
              <button
                type="button"
                disabled={batchAdding}
                onClick={() => handleAddCandidates(selectedList)}
                className="px-3.5 py-1.5 rounded-xl bg-primary-container text-white text-xs font-bold min-h-[36px]"
              >
                {batchAdding
                  ? "Qo'shilmoqda..."
                  : `+ Tanlanganlarni qo'shish (${selectedList.length})`}
              </button>
            )}
          </div>

          <div className="relative">
            <input
              type="text"
              placeholder="Kino yoki serial nomi/kodini yozing (kamida 2 belgi)..."
              value={mediaQuery}
              onChange={(e) => setMediaQuery(e.target.value)}
              className="w-full bg-surface-container border border-white/10 rounded-xl pl-9 pr-4 py-2.5 text-sm text-white focus:border-primary-container outline-none min-h-[44px]"
            />
            <span className="material-symbols-outlined absolute left-2.5 top-3 text-text-secondary text-lg">
              search
            </span>
            {searchingMedia && (
              <span className="absolute right-3 top-3.5 w-4 h-4 border-2 border-primary-container border-t-transparent rounded-full animate-spin" />
            )}
          </div>

          {mediaResults.length > 0 && (
            <div className="bg-surface-container-lowest border border-white/10 rounded-xl max-h-60 overflow-y-auto divide-y divide-white/5">
              {mediaResults.map((cand) => {
                const alreadyIn = existingKeys.has(cand.key);
                const checked = Boolean(selectedCands[cand.key]);
                return (
                  <div
                    key={cand.key}
                    className="flex items-center justify-between gap-2 p-2.5 hover:bg-white/5"
                  >
                    <label
                      className={`flex items-center gap-2.5 min-w-0 flex-1 ${
                        alreadyIn ? "opacity-50" : "cursor-pointer"
                      }`}
                    >
                      <input
                        type="checkbox"
                        disabled={alreadyIn}
                        checked={alreadyIn || checked}
                        onChange={() => toggleCandidate(cand)}
                        className="w-4 h-4 rounded accent-primary-container shrink-0"
                      />
                      {cand.poster_url ? (
                        <img
                          src={cand.poster_url}
                          alt=""
                          className="w-8 h-11 object-cover rounded shrink-0"
                        />
                      ) : (
                        <div className="w-8 h-11 bg-surface-container-high rounded shrink-0" />
                      )}
                      <div className="min-w-0">
                        <div className="text-xs sm:text-sm font-semibold text-white truncate">
                          {cand.title}
                        </div>
                        <div className="text-[11px] text-text-secondary">
                          {cand.kind === "movie" ? "🎬 Kino" : "📺 Serial"} • #{cand.code} •{" "}
                          {cand.year || "?"}
                        </div>
                      </div>
                    </label>
                    {alreadyIn ? (
                      <span className="text-[11px] px-2 py-1 rounded-lg bg-emerald-500/15 text-emerald-300 font-semibold shrink-0">
                        Qo&apos;shilgan
                      </span>
                    ) : (
                      <button
                        type="button"
                        disabled={batchAdding}
                        onClick={() => handleAddCandidates([cand])}
                        className="px-2.5 py-1.5 rounded-lg bg-white/5 hover:bg-primary-container text-white text-xs font-bold shrink-0"
                      >
                        + Qo&apos;shish
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
      {collection && (
        <TmdbCollectionModal
          isOpen={tmdbModalOpen}
          collectionId={collection.id}
          collectionName={collection.name}
          onClose={() => setTmdbModalOpen(false)}
          onApplied={async (msg) => {
            await loadItems(collection.id);
            onChanged();
            onNotify(msg);
          }}
        />
      )}
    </DraggableModal>
  );
}
