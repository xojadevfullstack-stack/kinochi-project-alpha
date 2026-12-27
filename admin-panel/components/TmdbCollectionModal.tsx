"use client";

import React, { useEffect, useState } from "react";
import DraggableModal from "@/components/DraggableModal";
import { fetchApi } from "@/lib/api";

type TmdbMode = "franchise" | "actor" | "director";

interface SearchHit {
  id: number;
  name: string;
  overview?: string;
  poster_url?: string | null;
  photo_url?: string | null;
  known_for_department?: string;
  known_for?: string[];
}

interface PreviewItem {
  kind: "movie" | "series";
  movie_id?: number | null;
  series_id?: number | null;
  tmdb_id: number;
  title: string;
  code?: string;
  release_year?: number | null;
  poster_url?: string | null;
  role?: string | null;
  already_in_collection?: boolean;
}

interface PreviewResponse {
  mode: TmdbMode;
  tmdb_id: number;
  suggested_name: string;
  description?: string | null;
  matched_items: PreviewItem[];
  missing_items: PreviewItem[];
  stats: {
    total_tmdb: number;
    matched_count: number;
    missing_count: number;
    movies_count: number;
    series_count: number;
  };
}

interface TmdbCollectionModalProps {
  isOpen: boolean;
  collectionId: number;
  collectionName: string;
  onClose: () => void;
  onApplied: (msg: string) => void;
}

const MODE_LABELS: { id: TmdbMode; label: string }[] = [
  { id: "franchise", label: "Franshiza" },
  { id: "actor", label: "Aktyor" },
  { id: "director", label: "Rejissyor" },
];

