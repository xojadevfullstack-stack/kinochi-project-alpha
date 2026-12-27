"use client";

import { useState } from "react";
import { fetchApi } from "@/lib/api";

interface ChangedItem {
  id: number;
  tmdb_id: number;
  title: string;
  code?: string | null;
  release_year?: number | null;
  content_type: "movie" | "series";
}

export default function TmdbExtensionsPanel() {
  const [contentType, setContentType] = useState<"movie" | "series">("movie");
  const [changes, setChanges] = useState<ChangedItem[] | null>(null);
  const [loadingChanges, setLoadingChanges] = useState(false);
  const [enriching, setEnriching] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const handleLoadChanges = async () => {
    setLoadingChanges(true);
    setMessage(null);
    try {
      const res = await fetchApi(`/content-lookup/changes?content_type=${contentType}`);
      setChanges(Array.isArray(res) ? res : []);
    } catch (err: any) {
      setMessage(err.message || "TMDb o'zgarishlarini olishda xato");
    } finally {
      setLoadingChanges(false);
    }
  };

  const handleBatchEnrich = async () => {
    setEnriching(true);
    setMessage(null);
    try {
      const res = await fetchApi(`/content-lookup/enrich-batch?content_type=${contentType}&limit=20`, {
        method: "POST",
      });
      setMessage(`TMDb boyitish yakunlandi: ${res.updated}/${res.checked} ta media yangilandi (logo, fon, yosh, IMDb, nomlar).`);
    } catch (err: any) {
      setMessage(err.message || "Boyitishda xatolik");
    } finally {
      setEnriching(false);
    }
  };

  return (
    <div className="p-4 rounded-2xl bg-surface-container-lowest border border-white/10 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-bold text-white">
            TMDb Kengaytmalari (Logo, Fon, Yosh, IMDb, Muqobil Nomlar &amp; 24s O&apos;zgarishlar)
          </h2>
          <p className="text-[11px] text-text-secondary">
            Yetishmayotgan metadata va bugun TMDb&apos;da yangilangan kino/seriallarni tekshirish
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={contentType}
            onChange={(e) => {
              setContentType(e.target.value as "movie" | "series");
              setChanges(null);
            }}
            className="bg-surface-container border border-white/10 rounded-xl px-3 py-2 text-xs text-white focus:border-primary-container outline-none min-h-[38px]"
          >
            <option value="movie">Kinolar</option>
            <option value="series">Seriallar</option>
          </select>
          <button
            type="button"
            onClick={handleLoadChanges}
            disabled={loadingChanges}
            className="px-3.5 py-2 rounded-xl bg-white/10 hover:bg-white/15 border border-white/15 text-xs font-bold text-white min-h-[38px] disabled:opacity-50"
          >
            {loadingChanges ? "Tekshirilmoqda..." : "24s o'zgarishlar"}
          </button>
          <button
            type="button"
            onClick={handleBatchEnrich}
            disabled={enriching}
            className="px-3.5 py-2 rounded-xl bg-primary-container hover:opacity-90 text-xs font-bold text-white min-h-[38px] disabled:opacity-50"
          >
            {enriching ? "Boyitilmoqda..." : "Boyitish (20 ta)"}
          </button>
        </div>
      </div>

      {message && (
        <div className="p-2.5 rounded-xl bg-emerald-500/15 border border-emerald-500/30 text-xs text-emerald-200">
          {message}
        </div>
      )}

      {changes && (
        <div className="text-xs text-text-secondary">
          {changes.length === 0 ? (
            <span>So&apos;nggi 24 soatda bazadagi {contentType === "movie" ? "kinolar" : "seriallar"} bo&apos;yicha TMDb&apos;da o&apos;zgarish topilmadi.</span>
          ) : (
            <div className="flex flex-wrap gap-1.5">
              {changes.map((c) => (
                <span
                  key={`${c.content_type}_${c.id}`}
                  className="px-2 py-1 rounded-lg bg-white/[0.04] border border-white/10 text-white"
                >
                  {c.title} ({c.release_year || "?"})
                </span>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
