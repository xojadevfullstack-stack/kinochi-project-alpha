"use client";

import React, { useEffect, useRef, useState } from "react";
import DraggableModal from "@/components/DraggableModal";
import { fetchApi, fetchApiUpload } from "@/lib/api";
import {
  normalizeTmdbId,
  filterDuplicateResults,
  mergeTmdbDetails,
  parseOptionalInt,
  parseOptionalFloat,
  formatTmdbSearchDisplay,
  checkTmdbTypeMismatch,
} from "@/lib/tmdbFormHelpers.mjs";
import { inferAutoTaxonomy } from "@/lib/operatorHelpers.mjs";

export interface SeriesFormState {
  title: string;
  description: string;
  poster_url: string;
  trailer_url: string;
  imdb_rating: number | null;
  tmdb_id: number | null;
  release_year: number | null;
  director: string;
  cast: string;
  category_ids: number[];
  page_ids: number[];
  source_id: number | "";
  status: string;
  is_18_plus: boolean;
  source_type: string;
  custom_source_name: string;
  custom_source_logo: string;
}

interface SeriesFormModalProps {
  isOpen: boolean;
  onClose: () => void;
  editingId: number | null;
  initialState: SeriesFormState;
  categories: { id: number; name: string }[];
  pages: { id: number; title: string }[];
  sources: { id: number; name: string; type: string; chat_id: number; topic_id: number | null }[];
  onSaved: (savedSeries: any, isNew: boolean, topicMsg?: string) => void;
  onGoToSeasons: (seriesId: number) => void;
}

