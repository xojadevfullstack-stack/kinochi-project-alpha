"use client";

import React, { useEffect, useState } from "react";
import DraggableModal from "@/components/DraggableModal";
import FileDropzone from "@/components/FileDropzone";
import { fetchApi } from "@/lib/api";
import {
  modeToBackendFields,
  resolveCollectionMode,
  slugifyCollectionName,
} from "@/lib/collectionHelpers.mjs";

export type CollectionMode =
  | "theme"
  | "franchise"
  | "chronology"
  | "actor"
  | "director"
  | "composer"
  | "writer"
  | "studio";

export interface CollectionRecord {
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
}

interface CollectionFormModalProps {
  isOpen: boolean;
  editingCollection: CollectionRecord | null;
  defaultMode: CollectionMode;
  onClose: () => void;
  onSaved: (message: string) => void;
}

const MODE_OPTIONS: {
  id: CollectionMode;
  icon: string;
  label: string;
  hint: string;
}[] = [
  {
    id: "franchise",
    icon: "collections_bookmark",
    label: "Franshizalar",
    hint: "Kino seriyalari (Forsaj, Garri Potter, Dyuna...)",
  },
  {
    id: "chronology",
    icon: "view_timeline",
    label: "Xronologiyalar",
    hint: "Voqea rivoji va chiqish yili ketma-ketligi",
  },
  {
    id: "actor",
    icon: "person",
    label: "Aktyorlar",
    hint: "Aktyor ishtirokidagi barcha kino va seriallar",
  },
  {
    id: "director",
    icon: "movie_edit",
    label: "Rejissyorlar",
    hint: "Rejissyor suratga olgan filmlar va seriallar",
  },
  {
    id: "composer",
    icon: "music_note",
    label: "Bastakorlar",
    hint: "Bastakor musiqasi bilan filmlar",
  },
  {
    id: "writer",
    icon: "edit_note",
    label: "Ssenaristlar",
    hint: "Ssenarist asarlari bo'yicha to'plam",
  },
  {
    id: "studio",
    icon: "apartment",
    label: "Studiyalar",
    hint: "Studiyalar (Pixar, Marvel, Ghibli, A24...)",
  },
  {
    id: "theme",
    icon: "auto_awesome_mosaic",
    label: "Mavzular",
    hint: "Kayfiyat, bayram yoki mavzuli sara kinolar",
  },
];

