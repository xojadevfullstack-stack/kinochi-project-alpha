"use client";

import React, { useEffect, useState } from "react";
import DraggableModal from "@/components/DraggableModal";
import { fetchApi } from "@/lib/api";

type TmdbMode =
  | "franchise"
  | "actor"
  | "director"
  | "composer"
  | "writer"
  | "studio"
  | "keyword"
  | "similar"
  | "country"
  | "filter";

interface SearchHit {
  id: number;
  name: string;
  overview?: string;
  poster_url?: string | null;
  photo_url?: string | null;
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
  role?: string | null;
  already_in_collection?: boolean;
}

interface PreviewResponse {
  mode: string;
  tmdb_id: number;
  suggested_name: string;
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
  collectionId?: number | null;
  collectionName?: string;
  onClose: () => void;
  onApplied: (msg: string) => void;
}

const MODE_LABELS: { id: TmdbMode; label: string }[] = [
  { id: "franchise", label: "Franshiza" },
  { id: "actor", label: "Aktyor" },
  { id: "director", label: "Rejissyor" },
  { id: "composer", label: "Bastakor" },
  { id: "writer", label: "Ssenarist" },
  { id: "studio", label: "Studiya" },
  { id: "keyword", label: "Mavzu" },
  { id: "similar", label: "O'xshash" },
  { id: "country", label: "Davlat" },
  { id: "filter", label: "Baza filtri" },
];