export default function SeriesFormModal({
  isOpen,
  onClose,
  editingId,
  initialState,
  categories,
  pages,
  sources,
  onSaved,
  onGoToSeasons,
}: SeriesFormModalProps) {
  const [form, setForm] = useState<SeriesFormState>(initialState);
  const [autoOpenTopic, setAutoOpenTopic] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [createdStep, setCreatedStep] = useState<{ id: number; title: string; topicMsg: string } | null>(null);

  const [tmdbQuery, setTmdbQuery] = useState("");
  const [tmdbSearching, setTmdbSearching] = useState(false);
  const [tmdbResults, setTmdbResults] = useState<any[]>([]);
  const [showTmdbResults, setShowTmdbResults] = useState(false);
  const [fetchingTmdb, setFetchingTmdb] = useState(false);
  const [fillEmptyOnly, setFillEmptyOnly] = useState(false);
  const [duplicateWarning, setDuplicateWarning] = useState<{ exact: any[]; similar: any[] } | null>(null);
  const [seasonsHint, setSeasonsHint] = useState<string | null>(null);

  const [uploadingPoster, setUploadingPoster] = useState(false);
  const [posterDragOver, setPosterDragOver] = useState(false);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [autoTaxonomyHint, setAutoTaxonomyHint] = useState<string | null>(null);
  const posterInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (isOpen) {
      setForm(initialState);
      setErrorMsg(null);
      setCreatedStep(null);
      setTmdbQuery("");
      setTmdbResults([]);
      setShowTmdbResults(false);
      setDuplicateWarning(null);
      setSeasonsHint(null);
      setFillEmptyOnly(false);
      setShowAdvanced(false);
      setAutoTaxonomyHint(null);
    }
  }, [isOpen, editingId, initialState]);

  const handleTmdbSearch = async () => {
    if (!tmdbQuery.trim()) return;
    setTmdbSearching(true);
    setErrorMsg(null);
    setDuplicateWarning(null);
    try {
      const data = await fetchApi(
        `/content-lookup/search?query=${encodeURIComponent(tmdbQuery.trim())}&content_type=tv`
      );
      const list = Array.isArray(data) ? data : [];
      setTmdbResults(list);
      setShowTmdbResults(true);
      if (list.length > 0 && list.every((it) => checkTmdbTypeMismatch(it, "series").mismatched)) {
        setErrorMsg(checkTmdbTypeMismatch(list[0], "series").message);
      }
    } catch (err: any) {
      setErrorMsg("TMDb qidiruvda xatolik: " + err.message);
    } finally {
      setTmdbSearching(false);
    }
  };

  const handleSelectTmdbSeries = async (tvItem: any) => {
    const mismatch = checkTmdbTypeMismatch(tvItem, "series");
    if (mismatch.mismatched) {
      setErrorMsg(mismatch.message);
      return;
    }
    setFetchingTmdb(true);
    setErrorMsg(null);
    setDuplicateWarning(null);
    try {
      const details = await fetchApi(`/content-lookup/details/tv/${tvItem.id}`);
      if (details) {
        const taxonomy = inferAutoTaxonomy(details, categories, pages, "tv");
        if (taxonomy.reason) setAutoTaxonomyHint(taxonomy.reason);

        if (details.number_of_seasons) {
          setSeasonsHint(
            `TMDb da ${details.number_of_seasons} ta fasl (${details.number_of_episodes || "?"} ta qism) mavjud.`
          );
        }

        setForm((prev) => {
          const merged = mergeTmdbDetails(
            prev,
            {
              title: details.title || tvItem.title || prev.title,
              description: details.description || prev.description,
              isTitleTranslated: details.is_title_translated,
              isDescriptionTranslated: details.is_translated,
              tmdb_id: details.tmdb_id || tvItem.id,
              poster_url: details.poster_url || prev.poster_url,
              trailer_url: details.trailer_url || prev.trailer_url,
              director: details.director || prev.director,
              cast: details.cast || prev.cast,
              release_year:
                Number(details.release_year) || prev.release_year || new Date().getFullYear(),
              imdb_rating:
                details.tmdb_rating ??
                details.vote_average ??
                (tvItem.vote_average ? Math.round(tvItem.vote_average * 10) / 10 : prev.imdb_rating),
              category_ids: taxonomy.category_ids,
            },
            { fillEmptyOnly: Boolean(editingId && fillEmptyOnly) }
          );
          if (merged.page_ids.length === 0 && taxonomy.page_ids.length > 0) {
            merged.page_ids = taxonomy.page_ids;
          }
          return merged;
        });

        try {
          const dupRes = await fetchApi(
            `/content-lookup/duplicates?tmdb_id=${tvItem.id}&title=${encodeURIComponent(
              details.title || ""
            )}&original_title=${encodeURIComponent(details.original_title || "")}&year=${
              details.release_year || ""
            }`
          );
          const filtered = filterDuplicateResults(dupRes, editingId, "series");
          if (filtered) setDuplicateWarning(filtered);
        } catch {
          // ignore
        }
      }
      setShowTmdbResults(false);
    } catch (err: any) {
      setErrorMsg("TMDb ma'lumotlarini olishda xatolik: " + err.message);
    } finally {
      setFetchingTmdb(false);
    }
  };

  const handlePosterFileUpload = async (file: File | null | undefined) => {
    if (!file) return;
    setUploadingPoster(true);
    setErrorMsg(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await fetchApiUpload("/posters/upload", { method: "POST", body: fd });
      if (res?.poster_url) {
        setForm((prev) => ({ ...prev, poster_url: res.poster_url }));
      }
    } catch (e: any) {
      setErrorMsg("Poster yuklashda xatolik: " + e.message);
    } finally {
      setUploadingPoster(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;
    setErrorMsg(null);
    if (form.title.trim().length < 2) {
      setErrorMsg("Serial nomi kamida 2 ta belgidan iborat bo'lishi kerak.");
      return;
    }

    const currentYear = new Date().getFullYear();
    const cleanYear = form.release_year ?? currentYear;
    const rawRating = form.imdb_rating ?? 0;
    const cleanRating = Math.min(10, Math.max(0, Math.round(rawRating * 10) / 10));

    const payload: Record<string, any> = {
      ...form,
      title: form.title.trim(),
      description: form.description.trim(),
      poster_url: form.poster_url.trim(),
      trailer_url: form.trailer_url.trim(),
      director: form.director.trim(),
      cast: form.cast.trim(),
      tmdb_id: normalizeTmdbId(form.tmdb_id),
      year: cleanYear,
      release_year: cleanYear,
      imdb_rating: cleanRating,
      source_type: form.source_type || "uzmovi",
      custom_source_name:
        form.source_type === "boshqa" ? form.custom_source_name.trim() || null : null,
      custom_source_logo:
        form.source_type === "boshqa" ? form.custom_source_logo.trim() || null : null,
    };
    if (form.source_id !== "") {
      payload.source_id = form.source_id;
    } else if (editingId) {
      delete payload.source_id;
    } else {
      payload.source_id = null;
    }

    setSubmitting(true);
    try {
      if (editingId) {
        const updated = await fetchApi(`/series/${editingId}`, {
          method: "PUT",
          body: JSON.stringify(payload),
        });
        onSaved(updated, false);
        onClose();
      } else {
        const created = await fetchApi("/series", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        let topicMsg = "";
        if (autoOpenTopic && created?.id) {
          try {
            const selectedSource = sources.find((s) => s.id === form.source_id);
            const openBody = selectedSource?.chat_id
              ? JSON.stringify({ chat_id: selectedSource.chat_id })
              : undefined;
            await fetchApi(`/series/${created.id}/open-topic`, {
              method: "POST",
              body: openBody,
            });
            topicMsg = "Telegram guruhida serial uchun topic ochildi.";
          } catch (topErr: any) {
            topicMsg = `Topic ochilmadi: ${topErr.message}`;
          }
        }
        onSaved(created, true, topicMsg);
        setCreatedStep({ id: created.id, title: created.title, topicMsg });
      }
    } catch (err: any) {
      setErrorMsg(err.message || "Saqlashda xatolik yuz berdi.");
    } finally {
      setSubmitting(false);
    }
  };

  const footer = createdStep ? (
    <div className="flex flex-col-reverse sm:flex-row sm:justify-between gap-2">
      <button
        type="button"
        onClick={onClose}
        className="px-4 py-2.5 rounded-xl border border-white/10 text-xs sm:text-sm text-text-secondary hover:bg-white/5 min-h-[42px]"
      >
        Yopish
      </button>
      <button
        type="button"
        onClick={() => {
          const id = createdStep.id;
          onClose();
          onGoToSeasons(id);
        }}
        className="px-5 py-2.5 rounded-xl bg-primary-container text-white text-xs sm:text-sm font-bold min-h-[42px]"
      >
        Fasllar va Qismlar qo&apos;shish -&gt;
      </button>
    </div>
  ) : (
    <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
      <button
        type="button"
        onClick={onClose}
        disabled={submitting}
        className="px-5 py-2.5 rounded-xl border border-white/10 text-xs sm:text-sm text-text-secondary min-h-[42px]"
      >
        Bekor qilish
      </button>
      <button
        type="submit"
        form="series-wizard-form"
        disabled={submitting}
        className="px-6 py-2.5 rounded-xl bg-primary-container text-white text-xs sm:text-sm font-bold disabled:opacity-50 min-h-[42px]"
      >
        {submitting ? "Saqlanmoqda..." : editingId ? "O'zgarishlarni saqlash" : "Serialni saqlash"}
      </button>
    </div>
  );

  return (
    <DraggableModal
      isOpen={isOpen}
      onClose={() => !submitting && onClose()}
      preventClose={submitting}
      title={createdStep ? "Serial yaratildi" : editingId ? "Serialni tahrirlash" : "Yangi Serial qo'shish"}
      subtitle={createdStep ? `Kod: s_${createdStep.id}` : "TMDb TV orqali qidiring yoki qo'lda kiriting"}
      footer={footer}
      maxWidthClass="max-w-3xl"
    >
      {createdStep ? (
        <div className="p-4 rounded-2xl bg-emerald-500/10 border border-emerald-500/30 text-sm text-emerald-200 space-y-1">
          <div className="font-bold">
            ✅ {createdStep.title} — ID: <code>s_{createdStep.id}</code>
          </div>
          {createdStep.topicMsg && <div className="text-xs">{createdStep.topicMsg}</div>}
          <p className="text-xs text-text-secondary">
            Endi fasl va qismlarni qo&apos;shish uchun pastdagi tugmani bosing.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {errorMsg && (
            <div className="p-3 rounded-xl bg-red-500/15 border border-red-500/40 text-xs text-red-200">
              {errorMsg}
            </div>
          )}

          {/* TMDb TV Search */}
          <div className="bg-surface-container-high/40 border border-primary-container/30 rounded-2xl p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
              <span className="text-xs sm:text-sm font-semibold text-white flex items-center gap-1.5">
                <span className="material-symbols-outlined text-primary-container text-lg">auto_awesome</span>
                TMDb TV Avto-Info
              </span>
              {editingId && (
                <label className="flex items-center gap-1.5 text-[11px] text-text-secondary cursor-pointer">
                  <input
                    type="checkbox"
                    checked={fillEmptyOnly}
                    onChange={(e) => setFillEmptyOnly(e.target.checked)}
                    className="w-3.5 h-3.5 rounded text-primary-container"
                  />
                  <span>Faqat bo&apos;sh maydonlar</span>
                </label>
              )}
            </div>

            <div className="flex flex-col sm:flex-row gap-2">
              <input
                type="text"
                value={tmdbQuery}
                onChange={(e) => setTmdbQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    handleTmdbSearch();
                  }
                }}
                placeholder="O'zbekcha, inglizcha, ruscha nomi yoki TMDb ID..."
                className="flex-1 bg-surface-container-lowest border border-white/10 rounded-xl px-3 py-2 text-sm text-white focus:border-primary-container outline-none"
              />
              <button
                type="button"
                onClick={handleTmdbSearch}
                disabled={tmdbSearching || !tmdbQuery.trim()}
                className="px-4 py-2 rounded-xl bg-primary-container text-white text-xs sm:text-sm font-semibold disabled:opacity-50 min-h-[40px]"
              >
                {tmdbSearching ? "Qidirilmoqda..." : "Qidirish"}
              </button>
            </div>

            {seasonsHint && (
              <p className="mt-2 text-xs text-emerald-300">ℹ️ {seasonsHint}</p>
            )}

            {showTmdbResults && (
              <div className="mt-2.5 bg-surface-container-lowest border border-white/10 rounded-xl p-2 max-h-56 overflow-y-auto space-y-1">
                {tmdbResults.length === 0 ? (
                  <p className="text-center text-xs text-text-secondary py-2">Topilmadi</p>
                ) : (
                  tmdbResults.map((item) => {
                    const display = formatTmdbSearchDisplay(item);
                    const mismatch = checkTmdbTypeMismatch(item, "series");
                    const typeBadge =
                      mismatch.actualType === "movie"
                        ? "Kino"
                        : mismatch.actualType === "series"
                        ? "Serial"
                        : null;
                    return (
                    <div key={`${item.content_type || "series"}-${item.id}`} className="flex items-center justify-between gap-2 p-2 rounded-lg hover:bg-white/5">
                      <div className="flex items-center gap-2 min-w-0">
                        {item.poster_url && (
                          <img src={item.poster_url} alt={display.primary} className="w-8 h-11 object-cover rounded shrink-0" />
                        )}
                        <div className="min-w-0">
                          <div className="text-xs font-semibold text-white truncate">{display.primary}</div>
                          {display.secondary && (
                            <div className="text-[10px] text-text-secondary/80 truncate">{display.secondary}</div>
                          )}
                          <div className="text-[11px] text-text-secondary flex items-center gap-1.5 flex-wrap">
                            <span>{item.release_year || "?"}</span>
                            {item.vote_average ? <span>• ★ {item.vote_average.toFixed(1)}</span> : null}
                            {typeBadge && (
                              <span
                                className={`px-1.5 py-0.5 rounded text-[10px] font-semibold border ${
                                  mismatch.mismatched
                                    ? "bg-red-500/15 border-red-500/40 text-red-300"
                                    : "bg-white/5 border-white/10 text-text-secondary"
                                }`}
                              >
                                {typeBadge}
                              </span>
                            )}
                          </div>
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => handleSelectTmdbSeries(item)}
                        disabled={fetchingTmdb}
                        className={`px-3 py-1 rounded-lg text-xs font-semibold shrink-0 border transition-colors ${
                          mismatch.mismatched
                            ? "bg-red-500/10 border-red-500/40 text-red-300 hover:bg-red-500/20"
                            : "bg-primary-container/20 border-transparent hover:bg-primary-container text-white"
                        }`}
                      >
                        {fetchingTmdb ? "..." : mismatch.mismatched ? "Kino ekan" : "Tanlash"}
                      </button>
                    </div>
                    );
                  })
                )}
              </div>
            )}
          </div>

          {duplicateWarning && (duplicateWarning.exact?.length > 0 || duplicateWarning.similar?.length > 0) && (
            <div className="p-3 rounded-xl bg-red-500/15 border border-red-500/40 text-xs text-red-200">
              ⚠️ Bazada o&apos;xshash serial topildi: {[...(duplicateWarning.exact || []), ...(duplicateWarning.similar || [])].map((d: any) => d.title).join(", ")}
            </div>
          )}

          <form id="series-wizard-form" onSubmit={handleSubmit} className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
            <div className="md:col-span-2">
              <label className="block text-xs font-medium text-text-secondary mb-1">Sarlavha *</label>
              <input
                type="text"
                required
                value={form.title}
                onChange={(e) => setForm({ ...form, title: e.target.value })}
                className="w-full bg-surface-container-lowest border border-white/10 rounded-xl p-2.5 text-sm text-white focus:border-primary-container outline-none"
              />
            </div>

            <div className="md:col-span-2">
              <label className="block text-xs font-medium text-text-secondary mb-1">Tavsif</label>
              <textarea
                rows={3}
                value={form.description}
                onChange={(e) => setForm({ ...form, description: e.target.value })}
                className="w-full bg-surface-container-lowest border border-white/10 rounded-xl p-2.5 text-sm text-white focus:border-primary-container outline-none"
              />
            </div>

            <div className="md:col-span-2">
              <label className="block text-xs font-medium text-text-secondary mb-1">Poster URL yoki rasm tashlash</label>
              <div
                onDragOver={(e) => {
                  e.preventDefault();
                  setPosterDragOver(true);
                }}
                onDragLeave={() => setPosterDragOver(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setPosterDragOver(false);
                  handlePosterFileUpload(e.dataTransfer?.files?.[0]);
                }}
                className={`flex items-center gap-3 p-2.5 rounded-xl border ${
                  posterDragOver ? "border-primary-container bg-primary-container/10" : "border-white/10 bg-surface-container-lowest"
                }`}
              >
                {form.poster_url ? (
                  <img src={form.poster_url} alt="" className="w-10 h-14 object-cover rounded shrink-0" />
                ) : (
                  <div className="w-10 h-14 rounded bg-surface-container-high shrink-0" />
                )}
                <div className="flex-1 min-w-0 space-y-1">
                  <input
                    type="text"
                    value={form.poster_url}
                    onChange={(e) => setForm({ ...form, poster_url: e.target.value })}
                    placeholder="https://... (yoki rasm tashlang)"
                    className="w-full bg-transparent text-xs sm:text-sm text-white outline-none"
                  />
                  <input
                    ref={posterInputRef}
                    type="file"
                    accept="image/*"
                    className="hidden"
                    onChange={(e) => handlePosterFileUpload(e.target.files?.[0])}
                  />
                  <button
                    type="button"
                    onClick={() => posterInputRef.current?.click()}
                    disabled={uploadingPoster}
                    className="text-[11px] px-2.5 py-1 rounded-lg bg-white/5 hover:bg-white/10 border border-white/10 text-text-secondary"
                  >
                    {uploadingPoster ? "Yuklanmoqda..." : "📷 Rasm yuklash"}
                  </button>
                </div>
              </div>
            </div>

            <div className="md:col-span-2 grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div>
                <label className="block text-xs text-text-secondary mb-1">Yil</label>
                <input
                  type="number"
                  value={form.release_year ?? ""}
                  onChange={(e) => setForm({ ...form, release_year: parseOptionalInt(e.target.value) })}
                  className="w-full bg-surface-container-lowest border border-white/10 rounded-xl p-2.5 text-sm text-white"
                />
              </div>
              <div>
                <label className="block text-xs text-text-secondary mb-1">IMDb</label>
                <input
                  type="number"
                  step="0.1"
                  min="0"
                  max="10"
                  value={form.imdb_rating ?? ""}
                  onChange={(e) => setForm({ ...form, imdb_rating: parseOptionalFloat(e.target.value) })}
                  className="w-full bg-surface-container-lowest border border-white/10 rounded-xl p-2.5 text-sm text-white"
                />
              </div>
              <div>
                <label className="block text-xs text-text-secondary mb-1">Holati</label>
                <select
                  value={form.status}
                  onChange={(e) => setForm({ ...form, status: e.target.value })}
                  className="w-full bg-surface-container-lowest border border-white/10 rounded-xl p-2.5 text-xs sm:text-sm text-white"
                >
                  <option value="ongoing">Davom etmoqda</option>
                  <option value="completed">Tugallangan</option>
                </select>
              </div>
              <div>
                <label className="block text-xs text-text-secondary mb-1">TMDb ID</label>
                <div className="flex gap-1">
                  <input
                    type="number"
                    value={form.tmdb_id ?? ""}
                    onChange={(e) => setForm({ ...form, tmdb_id: normalizeTmdbId(e.target.value) })}
                    className="w-full min-w-0 bg-surface-container-lowest border border-white/10 rounded-xl p-2.5 text-sm text-white"
                  />
                  <button
                    type="button"
                    disabled={!form.tmdb_id || fetchingTmdb}
                    onClick={() => form.tmdb_id && handleSelectTmdbSeries({ id: form.tmdb_id })}
                    className="px-2.5 rounded-xl bg-primary-container/20 text-white border border-primary-container/30 text-xs shrink-0"
                  >
                    ✨
                  </button>
                </div>
              </div>
            </div>

            <div className="md:col-span-2">
              <button
                type="button"
                onClick={() => setShowAdvanced((v) => !v)}
                className="w-full flex items-center justify-between px-3.5 py-2.5 rounded-xl bg-white/[0.03] hover:bg-white/[0.06] border border-white/10 text-xs font-semibold text-text-secondary hover:text-white transition-colors"
              >
                <span className="flex items-center gap-2">
                  <span className="material-symbols-outlined text-base text-primary-container">tune</span>
                  <span>Qo&apos;shimcha sozlamalar (Treyler, Manba, Studiya)</span>
                </span>
                <span className="material-symbols-outlined text-base">
                  {showAdvanced ? "expand_less" : "expand_more"}
                </span>
              </button>
            </div>

            {showAdvanced && (
              <>
                <div>
                  <label className="block text-xs text-text-secondary mb-1">Treyler URL</label>
                  <input
                    type="text"
                    value={form.trailer_url}
                    onChange={(e) => setForm({ ...form, trailer_url: e.target.value })}
                    className="w-full bg-surface-container-lowest border border-white/10 rounded-xl p-2.5 text-sm text-white"
                  />
                </div>

                <div>
                  <label className="block text-xs text-text-secondary mb-1">Manba (Source)</label>
                  <select
                    value={form.source_id}
                    onChange={(e) =>
                      setForm({ ...form, source_id: e.target.value === "" ? "" : parseInt(e.target.value, 10) })
                    }
                    className="w-full bg-surface-container-lowest border border-white/10 rounded-xl p-2.5 text-xs sm:text-sm text-white"
                  >
                    <option value="">Avtomatik topic / tanlanmagan</option>
                    {sources.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name} ({s.type})
                      </option>
                    ))}
                  </select>
                </div>

                <div className="md:col-span-2">
                  <label className="block text-xs text-text-secondary mb-1.5">Ovoz / Studiya</label>
                  <div className="flex flex-wrap gap-1.5">
                    {[
                      { id: "uzmovi", label: "Uzmovi" },
                      { id: "asilmedia", label: "Asilmedia" },
                      { id: "kinochilar", label: "Kinochilar" },
                      { id: "anitoob", label: "AniToob" },
                      { id: "animeelar", label: "Animeelar" },
                      { id: "boshqa", label: "Boshqa" },
                    ].map((opt) => (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => setForm({ ...form, source_type: opt.id })}
                        className={`px-3 py-1.5 rounded-xl text-xs font-semibold border ${
                          form.source_type === opt.id
                            ? "bg-primary-container text-white border-primary-container"
                            : "bg-surface-container-lowest text-text-secondary border-white/10"
                        }`}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                </div>
              </>
            )}

            {!editingId && (
              <div className="md:col-span-2 bg-surface-container-high/40 border border-white/10 rounded-xl p-3">
                <label className="flex items-center gap-2.5 cursor-pointer text-xs">
                  <input
                    type="checkbox"
                    checked={autoOpenTopic}
                    onChange={(e) => setAutoOpenTopic(e.target.checked)}
                    className="w-4 h-4 rounded text-primary-container"
                  />
                  <span>Telegram guruhida serial uchun avtomatik Topic ochilsin</span>
                </label>
              </div>
            )}

            {autoTaxonomyHint && (
              <div className="md:col-span-2 text-xs text-emerald-300 bg-emerald-500/10 border border-emerald-500/20 px-3 py-2 rounded-xl">
                ✨ Avto-belgilandi: <strong>{autoTaxonomyHint}</strong>
              </div>
            )}

            <div className="md:col-span-2">
              <label className="block text-xs text-text-secondary mb-1.5">Kategoriyalar</label>
              <div className="flex flex-wrap gap-1.5">
                {categories.map((c) => {
                  const checked = form.category_ids.includes(c.id);
                  return (
                    <button
                      key={c.id}
                      type="button"
                      onClick={() =>
                        setForm((prev) => ({
                          ...prev,
                          category_ids: checked
                            ? prev.category_ids.filter((x) => x !== c.id)
                            : [...prev.category_ids, c.id],
                        }))
                      }
                      className={`px-3 py-1.5 rounded-xl text-xs border ${
                        checked
                          ? "bg-primary-container/20 border-primary-container text-white font-semibold"
                          : "bg-surface-container-lowest border-white/10 text-text-secondary"
                      }`}
                    >
                      {c.name}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="md:col-span-2">
              <label className="block text-xs text-text-secondary mb-1.5">Sahifalar</label>
              <div className="flex flex-wrap gap-1.5">
                {pages.map((p) => {
                  const checked = form.page_ids.includes(p.id);
                  return (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() =>
                        setForm((prev) => ({
                          ...prev,
                          page_ids: checked
                            ? prev.page_ids.filter((x) => x !== p.id)
                            : [...prev.page_ids, p.id],
                        }))
                      }
                      className={`px-3 py-1.5 rounded-xl text-xs border ${
                        checked
                          ? "bg-primary-container/20 border-primary-container text-white font-semibold"
                          : "bg-surface-container-lowest border-white/10 text-text-secondary"
                      }`}
                    >
                      {p.title}
                    </button>
                  );
                })}
              </div>
            </div>
          </form>
        </div>
      )}
    </DraggableModal>
  );
}