export default function CollectionFormModal({
  isOpen,
  editingCollection,
  defaultMode,
  onClose,
  onSaved,
}: CollectionFormModalProps) {
  const [mode, setMode] = useState<CollectionMode>(defaultMode);
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [slugTouched, setSlugTouched] = useState(false);
  const [description, setDescription] = useState("");
  const [posterUrl, setPosterUrl] = useState("");
  const [bannerUrl, setBannerUrl] = useState("");
  const [isActive, setIsActive] = useState(true);
  const [sortOrder, setSortOrder] = useState(0);

  const [uploadingField, setUploadingField] = useState<"poster" | "banner" | null>(null);
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) return;
    setErrorMsg(null);
    if (editingCollection) {
      setMode(resolveCollectionMode(editingCollection.category_type, editingCollection.is_franchise));
      setName(editingCollection.name);
      setSlug(editingCollection.slug);
      setSlugTouched(true);
      setDescription(editingCollection.description || "");
      setPosterUrl(editingCollection.poster_url || "");
      setBannerUrl(editingCollection.banner_url || "");
      setIsActive(editingCollection.is_active);
      setSortOrder(editingCollection.sort_order ?? 0);
    } else {
      setMode(defaultMode);
      setName("");
      setSlug("");
      setSlugTouched(false);
      setDescription("");
      setPosterUrl("");
      setBannerUrl("");
      setIsActive(true);
      setSortOrder(0);
    }
  }, [isOpen, editingCollection, defaultMode]);

  const handleImageUpload = async (file: File | null, target: "poster" | "banner") => {
    if (!file) return;
    setUploadingField(target);
    setErrorMsg(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await fetchApi("/posters/upload", { method: "POST", body: fd });
      if (!res?.poster_url) throw new Error("Rasm havolasi olinmadi");
      if (target === "poster") setPosterUrl(res.poster_url);
      else setBannerUrl(res.poster_url);
    } catch (e: any) {
      setErrorMsg("Rasm yuklashda xato: " + (e.message || "Noma'lum xato"));
    } finally {
      setUploadingField(null);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (saving) return;
    setSaving(true);
    setErrorMsg(null);
    try {
      const backendFields = modeToBackendFields(mode);
      const payload = {
        name: name.trim(),
        slug: slug.trim() || slugifyCollectionName(name),
        description: description.trim() || null,
        poster_url: posterUrl.trim() || null,
        banner_url: bannerUrl.trim() || null,
        category_type: backendFields.category_type,
        is_franchise: backendFields.is_franchise,
        is_active: isActive,
        sort_order: Number(sortOrder) || 0,
      };
      if (editingCollection) {
        await fetchApi(`/collections/${editingCollection.id}`, {
          method: "PUT",
          body: JSON.stringify(payload),
        });
        onSaved(`"${payload.name}" yangilandi.`);
      } else {
        await fetchApi("/collections", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        onSaved(`"${payload.name}" yaratildi.`);
      }
      onClose();
    } catch (e: any) {
      setErrorMsg("Saqlashda xato: " + (e.message || "Noma'lum xato"));
    } finally {
      setSaving(false);
    }
  };

  const activeModeLabel = MODE_OPTIONS.find((m) => m.id === mode)?.label || "To'plam";

  return (
    <DraggableModal
      isOpen={isOpen}
      onClose={() => !saving && onClose()}
      preventClose={saving}
      title={editingCollection ? `${activeModeLabel}ni Tahrirlash` : `Yangi ${activeModeLabel}`}
      subtitle="Turini tanlang — sayt va admin panelda avtomatik ajratiladi"
      maxWidthClass="max-w-2xl"
      footer={
        <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            disabled={saving}
            className="px-4 py-2.5 rounded-xl border border-white/10 text-xs sm:text-sm text-text-secondary hover:bg-white/5 min-h-[44px]"
          >
            Bekor qilish
          </button>
          <button
            type="submit"
            form="collection-form-modal"
            disabled={saving || uploadingField !== null}
            className="px-5 py-2.5 rounded-xl bg-primary-container text-white text-xs sm:text-sm font-bold min-h-[44px] disabled:opacity-50"
          >
            {saving ? "Saqlanmoqda..." : "Saqlash"}
          </button>
        </div>
      }
    >
      <form id="collection-form-modal" onSubmit={handleSubmit} className="space-y-4">
        {errorMsg && (
          <div className="p-3 rounded-xl bg-red-500/15 border border-red-500/30 text-xs text-red-200">
            {errorMsg}
          </div>
        )}

        {/* 3 Clear Mode Cards */}
        <div>
          <label className="block text-xs font-bold text-text-secondary mb-2">Turi</label>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
            {MODE_OPTIONS.map((opt) => {
              const selected = mode === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setMode(opt.id)}
                  className={`p-3 rounded-xl border text-left transition-all min-h-[44px] ${
                    selected
                      ? "bg-primary-container/15 border-primary-container text-white shadow-sm shadow-primary-container/20"
                      : "bg-white/[0.02] border-white/10 text-text-secondary hover:border-white/25 hover:text-white"
                  }`}
                >
                  <div className="flex items-center gap-2 font-bold text-xs sm:text-sm">
                    <span
                      className={`material-symbols-outlined text-lg ${
                        selected ? "text-primary-container" : "text-text-secondary"
                      }`}
                    >
                      {opt.icon}
                    </span>
                    <span>{opt.label}</span>
                  </div>
                  <p className="text-[11px] opacity-80 mt-1 leading-snug">{opt.hint}</p>
                </button>
              );
            })}
          </div>
        </div>

        {/* Name + Slug */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-bold text-text-secondary mb-1">Nomi</label>
            <input
              type="text"
              required
              value={name}
              onChange={(e) => {
                const val = e.target.value;
                setName(val);
                if (!slugTouched && !editingCollection) {
                  setSlug(slugifyCollectionName(val));
                }
              }}
              placeholder={
                mode === "theme"
                  ? "Masalan: Qishki kayfiyat"
                  : mode === "chronology"
                  ? "Masalan: Marvel Kinokoinoti (MCU)"
                  : "Masalan: Jeyson Steytem filmlari"
              }
              className="w-full bg-white/5 border border-white/10 rounded-xl px-3.5 py-2.5 text-white text-sm focus:border-primary-container outline-none min-h-[44px]"
            />
          </div>
          <div>
            <label className="block text-xs font-bold text-text-secondary mb-1">Slug (URL)</label>
            <input
              type="text"
              required
              value={slug}
              onChange={(e) => {
                setSlugTouched(true);
                setSlug(e.target.value);
              }}
              placeholder="mcu"
              className="w-full bg-white/5 border border-white/10 rounded-xl px-3.5 py-2.5 text-white text-sm font-mono focus:border-primary-container outline-none min-h-[44px]"
            />
          </div>
        </div>

        <div>
          <label className="block text-xs font-bold text-text-secondary mb-1">Tavsif</label>
          <textarea
            rows={2}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Foydalanuvchilar uchun qisqa izoh..."
            className="w-full bg-white/5 border border-white/10 rounded-xl px-3.5 py-2 text-white text-sm focus:border-primary-container outline-none"
          />
        </div>

        {/* Poster + Banner Drag-Drop or URL */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="space-y-2">
            <label className="block text-xs font-bold text-text-secondary">Poster</label>
            <FileDropzone
              file={null}
              accept="image/*"
              disabled={uploadingField !== null}
              onFileSelect={(f) => handleImageUpload(f, "poster")}
              label={uploadingField === "poster" ? "Yuklanmoqda..." : "Poster rasm tashlang"}
              hint="PNG / JPG / WEBP • Max 10 MB"
            />
            <input
              type="url"
              value={posterUrl}
              onChange={(e) => setPosterUrl(e.target.value)}
              placeholder="Yoki Poster URL kiriting..."
              className="w-full bg-white/5 border border-white/10 rounded-xl px-3 py-2 text-white text-xs outline-none focus:border-primary-container"
            />
          </div>
          <div className="space-y-2">
            <label className="block text-xs font-bold text-text-secondary">Banner (ixtiyoriy)</label>
            <FileDropzone
              file={null}
              accept="image/*"
              disabled={uploadingField !== null}
              onFileSelect={(f) => handleImageUpload(f, "banner")}
              label={uploadingField === "banner" ? "Yuklanmoqda..." : "Banner rasm tashlang"}
              hint="Gorizontal rasm • Max 10 MB"
            />
            <input
              type="url"
              value={bannerUrl}
              onChange={(e) => setBannerUrl(e.target.value)}
              placeholder="Yoki Banner URL kiriting..."
              className="w-full bg-white/5 border border-white/10 rounded-xl px-3 py-2 text-white text-xs outline-none focus:border-primary-container"
            />
          </div>
        </div>

        {/* Active + Sort order */}
        <div className="grid grid-cols-2 gap-3 pt-1 items-center">
          <label className="flex items-center gap-2.5 cursor-pointer text-xs sm:text-sm bg-white/[0.03] border border-white/10 rounded-xl px-3.5 py-2.5 min-h-[44px]">
            <input
              type="checkbox"
              checked={isActive}
              onChange={(e) => setIsActive(e.target.checked)}
              className="w-4 h-4 rounded accent-primary-container"
            />
            <span className="font-semibold text-white">Saytda faol</span>
          </label>
          <div>
            <input
              type="number"
              value={sortOrder}
              onChange={(e) => setSortOrder(parseInt(e.target.value, 10) || 0)}
              placeholder="Tartib (0)"
              aria-label="Tartib raqami"
              className="w-full bg-white/5 border border-white/10 rounded-xl px-3.5 py-2.5 text-white text-sm outline-none focus:border-primary-container min-h-[44px]"
            />
          </div>
        </div>
      </form>
    </DraggableModal>
  );
}