export default function TmdbCollectionModal({
  isOpen,
  collectionId,
  collectionName,
  onClose,
  onApplied,
}: TmdbCollectionModalProps) {
  const [mode, setMode] = useState<TmdbMode>("franchise");
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SearchHit[]>([]);
  const [searching, setSearching] = useState(false);
  const [preview, setPreview] = useState<PreviewResponse | null>(null);
  const [loadingPreview, setLoadingPreview] = useState(false);
  const [applying, setApplying] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) return;
    setErrorMsg(null);
    setHits([]);
    setPreview(null);
    setQuery(collectionName || "");
  }, [isOpen, collectionName]);

  const handleSearch = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    const q = query.trim();
    if (q.length < 2) return;
    setSearching(true);
    setErrorMsg(null);
    setPreview(null);
    try {
      const res = await fetchApi(
        `/collections/tmdb/search?mode=${encodeURIComponent(mode)}&q=${encodeURIComponent(q)}`
      );
      setHits(Array.isArray(res) ? res : []);
    } catch (err: any) {
      setErrorMsg(err.message || "TMDb qidiruvda xatolik");
    } finally {
      setSearching(false);
    }
  };

  const handleSelectHit = async (hit: SearchHit) => {
    setLoadingPreview(true);
    setErrorMsg(null);
    try {
      const res = await fetchApi("/collections/tmdb/preview", {
        method: "POST",
        body: JSON.stringify({
          mode,
          tmdb_id: hit.id,
          collection_id: collectionId,
        }),
      });
      setPreview(res);
    } catch (err: any) {
      setErrorMsg(err.message || "Preview yuklashda xatolik");
    } finally {
      setLoadingPreview(false);
    }
  };

  const handleApply = async () => {
    if (!preview || applying) return;
    setApplying(true);
    setErrorMsg(null);
    try {
      const res = await fetchApi(`/collections/${collectionId}/auto-fill-tmdb`, {
        method: "POST",
        body: JSON.stringify({
          mode: preview.mode,
          tmdb_id: preview.tmdb_id,
        }),
      });
      onApplied(
        `TMDb: ${res.added} ta yangi qo'shildi (${res.skipped} ta mavjud edi, ${res.missing_count} ta bazada yo'q).`
      );
      onClose();
    } catch (err: any) {
      setErrorMsg(err.message || "Qo'shishda xatolik");
    } finally {
      setApplying(false);
    }
  };

  const toAddCount = preview
    ? preview.matched_items.filter((x) => !x.already_in_collection).length
    : 0;

  return (
    <DraggableModal
      isOpen={isOpen}
      onClose={() => !applying && onClose()}
      preventClose={applying}
      title={`TMDb Avto-To'plam — ${collectionName}`}
      subtitle="Avval preview ko'ring, keyin bazada mavjudlarini 1 klikda qo'shing (qulflangan elementlar o'zgarmaydi)"
      maxWidthClass="max-w-3xl"
      footer={
        <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            disabled={applying}
            className="px-4 py-2.5 rounded-xl border border-white/10 text-xs sm:text-sm text-text-secondary hover:bg-white/5 min-h-[44px]"
          >
            Yopish
          </button>
          {preview && (
            <button
              type="button"
              onClick={handleApply}
              disabled={applying || toAddCount === 0}
              className="px-5 py-2.5 rounded-xl bg-primary-container hover:opacity-90 text-white text-xs sm:text-sm font-bold min-h-[44px] disabled:opacity-50"
            >
              {applying ? "Qo'shilmoqda..." : `To'plamga qo'shish (${toAddCount} ta)`}
            </button>
          )}
        </div>
      }
    >
      <div className="space-y-4">
        <div className="flex flex-wrap gap-2">
          {MODE_LABELS.map((m) => {
            const active = mode === m.id;
            return (
              <button
                key={m.id}
                type="button"
                onClick={() => {
                  setMode(m.id);
                  setHits([]);
                  setPreview(null);
                }}
                className={`px-3.5 py-2 rounded-xl text-xs font-bold border min-h-[40px] transition-colors ${
                  active
                    ? "bg-primary-container text-white border-primary-container"
                    : "bg-white/[0.03] text-text-secondary border-white/10 hover:text-white"
                }`}
              >
                {m.label}
              </button>
            );
          })}
        </div>

        <form onSubmit={handleSearch} className="flex gap-2">
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={
              mode === "franchise"
                ? "Franshiza nomi (masalan: Fast & Furious, Avatar)..."
                : "Ism (masalan: Christopher Nolan, Tom Cruise)..."
            }
            className="flex-1 bg-surface-container border border-white/10 rounded-xl px-3.5 py-2.5 text-xs sm:text-sm text-white focus:border-primary-container outline-none min-h-[44px]"
          />
          <button
            type="submit"
            disabled={searching || query.trim().length < 2}
            className="px-4 py-2.5 rounded-xl bg-primary-container hover:opacity-90 text-white text-xs sm:text-sm font-bold min-h-[44px] disabled:opacity-50"
          >
            {searching ? "..." : "Qidirish"}
          </button>
        </form>

        {errorMsg && (
          <div className="p-3 rounded-xl bg-red-500/15 border border-red-500/30 text-xs text-red-200">
            {errorMsg}
          </div>
        )}

        {!preview && hits.length > 0 && (
          <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
            {hits.map((h) => {
              const img = h.poster_url || h.photo_url;
              return (
                <button
                  key={h.id}
                  type="button"
                  onClick={() => handleSelectHit(h)}
                  className="w-full text-left flex items-center gap-3 p-2.5 rounded-xl bg-white/[0.03] hover:bg-white/[0.07] border border-white/10 hover:border-primary-container transition-colors"
                >
                  {img ? (
                    <img src={img} alt="" className="w-10 h-14 object-cover rounded shrink-0" />
                  ) : (
                    <div className="w-10 h-14 bg-surface-container-high rounded shrink-0" />
                  )}
                  <div className="min-w-0 flex-1">
                    <div className="text-sm font-bold text-white truncate">{h.name}</div>
                    <div className="text-[11px] text-text-secondary truncate">
                      {h.known_for?.length
                        ? h.known_for.join(" • ")
                        : h.overview || `TMDb #${h.id}`}
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
        )}

        {loadingPreview && (
          <div className="text-center py-8 text-text-secondary text-sm">Preview tayyorlanmoqda...</div>
        )}

        {preview && (
          <div className="space-y-4">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              <div className="p-2.5 rounded-xl bg-white/[0.03] border border-white/10">
                <div className="text-[10px] text-text-secondary">TMDb jami</div>
                <div className="text-lg font-black text-white">{preview.stats.total_tmdb}</div>
              </div>
              <div className="p-2.5 rounded-xl bg-emerald-500/10 border border-emerald-500/25">
                <div className="text-[10px] text-emerald-300">Bazada bor</div>
                <div className="text-lg font-black text-white">{preview.stats.matched_count}</div>
              </div>
              <div className="p-2.5 rounded-xl bg-white/[0.03] border border-white/10">
                <div className="text-[10px] text-text-secondary">Kino / Serial</div>
                <div className="text-lg font-black text-white">
                  {preview.stats.movies_count} / {preview.stats.series_count}
                </div>
              </div>
              <div className="p-2.5 rounded-xl bg-red-500/10 border border-red-500/25">
                <div className="text-[10px] text-red-300">Bazada yo&apos;q</div>
                <div className="text-lg font-black text-white">{preview.stats.missing_count}</div>
              </div>
            </div>

            <div className="space-y-1.5 max-h-56 overflow-y-auto pr-1">
              <div className="text-xs font-bold text-white">
                Bazada topilganlar ({preview.matched_items.length})
              </div>
              {preview.matched_items.length === 0 ? (
                <div className="text-xs text-text-secondary py-3">
                  Ushbu TMDb ro&apos;yxatidan bazada mos kino/serial topilmadi.
                </div>
              ) : (
                preview.matched_items.map((it) => (
                  <div
                    key={`${it.kind}_${it.tmdb_id}`}
                    className="flex items-center justify-between gap-2 p-2 rounded-xl bg-white/[0.03] border border-white/10"
                  >
                    <div className="min-w-0">
                      <div className="text-xs sm:text-sm font-semibold text-white truncate">
                        {it.title}
                      </div>
                      <div className="text-[11px] text-text-secondary">
                        {it.kind === "movie" ? "Kino" : "Serial"} • {it.release_year || "?"} • #{it.code}
                      </div>
                    </div>
                    {it.already_in_collection ? (
                      <span className="text-[10px] px-2 py-1 rounded-lg bg-emerald-500/15 text-emerald-300 font-semibold shrink-0">
                        Qo&apos;shilgan
                      </span>
                    ) : (
                      <span className="text-[10px] px-2 py-1 rounded-lg bg-primary-container/20 text-white font-semibold shrink-0">
                        Yangi
                      </span>
                    )}
                  </div>
                ))
              )}
            </div>

            {preview.missing_items.length > 0 && (
              <div className="space-y-1.5 max-h-36 overflow-y-auto pr-1 border-t border-white/10 pt-3">
                <div className="text-xs font-bold text-text-secondary">
                  Bazada hali yo&apos;q ({preview.stats.missing_count})
                </div>
                {preview.missing_items.map((it) => (
                  <div
                    key={`miss_${it.kind}_${it.tmdb_id}`}
                    className="text-xs text-text-secondary flex items-center justify-between gap-2"
                  >
                    <span className="truncate">
                      {it.title} ({it.release_year || "?"})
                    </span>
                    <span className="text-[10px] font-mono opacity-70 shrink-0">
                      tmdb:{it.tmdb_id}
                    </span>
                  </div>
                ))}
              </div>
            )}

            <button
              type="button"
              onClick={() => setPreview(null)}
              className="text-xs text-text-secondary hover:text-white underline"
            >
              ← Boshqa nomzod tanlash
            </button>
          </div>
        )}
      </div>
    </DraggableModal>
  );
}
