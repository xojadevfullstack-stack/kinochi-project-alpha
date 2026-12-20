"use client";

import React, { useEffect, useState } from "react";
import DraggableModal from "@/components/DraggableModal";
import { fetchApi } from "@/lib/api";

interface CollectionSummary {
  id: number;
  name: string;
  slug: string;
  items_count: number;
  category_type?: string;
}

interface QuickCollectionModalProps {
  isOpen: boolean;
  onClose: () => void;
  mediaType: "movie" | "series";
  targets: { id: number; title: string; release_year?: number | null }[];
  onSuccess: (message: string) => void;
}

export default function QuickCollectionModal({
  isOpen,
  onClose,
  mediaType,
  targets,
  onSuccess,
}: QuickCollectionModalProps) {
  const [collections, setCollections] = useState<CollectionSummary[]>([]);
  const [loadingCols, setLoadingCols] = useState(false);
  const [selectedColId, setSelectedColId] = useState<string>("");
  const [timelineDesc, setTimelineDesc] = useState("");
  const [isLocked, setIsLocked] = useState(true);
  const [notifySubscribers, setNotifySubscribers] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) {
      setErrorMsg(null);
      setTimelineDesc("");
      setNotifySubscribers(false);
      return;
    }
    setLoadingCols(true);
    fetchApi("/collections")
      .then((data) => {
        const list = Array.isArray(data) ? data : data?.items || [];
        setCollections(list);
        if (list.length > 0 && !selectedColId) {
          setSelectedColId(String(list[0].id));
        }
      })
      .catch((e: any) => setErrorMsg(e.message || "To'plamlarni yuklab bo'lmadi"))
      .finally(() => setLoadingCols(false));
  }, [isOpen]);

  const handleAssign = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedColId || targets.length === 0) return;
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const col = collections.find((c) => String(c.id) === selectedColId);
      let startOrder = (col?.items_count || 0) + 1;
      const sortedTargets = [...targets].sort(
        (a, b) => (a.release_year || 9999) - (b.release_year || 9999)
      );

      let added = 0;
      for (const t of sortedTargets) {
        await fetchApi(`/collections/${selectedColId}/items`, {
          method: "POST",
          body: JSON.stringify({
            movie_id: mediaType === "movie" ? t.id : null,
            series_id: mediaType === "series" ? t.id : null,
            chronological_order: startOrder,
            release_order: startOrder,
            timeline_event_desc: timelineDesc.trim() || null,
            is_locked: isLocked,
            notify_subscribers: notifySubscribers && added === sortedTargets.length - 1,
          }),
        });
        startOrder += 1;
        added += 1;
      }

      onSuccess(`${added} ta media "${col?.name || "To'plam"}" ga qo'shildi!`);
      onClose();
    } catch (e: any) {
      setErrorMsg(e.message || "To'plamga qo'shishda xatolik");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <DraggableModal
      isOpen={isOpen}
      onClose={() => !submitting && onClose()}
      preventClose={submitting}
      title="To'plam / Franshizaga qo'shish"
      subtitle={
        targets.length === 1
          ? targets[0].title
          : `${targets.length} ta tanlangan element (yili bo'yicha tartiblanadi)`
      }
      maxWidthClass="max-w-md"
      footer={
        <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            className="px-4 py-2.5 rounded-xl border border-white/10 text-xs sm:text-sm text-text-secondary hover:bg-white/5 min-h-[42px]"
          >
            Bekor qilish
          </button>
          <button
            type="submit"
            form="quick-collection-form"
            disabled={submitting || !selectedColId || loadingCols}
            className="px-5 py-2.5 rounded-xl bg-primary-container text-white text-xs sm:text-sm font-semibold hover:opacity-90 disabled:opacity-40 min-h-[42px]"
          >
            {submitting ? "Qo'shilmoqda..." : "To'plamga qo'shish"}
          </button>
        </div>
      }
    >
      <form id="quick-collection-form" onSubmit={handleAssign} className="space-y-4">
        {errorMsg && (
          <div className="p-3 rounded-xl bg-red-500/15 border border-red-500/30 text-xs text-red-300">
            {errorMsg}
          </div>
        )}

        <div>
          <label className="block text-xs font-medium text-text-secondary mb-1.5">
            To&apos;plamni tanlang
          </label>
          {loadingCols ? (
            <div className="text-xs text-text-secondary py-2">Yuklanmoqda...</div>
          ) : (
            <select
              value={selectedColId}
              onChange={(e) => setSelectedColId(e.target.value)}
              className="w-full bg-surface-container border border-white/10 rounded-xl px-3 py-2.5 text-sm text-text-primary focus:border-primary-container focus:outline-none"
            >
              {collections.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.items_count} ta)
                </option>
              ))}
            </select>
          )}
        </div>

        <div>
          <label className="block text-xs font-medium text-text-secondary mb-1.5">
            Voqea davri izohi (ixtiyoriy)
          </label>
          <input
            type="text"
            placeholder="Masalan: 1-qism • Boshlanish"
            value={timelineDesc}
            onChange={(e) => setTimelineDesc(e.target.value)}
            className="w-full bg-surface-container border border-white/10 rounded-xl px-3 py-2.5 text-sm text-text-primary focus:border-primary-container focus:outline-none"
          />
        </div>

        <div className="space-y-2 pt-1">
          <label className="flex items-center gap-2 text-xs text-text-primary cursor-pointer">
            <input
              type="checkbox"
              checked={isLocked}
              onChange={(e) => setIsLocked(e.target.checked)}
              className="w-4 h-4 rounded border-white/10 bg-surface-container text-primary-container focus:ring-primary-container"
            />
            <span>Tartibni qulflash (avtopilot o&apos;zgartirmaydi)</span>
          </label>

          <label className="flex items-center gap-2 text-xs text-text-primary cursor-pointer">
            <input
              type="checkbox"
              checked={notifySubscribers}
              onChange={(e) => setNotifySubscribers(e.target.checked)}
              className="w-4 h-4 rounded border-white/10 bg-surface-container text-primary-container focus:ring-primary-container"
            />
            <span>To&apos;plam obunachilariga xabar yuborish</span>
          </label>
        </div>
      </form>
    </DraggableModal>
  );
}
