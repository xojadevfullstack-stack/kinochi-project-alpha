"use client";

import React, { useEffect, useMemo, useState } from "react";
import { fetchApi } from "@/lib/api";
import {
  filterCollectionsByQuery,
  modeToBackendFields,
  slugifyCollectionName,
  toggleCollectionId,
} from "@/lib/collectionHelpers.mjs";
import type { CollectionMode } from "@/components/CollectionFormModal";

export interface CollectionOption {
  id: number;
  name: string;
  slug: string;
  category_type?: string | null;
  items_count?: number;
}

interface CollectionPickerFieldProps {
  selectedIds: number[];
  onChange: (nextIds: number[]) => void;
  disabled?: boolean;
}

const QUICK_MODE_OPTIONS: { id: CollectionMode; label: string }[] = [
  { id: "franchise", label: "Franshiza" },
  { id: "chronology", label: "Xronologiya" },
  { id: "theme", label: "Mavzu" },
  { id: "actor", label: "Aktyor" },
  { id: "director", label: "Rejissyor" },
  { id: "composer", label: "Bastakor" },
  { id: "writer", label: "Ssenarist" },
  { id: "studio", label: "Studiya" },
];

export default function CollectionPickerField({
  selectedIds,
  onChange,
  disabled = false,
}: CollectionPickerFieldProps) {
  const [collections, setCollections] = useState<CollectionOption[]>([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");

  const [showCreate, setShowCreate] = useState(false);
  const [newName, setNewName] = useState("");
  const [newMode, setNewMode] = useState<CollectionMode>("franchise");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setLoadError(null);
    fetchApi("/collections/admin/all")
      .then((data) => {
        if (!active) return;
        const list = Array.isArray(data) ? data : data?.items || [];
        setCollections(list);
      })
      .catch((err: any) => {
        if (!active) return;
        setLoadError(err?.message || "To'plamlarni yuklab bo'lmadi.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const filtered = useMemo(
    () => filterCollectionsByQuery(collections, searchQuery),
    [collections, searchQuery]
  );

  const selectedItems = useMemo(
    () => collections.filter((c) => selectedIds.includes(c.id)),
    [collections, selectedIds]
  );

  const handleCreateCollection = async () => {
    const trimmed = newName.trim();
    if (!trimmed) {
      setCreateError("To'plam nomini kiriting.");
      return;
    }
    const slug = slugifyCollectionName(trimmed);
    if (!slug) {
      setCreateError("To'plam nomidan URL slug hosil qilib bo'lmadi.");
      return;
    }
    setCreating(true);
    setCreateError(null);
    try {
      const backendFields = modeToBackendFields(newMode);
      const created = await fetchApi("/collections", {
        method: "POST",
        body: JSON.stringify({
          name: trimmed,
          slug,
          category_type: backendFields.category_type,
          is_franchise: backendFields.is_franchise,
          is_active: true,
          sort_order: 0,
        }),
      });
      if (created?.id) {
        setCollections((prev) => [created, ...prev.filter((c) => c.id !== created.id)]);
        if (!selectedIds.includes(created.id)) {
          onChange([...selectedIds, created.id]);
        }
        setNewName("");
        setShowCreate(false);
      }
    } catch (err: any) {
      setCreateError(err?.message || "Yangi to'plam yaratishda xatolik.");
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="md:col-span-2 space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <label className="text-xs font-medium text-text-secondary flex items-center gap-2">
          <span>To&apos;plamlar</span>
          {selectedIds.length > 0 && (
            <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-primary-container/20 border border-primary-container/40 text-white">
              {selectedIds.length} ta tanlangan
            </span>
          )}
        </label>
        <button
          type="button"
          disabled={disabled}
          onClick={() => {
            setShowCreate((v) => !v);
            setCreateError(null);
          }}
          className="px-2.5 py-1 rounded-lg text-[11px] font-semibold border border-primary-container/40 bg-primary-container/15 hover:bg-primary-container text-white transition-colors flex items-center gap-1 disabled:opacity-50"
        >
          <span className="material-symbols-outlined text-[14px]">
            {showCreate ? "close" : "add"}
          </span>
          <span>{showCreate ? "Yopish" : "Yangi to'plam"}</span>
        </button>
      </div>

      {/* Inline Quick Create Box */}
      {showCreate && (
        <div className="p-3 rounded-xl bg-surface-container-high/50 border border-primary-container/30 space-y-2.5">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <input
              type="text"
              value={newName}
              onChange={(e) => {
                setNewName(e.target.value);
                if (createError) setCreateError(null);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  handleCreateCollection();
                }
              }}
              placeholder="Yangi to'plam nomi..."
              disabled={creating || disabled}
              className="sm:col-span-2 bg-surface-container-lowest border border-white/10 rounded-xl px-3 py-2 text-xs text-text-primary placeholder:text-text-secondary/60 focus:border-primary-container focus:outline-none"
            />
            <select
              value={newMode}
              onChange={(e) => setNewMode(e.target.value as CollectionMode)}
              disabled={creating || disabled}
              aria-label="To'plam turi"
              className="bg-surface-container-lowest border border-white/10 rounded-xl px-2.5 py-2 text-xs text-text-primary focus:border-primary-container focus:outline-none"
            >
              {QUICK_MODE_OPTIONS.map((opt) => (
                <option key={opt.id} value={opt.id}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
          {createError && (
            <p className="text-[11px] text-red-400">{createError}</p>
          )}
          <div className="flex justify-end">
            <button
              type="button"
              disabled={creating || disabled || !newName.trim()}
              onClick={handleCreateCollection}
              className="px-3.5 py-1.5 rounded-lg bg-primary-container hover:opacity-90 disabled:opacity-50 text-white text-xs font-semibold"
            >
              {creating ? "Yaratilmoqda..." : "Yaratish va tanlash"}
            </button>
          </div>
        </div>
      )}

      {/* Selected chips summary */}
      {selectedItems.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {selectedItems.map((col) => (
            <button
              key={`sel-${col.id}`}
              type="button"
              disabled={disabled}
              onClick={() => onChange(toggleCollectionId(selectedIds, col.id))}
              className="px-2.5 py-1 rounded-xl text-[11px] font-semibold bg-primary-container/25 border border-primary-container text-white flex items-center gap-1 hover:bg-primary-container/40 transition-colors"
            >
              <span>{col.name}</span>
              <span className="material-symbols-outlined text-[13px]">close</span>
            </button>
          ))}
        </div>
      )}

      {/* Search existing collections */}
      <div className="relative">
        <input
          type="text"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          disabled={disabled}
          placeholder="Mavjud to'plamni qidirish..."
          className="w-full bg-surface-container-lowest border border-white/10 rounded-xl pl-8 pr-3 py-2 text-xs text-text-primary placeholder:text-text-secondary/60 focus:border-primary-container focus:outline-none"
        />
        <span className="material-symbols-outlined absolute left-2.5 top-2 text-text-secondary text-[16px]">
          search
        </span>
      </div>

      {/* Existing collections chip list */}
      <div className="max-h-36 overflow-y-auto custom-scrollbar p-2 rounded-xl bg-surface-container-lowest/60 border border-white/5">
        {loading ? (
          <p className="text-xs text-text-secondary py-2 px-1">To&apos;plamlar yuklanmoqda...</p>
        ) : loadError ? (
          <p className="text-xs text-red-400 py-2 px-1">{loadError}</p>
        ) : filtered.length === 0 ? (
          <p className="text-xs text-text-secondary py-2 px-1">
            {searchQuery.trim()
              ? "Mos to'plam topilmadi."
              : "Hozircha to'plam yo'q. Yuqoridan yangisini yarating."}
          </p>
        ) : (
          <div className="flex flex-wrap gap-1.5">
            {filtered.map((col) => {
              const checked = selectedIds.includes(col.id);
              return (
                <button
                  key={col.id}
                  type="button"
                  disabled={disabled}
                  onClick={() => onChange(toggleCollectionId(selectedIds, col.id))}
                  className={`px-3 py-1.5 rounded-xl text-xs border transition-colors ${
                    checked
                      ? "bg-primary-container/20 border-primary-container text-white font-semibold"
                      : "bg-surface-container-lowest border-white/10 text-text-secondary hover:text-white"
                  }`}
                >
                  {col.name}
                  {typeof col.items_count === "number" ? (
                    <span className="ml-1 opacity-60">({col.items_count})</span>
                  ) : null}
                </button>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