const PLACEHOLDERS: Partial<Record<TmdbMode, string>> = {
  franchise: "Franshiza (Fast & Furious, Avatar...)",
  actor: "Aktyor (Vin Diesel, Tom Holland...)",
  director: "Rejissyor (Christopher Nolan, Hayao Miyazaki...)",
  composer: "Bastakor (Hans Zimmer, John Williams...)",
  writer: "Ssenarist (Quentin Tarantino...)",
  studio: "Studiya (Pixar, Marvel Studios, Ghibli, A24...)",
  keyword: "Mavzu (time travel, zombie, space, survival...)",
  similar: "Film nomi (Interstellar, Inception...)",
};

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

  // Country / Discover + Local DB filter inputs
  const [countryCode, setCountryCode] = useState("KR");
  const [filterGenre, setFilterGenre] = useState("");
  const [filterYear, setFilterYear] = useState("");
  const [filterMinRating, setFilterMinRating] = useState("");
  const [filterType, setFilterType] = useState<"movie" | "series" | "both">("movie");

  useEffect(() => {
    if (!isOpen) return;
    setErrorMsg(null);
    setHits([]);
    setPreview(null);
    setQuery(collectionName || "");
  }, [isOpen, collectionName]);

  const handleSearch = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (mode === "country") {
      await handleCountryPreview();
      return;
    }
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

  const handleCountryPreview = async () => {
    setLoadingPreview(true);
    setErrorMsg(null);
    try {
      const res = await fetchApi("/collections/tmdb/preview", {
        method: "POST",
        body: JSON.stringify({
          mode: "country",
          tmdb_id: 0,
          collection_id: collectionId,
          country: countryCode.trim().toUpperCase() || undefined,
          year: filterYear ? Number(filterYear) : undefined,
          min_rating: filterMinRating ? Number(filterMinRating) : undefined,
          content_type: filterType,
        }),
      });
      setPreview(res);
    } catch (err: any) {
      setErrorMsg(err.message || "Preview yuklashda xatolik");
    } finally {
      setLoadingPreview(false);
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
          content_type: "both",
        }),
      });
      setPreview(res);
    } catch (err: any) {
      setErrorMsg(err.message || "Preview yuklashda xatolik");
    } finally {
      setLoadingPreview(false);
    }
  };

  const handleApplyTmdb = async () => {
    if (!preview || applying) return;
    setApplying(true);
    setErrorMsg(null);
    try {
      const commonBody = {
        mode: preview.mode,
        tmdb_id: preview.tmdb_id,
        country: preview.mode === "country" ? countryCode.trim().toUpperCase() : undefined,
        year: preview.mode === "country" && filterYear ? Number(filterYear) : undefined,
        min_rating: preview.mode === "country" && filterMinRating ? Number(filterMinRating) : undefined,
        content_type: preview.mode === "country" ? filterType : "both",
      };
      if (collectionId) {
        const res = await fetchApi(`/collections/${collectionId}/auto-fill-tmdb`, {
          method: "POST",
          body: JSON.stringify(commonBody),
        });
        onApplied(
          `TMDb: ${res.added} ta yangi qo'shildi (${res.skipped} ta mavjud edi, ${res.missing_count} ta bazada yo'q).`
        );
      } else {
        const res = await fetchApi("/collections/auto-create-tmdb", {
          method: "POST",
          body: JSON.stringify({ ...commonBody, name: preview.suggested_name }),
        });
        onApplied(
          `"${res.name}" (${res.category_type}) ${res.created ? "yaratildi" : "yangilandi"}: ${res.added} ta qo'shildi (${res.missing_count} ta bazada yo'q).`
        );
      }
      onClose();
    } catch (err: any) {
      setErrorMsg(err.message || "Qo'shishda xatolik");
    } finally {
      setApplying(false);
    }
  };

  const handleApplyLocalFilter = async (e: React.FormEvent) => {
    e.preventDefault();
    if (applying || !collectionId) {
      if (!collectionId) setErrorMsg("Baza filtri mavjud to'plam ichidan ishlatiladi (avval to'plam yarating).");
      return;
    }
    if (!filterGenre.trim() && !filterYear.trim() && !filterMinRating.trim()) {
      setErrorMsg("Kamida bitta filtr (Janr, Yil yoki Reyting) kiriting.");
      return;
    }
    setApplying(true);
    setErrorMsg(null);
    try {
      const res = await fetchApi(`/collections/${collectionId}/auto-fill-filter`, {
        method: "POST",
        body: JSON.stringify({
          genre: filterGenre.trim() || undefined,
          release_year: filterYear.trim() ? Number(filterYear) : undefined,
          min_rating: filterMinRating.trim() ? Number(filterMinRating) : undefined,
          content_type: filterType,
        }),
      });
      onApplied(`Baza filtri: ${res.added} ta qo'shildi (${res.skipped} ta mavjud edi, jami ${res.matched} ta mos).`);
      onClose();
    } catch (err: any) {
      setErrorMsg(err.message || "Baza filtri xatoligi");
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
      title={`TMDb & Avto-To'plam — ${collectionName}`}
      subtitle="Franshiza, ijodkor, studiya, mavzu, o'xshash filmlar, davlat yoki baza filtri (yil/janr)"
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
          {mode !== "filter" && preview && (
            <button
              type="button"
              onClick={handleApplyTmdb}
              disabled={applying || (Boolean(collectionId) && toAddCount === 0)}
              className="px-5 py-2.5 rounded-xl bg-primary-container hover:opacity-90 text-white text-xs sm:text-sm font-bold min-h-[44px] disabled:opacity-50"
            >
              {applying
                ? "Bajarilmoqda..."
                : collectionId
                ? `To'plamga qo'shish (${toAddCount} ta)`
                : `Yaratish va qo'shish (${preview.stats.matched_count} ta)`}
            </button>
          )}
        </div>
      }
    >
      <div className="space-y-4">
        <div className="flex flex-wrap gap-1.5">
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
                  setErrorMsg(null);
                }}
                className={`px-3 py-1.5 rounded-xl text-xs font-bold border min-h-[36px] transition-colors ${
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

        {mode === "filter" ? (
          <form onSubmit={handleApplyLocalFilter} className="space-y-3 p-3.5 rounded-xl bg-white/[0.03] border border-white/10">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <input
                type="text"
                value={filterGenre}
                onChange={(e) => setFilterGenre(e.target.value)}
                placeholder="Janr (Dahshatli, Romantika, Sirli, Tarixiy...)"
                className="bg-surface-container border border-white/10 rounded-xl px-3 py-2 text-xs sm:text-sm text-white focus:border-primary-container outline-none min-h-[42px]"
              />
              <input
                type="number"
                value={filterYear}
                onChange={(e) => setFilterYear(e.target.value)}
                placeholder="Yil (masalan: 2026)"
                className="bg-surface-container border border-white/10 rounded-xl px-3 py-2 text-xs sm:text-sm text-white focus:border-primary-container outline-none min-h-[42px]"
              />
              <input
                type="number"
                step="0.1"
                value={filterMinRating}
                onChange={(e) => setFilterMinRating(e.target.value)}
                placeholder="Min IMDb reyting (masalan: 8.0)"
                className="bg-surface-container border border-white/10 rounded-xl px-3 py-2 text-xs sm:text-sm text-white focus:border-primary-container outline-none min-h-[42px]"
              />
              <select
                value={filterType}
                onChange={(e) => setFilterType(e.target.value as "movie" | "series" | "both")}
                className="bg-surface-container border border-white/10 rounded-xl px-3 py-2 text-xs sm:text-sm text-white focus:border-primary-container outline-none min-h-[42px]"
              >
                <option value="movie">Faqat kinolar</option>
                <option value="series">Faqat seriallar</option>
                <option value="both">Kino va seriallar</option>
              </select>
            </div>
            <button
              type="submit"
              disabled={applying}
              className="px-4 py-2.5 rounded-xl bg-primary-container hover:opacity-90 text-white text-xs sm:text-sm font-bold min-h-[42px] disabled:opacity-50"
            >
              {applying ? "To'ldirilmoqda..." : "Bazadan avtomatik to'ldirish"}
            </button>
          </form>
        ) : mode === "country" ? (
          <div className="space-y-2.5 p-3.5 rounded-xl bg-white/[0.03] border border-white/10">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              <select
                value={countryCode}
                onChange={(e) => setCountryCode(e.target.value)}
                className="bg-surface-container border border-white/10 rounded-xl px-3 py-2 text-xs sm:text-sm text-white focus:border-primary-container outline-none min-h-[42px]"
              >
                <option value="KR">Koreya (KR)</option>
                <option value="JP">Yaponiya (JP)</option>
                <option value="TR">Turkiya (TR)</option>
                <option value="IN">Hindiston (IN)</option>
                <option value="FR">Fransiya (FR)</option>
                <option value="US">AQSh (US)</option>
                <option value="GB">Britaniya (GB)</option>
              </select>
              <input
                type="number"
                value={filterYear}
                onChange={(e) => setFilterYear(e.target.value)}
                placeholder="Yil (ixtiyoriy)"
                className="bg-surface-container border border-white/10 rounded-xl px-3 py-2 text-xs sm:text-sm text-white focus:border-primary-container outline-none min-h-[42px]"
              />
              <input
                type="number"
                step="0.1"
                value={filterMinRating}
                onChange={(e) => setFilterMinRating(e.target.value)}
                placeholder="Min reyting"
                className="bg-surface-container border border-white/10 rounded-xl px-3 py-2 text-xs sm:text-sm text-white focus:border-primary-container outline-none min-h-[42px]"
              />
              <select
                value={filterType}
                onChange={(e) => setFilterType(e.target.value as "movie" | "series" | "both")}
                className="bg-surface-container border border-white/10 rounded-xl px-3 py-2 text-xs sm:text-sm text-white focus:border-primary-container outline-none min-h-[42px]"
              >
                <option value="both">Kino+Serial</option>
                <option value="movie">Kinolar</option>
                <option value="series">Seriallar</option>
              </select>
            </div>
            <button
              type="button"
              onClick={handleCountryPreview}
              disabled={loadingPreview}
              className="px-4 py-2 rounded-xl bg-primary-container hover:opacity-90 text-white text-xs sm:text-sm font-bold min-h-[40px]"
            >
              {loadingPreview ? "..." : "Preview ko'rish"}
            </button>
          </div>
        ) : (
          <form onSubmit={handleSearch} className="flex gap-2">
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={PLACEHOLDERS[mode] || "Qidirish..."}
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
        )}

        {errorMsg && (
          <div className="p-3 rounded-xl bg-red-500/15 border border-red-500/30 text-xs text-red-200">
            {errorMsg}
          </div>
        )}

        {mode !== "filter" && !preview && hits.length > 0 && (
          <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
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
                      {h.known_for?.length ? h.known_for.join(" • ") : h.overview || `TMDb #${h.id}`}
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
        )}

        {loadingPreview && (
          <div className="text-center py-6 text-text-secondary text-sm">Preview tayyorlanmoqda...</div>
        )}

        {mode !== "filter" && preview && (
          <div className="space-y-3">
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

            <div className="space-y-1.5 max-h-52 overflow-y-auto pr-1">
              {preview.matched_items.length === 0 ? (
                <div className="text-xs text-text-secondary py-3">
                  Ushbu ro&apos;yxatdan bazada mos kino/serial topilmadi.
                </div>
              ) : (
                preview.matched_items.map((it) => (
                  <div
                    key={`${it.kind}_${it.tmdb_id}`}
                    className="flex items-center justify-between gap-2 p-2 rounded-xl bg-white/[0.03] border border-white/10"
                  >
                    <div className="min-w-0">
                      <div className="text-xs sm:text-sm font-semibold text-white truncate">{it.title}</div>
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
              <div className="space-y-1 max-h-32 overflow-y-auto pr-1 border-t border-white/10 pt-2">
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
                    <span className="text-[10px] font-mono opacity-70 shrink-0">tmdb:{it.tmdb_id}</span>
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
