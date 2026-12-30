"use client";

import React, { useState, useRef, useEffect } from "react";
import DraggableModal from "@/components/DraggableModal";
import CollectionPickerField from "@/components/CollectionPickerField";
import { fetchApi, fetchApiUpload } from "@/lib/api";
import {
  normalizeTmdbId,
  filterDuplicateResults,
  mergeTmdbDetails,
  parseOptionalInt,
  parseOptionalFloat,
  normalizeOptionalDuration,
  validateMovieFormClient,
  formatTmdbSearchDisplay,
  checkTmdbTypeMismatch,
} from "@/lib/tmdbFormHelpers.mjs";
import { inferAutoTaxonomy } from "@/lib/operatorHelpers.mjs";

export interface MovieFormState {
  title: string;
  description: string;
  genres: string;
  tmdb_id: number | null;
  release_year: number | null;
  duration_minutes: number | null;
  poster_url: string;
  trailer_url: string;
  director: string;
  cast: string;
  imdb_rating: number | null;
  category_ids: number[];
  page_ids: number[];
  source_id: number | "";
  is_18_plus: boolean;
  source_type: string;
  custom_source_name: string;
  custom_source_logo: string;
}

interface MovieFormModalProps {
  isOpen: boolean;
  onClose: () => void;
  editingId: number | null;
  initialState: MovieFormState;
  categories: { id: number; name: string }[];
  pages: { id: number; title: string }[];
  sources: { id: number; name: string; type: string; chat_id: number; topic_id: number | null }[];
  existingTopicId?: number | null;
  onSaved: (savedMovie: any, isNew: boolean, topicMsg?: string) => void;
  onOpenVideo: (movieId: number, title: string) => void;
}

export default function MovieFormModal({
  isOpen,
  onClose,
  editingId,
  initialState,
  categories,
  pages,
  sources,
  existingTopicId,
  onSaved,
  onOpenVideo,
}: MovieFormModalProps) {
  const [form, setForm] = useState<MovieFormState>(initialState);
  const [autoOpenTopic, setAutoOpenTopic] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [createdStep, setCreatedStep] = useState<{
    id: number;
    code: string;
    title: string;
    topicNotice: string;
  } | null>(null);

  // TMDb search states
  const [tmdbQuery, setTmdbQuery] = useState("");
  const [tmdbSearching, setTmdbSearching] = useState(false);
  const [tmdbResults, setTmdbResults] = useState<any[]>([]);
  const [showTmdbResults, setShowTmdbResults] = useState(false);
  const [fetchingTmdb, setFetchingTmdb] = useState(false);
  const [fillEmptyOnly, setFillEmptyOnly] = useState(false);
  const [duplicateWarning, setDuplicateWarning] = useState<{ exact: any[]; similar: any[] } | null>(null);
  const [titleVariants, setTitleVariants] = useState<{
    uz?: string;
    en?: string;
    orig?: string;
    ru?: string;
  } | null>(null);

  // Poster drag-drop upload
  const [uploadingPoster, setUploadingPoster] = useState(false);
  const [posterDragOver, setPosterDragOver] = useState(false);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [autoTaxonomyHint, setAutoTaxonomyHint] = useState<string | null>(null);
  const [selectedCollectionIds, setSelectedCollectionIds] = useState<number[]>([]);
  const [collectionsDirty, setCollectionsDirty] = useState(false);
  const posterInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (isOpen) {
      setForm(initialState);
      setErrorMsg(null);
      setFieldErrors({});
      setCreatedStep(null);
      setTmdbQuery("");
      setTmdbResults([]);
      setShowTmdbResults(false);
      setDuplicateWarning(null);
      setTitleVariants(null);
      setFillEmptyOnly(false);
      setShowAdvanced(false);
      setAutoTaxonomyHint(null);
      setSelectedCollectionIds([]);
      setCollectionsDirty(false);
      if (editingId) {
        let active = true;
        fetchApi(`/collections/admin/memberships?movie_id=${editingId}`)
          .then((res) => {
            if (active && Array.isArray(res?.collection_ids)) {
              setSelectedCollectionIds(res.collection_ids);
            }
          })
          .catch((err: any) => {
            if (active) {
              setErrorMsg(err?.message || "Mavjud to'plamlarni yuklashda xatolik.");
            }
          });
        return () => {
          active = false;
        };
      }
    }
  }, [isOpen, editingId, initialState]);

  const handleTmdbSearch = async () => {
    if (!tmdbQuery.trim()) return;
    setTmdbSearching(true);
    setErrorMsg(null);
    setDuplicateWarning(null);
    try {
      const data = await fetchApi(
        `/content-lookup/search?query=${encodeURIComponent(tmdbQuery.trim())}&content_type=movie`
      );
      const list = Array.isArray(data) ? data : [];
      setTmdbResults(list);
      setShowTmdbResults(true);
      if (list.length > 0 && list.every((it) => checkTmdbTypeMismatch(it, "movie").mismatched)) {
        setErrorMsg(checkTmdbTypeMismatch(list[0], "movie").message);
      }
    } catch (err: any) {
      setErrorMsg("TMDb qidiruvda xatolik: " + err.message);
    } finally {
      setTmdbSearching(false);
    }
  };

  const handleSelectTmdbMovie = async (movieItem: any) => {
    const mismatch = checkTmdbTypeMismatch(movieItem, "movie");
    if (mismatch.mismatched) {
      setErrorMsg(mismatch.message);
      return;
    }
    setFetchingTmdb(true);
    setErrorMsg(null);
    setDuplicateWarning(null);
    try {
      const details = await fetchApi(`/content-lookup/details/movie/${movieItem.id}`);
      if (details) {
        const taxonomy = inferAutoTaxonomy(details, categories, pages, "movie");
        if (taxonomy.reason) setAutoTaxonomyHint(taxonomy.reason);

        setTitleVariants({
          uz: details.uz_title || details.title,
          en: details.en_title || details.title_en,
          orig: details.original_title,
          ru: details.raw_title,
        });

        setForm((prev) => {
          const merged = mergeTmdbDetails(
            prev,
            {
              title: details.title || movieItem.title || prev.title,
              description: details.description || prev.description,
              isTitleTranslated: details.is_title_translated,
              isDescriptionTranslated: details.is_translated,
              tmdb_id: details.tmdb_id || movieItem.id,
              poster_url: details.poster_url || prev.poster_url,
              trailer_url: details.trailer_url || prev.trailer_url,
              genres: details.genres
                ? Array.isArray(details.genres)
                  ? details.genres.join(", ")
                  : String(details.genres)
                : prev.genres,
              director: details.director || prev.director,
              cast: details.cast || prev.cast,
              release_year:
                Number(details.release_year) || prev.release_year || new Date().getFullYear(),
              duration_minutes:
                Number(details.runtime) ||
                Number(details.duration_minutes) ||
                prev.duration_minutes ||
                120,
              imdb_rating:
                details.tmdb_rating ??
                details.vote_average ??
                (movieItem.vote_average
                  ? Math.round(movieItem.vote_average * 10) / 10
                  : prev.imdb_rating),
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
            `/content-lookup/duplicates?tmdb_id=${movieItem.id}&title=${encodeURIComponent(
              details.title || ""
            )}&original_title=${encodeURIComponent(details.original_title || "")}&year=${
              details.release_year || ""
            }`
          );
          const filteredDup = filterDuplicateResults(dupRes, editingId, "movie");
          if (filteredDup) setDuplicateWarning(filteredDup);
        } catch {
          // ignore duplicate lookup failure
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
        setFieldErrors((prev) => ({ ...prev, poster_url: "" }));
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

    const check = validateMovieFormClient(form);
    setFieldErrors(check.errors);
    if (!check.valid) {
      setErrorMsg(check.firstError || "Ma'lumotlarni to'g'ri to'ldiring.");
      return;
    }

    const currentYear = new Date().getFullYear();
    const cleanYear = form.release_year ?? currentYear;
    const cleanDuration = normalizeOptionalDuration(form.duration_minutes);
    const rawRating = form.imdb_rating ?? 0;
    const cleanRating = Math.min(10, Math.max(0, Math.round(rawRating * 10) / 10));

    const payload: Record<string, any> = {
      ...form,
      title: form.title.trim(),
      description: form.description.trim(),
      genres: form.genres.trim(),
      poster_url: form.poster_url.trim(),
      trailer_url: form.trailer_url.trim(),
      director: form.director.trim(),
      cast: form.cast.trim(),
      tmdb_id: normalizeTmdbId(form.tmdb_id),
      year: cleanYear,
      release_year: cleanYear,
      imdb_rating: cleanRating,
      runtime: cleanDuration,
      duration_minutes: cleanDuration,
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
        const updated = await fetchApi(`/movies/${editingId}`, {
          method: "PUT",
          body: JSON.stringify(payload),
        });
        if (collectionsDirty) {
          await fetchApi("/collections/admin/memberships", {
            method: "PUT",
            body: JSON.stringify({
              movie_id: editingId,
              collection_ids: selectedCollectionIds,
            }),
          });
        }
        onSaved(updated, false);
        onClose();
      } else {
        const created = await fetchApi("/movies", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        let collectionNotice = "";
        if (created?.id && selectedCollectionIds.length > 0) {
          try {
            await fetchApi("/collections/admin/memberships", {
              method: "PUT",
              body: JSON.stringify({
                movie_id: created.id,
                collection_ids: selectedCollectionIds,
              }),
            });
          } catch (colErr: any) {
            collectionNotice = `To'plamga biriktirilmadi: ${colErr.message}`;
          }
        }
        let topicNotice = "";
        if (autoOpenTopic && created?.id) {
          try {
            const selectedSource = sources.find((s) => s.id === form.source_id);
            const openBody = selectedSource?.chat_id
              ? JSON.stringify({ chat_id: selectedSource.chat_id })
              : undefined;
            await fetchApi(`/movies/${created.id}/open-topic`, {
              method: "POST",
              body: openBody,
            });
            topicNotice = "Telegram guruhida topic ochildi.";
          } catch (topicErr: any) {
            topicNotice = `Topic ochilmadi: ${topicErr.message}`;
          }
        }
        const combinedNotice = [topicNotice, collectionNotice].filter(Boolean).join(" ");
        onSaved(created, true, combinedNotice);
        setCreatedStep({
          id: created.id,
          code: created.code,
          title: created.title,
          topicNotice: combinedNotice,
        });
      }
    } catch (err: any) {
      setErrorMsg(err.message || "Saqlashda xatolik yuz berdi.");
    } finally {
      setSubmitting(false);
    }
  };

  const descLen = form.description.trim().length;

  const footer = createdStep ? (
    <div className="flex flex-col-reverse sm:flex-row sm:justify-between gap-2.5">
      <button
        type="button"
        onClick={onClose}
        className="px-4 py-2.5 rounded-xl border border-white/10 text-xs sm:text-sm text-text-secondary hover:bg-white/5 min-h-[44px]"
      >
        Keyinroq yuklayman
      </button>
      <button
        type="button"
        onClick={() => {
          const targetId = createdStep.id;
          const targetTitle = createdStep.title;
          onClose();
          onOpenVideo(targetId, targetTitle);
        }}
        className="px-5 py-2.5 rounded-xl bg-primary-container text-white text-xs sm:text-sm font-bold hover:opacity-90 flex items-center justify-center gap-2 min-h-[44px]"
      >
        <span className="material-symbols-outlined text-lg">upload</span>
        <span>Hozir Video Yuklash / Ulash</span>
      </button>
    </div>
  ) : (
    <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2.5">
      <button
        type="button"
        onClick={onClose}
        disabled={submitting}
        className="px-5 py-2.5 rounded-xl border border-white/10 text-xs sm:text-sm font-medium text-text-secondary hover:bg-white/5 min-h-[44px]"
      >
        Bekor qilish
      </button>
      <button
        type="submit"
        form="movie-wizard-form"
        disabled={submitting}
        className="px-6 py-2.5 rounded-xl bg-primary-container text-white text-xs sm:text-sm font-bold hover:opacity-90 disabled:opacity-50 flex items-center justify-center gap-2 min-h-[44px]"
      >
        {submitting ? (
          <>
            <span className="animate-spin material-symbols-outlined text-base">progress_activity</span>
            <span>Saqlanmoqda...</span>
          </>
        ) : (
          <span>{editingId ? "O'zgarishlarni saqlash" : "Saqlash va Video qo'shish ->"}</span>
        )}
      </button>
    </div>
  );

  return (
    <DraggableModal
      isOpen={isOpen}
      onClose={() => !submitting && onClose()}
      preventClose={submitting}
      title={
        createdStep
          ? "2-bosqich: Video biriktirish"
          : editingId
          ? "Kinoni tahrirlash"
          : "1-bosqich: Yangi Kino qo'shish"
      }
      subtitle={
        createdStep
          ? `Kino saqlandi • Kod: #${createdStep.code}`
          : "TMDb orqali avtomatik to'ldiring yoki qo'lda kiriting"
      }
      footer={footer}
      maxWidthClass="max-w-3xl"
    >
      {createdStep ? (
        <div className="space-y-4 py-2">
          {(() => {
            const topicFailed = Boolean(
              createdStep.topicNotice &&
              createdStep.topicNotice.includes("Topic ochilmadi:")
            );
            const collectionFailed = Boolean(
              createdStep.topicNotice &&
              createdStep.topicNotice.includes("To'plamga biriktirilmadi:")
            );
            const hasWarning = topicFailed || collectionFailed;
            return (
              <div
                className={`p-4 rounded-2xl border flex items-start gap-3 ${
                  hasWarning
                    ? "bg-red-500/10 border-[#E50914]/40"
                    : "bg-emerald-500/10 border-emerald-500/30"
                }`}
              >
                <span
                  className={`material-symbols-outlined text-2xl shrink-0 ${
                    hasWarning ? "text-[#E50914]" : "text-emerald-400"
                  }`}
                >
                  {hasWarning ? "error" : "check_circle"}
                </span>
                <div className={`text-sm space-y-2 flex-1 ${hasWarning ? "text-red-200" : "text-emerald-200"}`}>
                  <div className="font-bold">
                    {createdStep.title} — Kod: <code className="bg-black/40 px-2 py-0.5 rounded">#{createdStep.code}</code>
                  </div>
                  {createdStep.topicNotice && (
                    <div className={`text-xs ${hasWarning ? "text-red-300" : "text-emerald-300/90"}`}>
                      {createdStep.topicNotice}
                    </div>
                  )}
                  {topicFailed && (
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={async () => {
                        setSubmitting(true);
                        try {
                          const selectedSource = sources.find((s) => s.id === form.source_id);
                          const openBody = selectedSource?.chat_id
                            ? JSON.stringify({ chat_id: selectedSource.chat_id })
                            : undefined;
                          await fetchApi(`/movies/${createdStep.id}/open-topic`, {
                            method: "POST",
                            body: openBody,
                          });
                          setCreatedStep({ ...createdStep, topicNotice: "Telegram guruhida topic ochildi." });
                        } catch (topicErr: any) {
                          setCreatedStep({ ...createdStep, topicNotice: `Topic ochilmadi: ${topicErr.message}` });
                        } finally {
                          setSubmitting(false);
                        }
                      }}
                      className="px-3 py-1.5 rounded-lg bg-[#E50914] text-white text-xs font-semibold hover:opacity-90 disabled:opacity-50"
                    >
                      {submitting ? "Ochilmoqda..." : "Topicni qayta ochish"}
                    </button>
                  )}
                  <p className="text-xs text-text-secondary">
                    Kino saytda chop etilishi uchun endi video fayl yuklang yoki Telegram storage xabar linkini ulang.
                  </p>
                </div>
              </div>
            );
          })()}
        </div>
      ) : (
        <div className="space-y-5">
          {errorMsg && (
            <div className="p-3.5 rounded-xl bg-red-500/15 border border-red-500/40 text-xs sm:text-sm text-red-200 flex items-start gap-2">
              <span className="material-symbols-outlined text-red-400 shrink-0">error</span>
              <span>{errorMsg}</span>
            </div>
          )}

          {/* TMDb Auto-Fill Block */}
          <div className="bg-surface-container-high/40 border border-primary-container/30 rounded-2xl p-3.5 sm:p-4">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5">
              <div className="flex items-center gap-2">
                <span className="material-symbols-outlined text-primary-container text-lg">
                  auto_awesome
                </span>
                <span className="text-xs sm:text-sm font-semibold text-text-primary">
                  TMDb Avto-Info (O&apos;zbekcha tarjima)
                </span>
              </div>
              {editingId && (
                <label className="flex items-center gap-1.5 text-[11px] text-text-secondary cursor-pointer">
                  <input
                    type="checkbox"
                    checked={fillEmptyOnly}
                    onChange={(e) => setFillEmptyOnly(e.target.checked)}
                    className="w-3.5 h-3.5 rounded border-white/10 bg-surface-container-lowest text-primary-container"
                  />
                  <span>Faqat bo&apos;sh maydonlarni to&apos;ldirish</span>
                </label>
              )}
            </div>

            <div className="flex flex-col sm:flex-row gap-2">
              <div className="relative flex-1">
                <input
                  type="text"
                  className="w-full bg-surface-container-lowest border border-white/10 rounded-xl pl-9 pr-3 py-2.5 text-sm text-text-primary placeholder:text-text-secondary/60 focus:border-primary-container focus:outline-none"
                  placeholder="O'zbekcha, inglizcha, ruscha nomi yoki TMDb ID..."
                  value={tmdbQuery}
                  onChange={(e) => setTmdbQuery(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      handleTmdbSearch();
                    }
                  }}
                />
                <span className="material-symbols-outlined absolute left-2.5 top-2.5 text-text-secondary text-lg">
                  search
                </span>
              </div>
              <button
                type="button"
                onClick={handleTmdbSearch}
                disabled={tmdbSearching || !tmdbQuery.trim()}
                className="bg-primary-container hover:opacity-90 disabled:opacity-50 text-white px-4 py-2.5 rounded-xl text-xs sm:text-sm font-semibold flex items-center justify-center gap-1.5 min-h-[42px] shrink-0"
              >
                <span className="material-symbols-outlined text-base">
                  {tmdbSearching ? "progress_activity" : "travel_explore"}
                </span>
                <span>{tmdbSearching ? "Qidirilmoqda..." : "Qidirish"}</span>
              </button>
            </div>

            {showTmdbResults && (
              <div className="mt-3 bg-surface-container-lowest border border-white/10 rounded-xl p-2 max-h-64 overflow-y-auto custom-scrollbar space-y-1">
                <div className="flex items-center justify-between px-2 py-1 border-b border-white/5 text-xs text-text-secondary">
                  <span>Natijalar ({tmdbResults.length})</span>
                  <button
                    type="button"
                    onClick={() => setShowTmdbResults(false)}
                    className="hover:text-white"
                  >
                    Yopish ✕
                  </button>
                </div>
                {tmdbResults.length === 0 ? (
                  <p className="p-3 text-center text-xs text-text-secondary">Topilmadi</p>
                ) : (
                  tmdbResults.map((item) => {
                    const display = formatTmdbSearchDisplay(item);
                    const mismatch = checkTmdbTypeMismatch(item, "movie");
                    const typeBadge =
                      mismatch.actualType === "movie"
                        ? "Kino"
                        : mismatch.actualType === "series"
                        ? "Serial"
                        : null;
                    return (
                    <div
                      key={`${item.content_type || "movie"}-${item.id}`}
                      className="flex items-center justify-between gap-2 p-2 rounded-lg hover:bg-white/5"
                    >
                      <div className="flex items-center gap-2.5 min-w-0">
                        {item.poster_url ? (
                          <img
                            src={item.poster_url}
                            alt={display.primary}
                            className="w-9 h-12 object-cover rounded shrink-0"
                          />
                        ) : (
                          <div className="w-9 h-12 bg-surface-container-high rounded shrink-0" />
                        )}
                        <div className="min-w-0">
                          <div className="text-xs sm:text-sm font-medium text-text-primary truncate">
                            {display.primary}
                          </div>
                          {display.secondary && (
                            <div className="text-[10px] text-text-secondary/80 truncate">
                              {display.secondary}
                            </div>
                          )}
                          <div className="text-[11px] text-text-secondary flex items-center gap-2 flex-wrap">
                            <span>{item.release_year || "Yil ?"}</span>
                            {item.vote_average ? (
                              <span className="text-rating-gold">★ {item.vote_average.toFixed(1)}</span>
                            ) : null}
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
                        onClick={() => handleSelectTmdbMovie(item)}
                        disabled={fetchingTmdb}
                        className={`px-3 py-1.5 rounded-lg text-xs font-semibold shrink-0 transition-colors border ${
                          mismatch.mismatched
                            ? "bg-red-500/10 border-red-500/40 text-red-300 hover:bg-red-500/20"
                            : "bg-primary-container/20 hover:bg-primary-container text-primary-container hover:text-white border-primary-container/40"
                        }`}
                      >
                        {fetchingTmdb ? "..." : mismatch.mismatched ? "Serial ekan" : "Tanlash"}
                      </button>
                    </div>
                    );
                  })
                )}
              </div>
            )}
          </div>

          {duplicateWarning && (duplicateWarning.exact?.length > 0 || duplicateWarning.similar?.length > 0) && (
            <div className="p-3 rounded-xl bg-red-500/15 border border-red-500/40 text-xs text-red-200 space-y-1">
              <div className="font-bold">⚠️ Bazada mos yoki o&apos;xshash media topildi:</div>
              {[...(duplicateWarning.exact || []), ...(duplicateWarning.similar || [])].map((d: any, i: number) => (
                <div key={i}>
                  • <b>{d.title}</b> ({d.year || "?"}) — #{d.code || d.id}
                </div>
              ))}
            </div>
          )}

          <form id="movie-wizard-form" onSubmit={handleSubmit} className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
            {/* Title */}
            <div className="md:col-span-2">
              <label className="block text-xs font-medium text-text-secondary mb-1">
                Sarlavha *
              </label>
              <input
                type="text"
                value={form.title}
                onChange={(e) => setForm({ ...form, title: e.target.value })}
                placeholder="Kino nomi..."
                className={`w-full bg-surface-container-lowest border rounded-xl p-3 text-sm text-text-primary focus:outline-none ${
                  fieldErrors.title ? "border-red-500" : "border-white/10 focus:border-primary-container"
                }`}
              />
              {fieldErrors.title && <p className="text-[11px] text-red-400 mt-1">{fieldErrors.title}</p>}
              {titleVariants && (titleVariants.en || titleVariants.orig || titleVariants.ru) && (
                <div className="flex flex-wrap gap-1.5 mt-2">
                  {[
                    { key: "uz", label: `🇺🇿 ${titleVariants.uz}`, val: titleVariants.uz },
                    { key: "en", label: `🇬🇧 ${titleVariants.en}`, val: titleVariants.en },
                    { key: "orig", label: `🌐 ${titleVariants.orig}`, val: titleVariants.orig },
                    { key: "ru", label: `🇷🇺 ${titleVariants.ru}`, val: titleVariants.ru },
                  ]
                    .filter((v) => v.val)
                    .map((v) => (
                      <button
                        key={v.key}
                        type="button"
                        onClick={() => setForm((p) => ({ ...p, title: v.val! }))}
                        className={`px-2 py-1 rounded-lg text-[11px] border ${
                          form.title === v.val
                            ? "bg-primary-container/20 border-primary-container text-white"
                            : "bg-surface-container border-white/10 text-text-secondary hover:text-white"
                        }`}
                      >
                        {v.label}
                      </button>
                    ))}
                </div>
              )}
            </div>

            {/* Description */}
            <div className="md:col-span-2">
              <div className="flex justify-between items-center mb-1">
                <label className="text-xs font-medium text-text-secondary">
                  Ta&apos;rif (O&apos;zbek tilida) *
                </label>
                <span className={`text-[11px] font-mono ${descLen >= 15 ? "text-emerald-400" : "text-red-400"}`}>
                  {descLen}/15+ belgi
                </span>
              </div>
              <textarea
                rows={3}
                value={form.description}
                onChange={(e) => setForm({ ...form, description: e.target.value })}
                placeholder="Kino haqida qisqacha (kamida 15 belgi)..."
                className={`w-full bg-surface-container-lowest border rounded-xl p-3 text-sm text-text-primary focus:outline-none ${
                  fieldErrors.description ? "border-red-500" : "border-white/10 focus:border-primary-container"
                }`}
              />
              {fieldErrors.description && (
                <p className="text-[11px] text-red-400 mt-1">{fieldErrors.description}</p>
              )}
            </div>

            {/* Poster URL + Live Preview + Drag-drop upload */}
            <div className="md:col-span-2">
              <label className="block text-xs font-medium text-text-secondary mb-1">
                Poster URL yoki rasm tashlash *
              </label>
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
                className={`flex items-center gap-3 p-2.5 rounded-xl border transition-colors ${
                  posterDragOver
                    ? "border-primary-container bg-primary-container/10"
                    : fieldErrors.poster_url
                    ? "border-red-500 bg-surface-container-lowest"
                    : "border-white/10 bg-surface-container-lowest"
                }`}
              >
                {form.poster_url ? (
                  <img
                    src={form.poster_url}
                    alt="Poster"
                    className="w-11 h-16 object-cover rounded-lg border border-white/10 shrink-0"
                  />
                ) : (
                  <div className="w-11 h-16 rounded-lg bg-surface-container-high flex items-center justify-center text-text-secondary shrink-0">
                    <span className="material-symbols-outlined text-lg">image</span>
                  </div>
                )}
                <div className="flex-1 min-w-0 space-y-1.5">
                  <input
                    type="text"
                    value={form.poster_url}
                    onChange={(e) => setForm({ ...form, poster_url: e.target.value })}
                    placeholder="https://... (yoki rasmni shu yerga tashlang)"
                    className="w-full bg-transparent text-xs sm:text-sm text-text-primary focus:outline-none"
                  />
                  <div className="flex items-center gap-2">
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
                      className="text-[11px] px-2.5 py-1 rounded-lg bg-white/5 hover:bg-white/10 border border-white/10 text-text-secondary hover:text-white"
                    >
                      {uploadingPoster ? "Yuklanmoqda..." : "📷 Rasm yuklash (Drag & Drop)"}
                    </button>
                  </div>
                </div>
              </div>
              {fieldErrors.poster_url && (
                <p className="text-[11px] text-red-400 mt-1">{fieldErrors.poster_url}</p>
              )}
            </div>

            {/* Trailer + Genres */}
            <div>
              <label className="block text-xs font-medium text-text-secondary mb-1">
                Janrlar (matn) *
              </label>
              <input
                type="text"
                value={form.genres}
                onChange={(e) => setForm({ ...form, genres: e.target.value })}
                placeholder="Jangari, Drama..."
                className={`w-full bg-surface-container-lowest border rounded-xl p-2.5 text-sm text-text-primary focus:outline-none ${
                  fieldErrors.genres ? "border-red-500" : "border-white/10 focus:border-primary-container"
                }`}
              />
              {fieldErrors.genres && <p className="text-[11px] text-red-400 mt-1">{fieldErrors.genres}</p>}
            </div>

            {/* Collapsible Advanced Options */}
            <div className="md:col-span-2">
              <button
                type="button"
                onClick={() => setShowAdvanced((v) => !v)}
                className="w-full flex items-center justify-between px-3.5 py-2.5 rounded-xl bg-white/[0.03] hover:bg-white/[0.06] border border-white/10 text-xs font-semibold text-text-secondary hover:text-white transition-colors"
              >
                <span className="flex items-center gap-2">
                  <span className="material-symbols-outlined text-base text-primary-container">tune</span>
                  <span>Qo&apos;shimcha sozlamalar (Treyler, Aktyorlar, Manba, 18+)</span>
                </span>
                <span className="material-symbols-outlined text-base">
                  {showAdvanced ? "expand_less" : "expand_more"}
                </span>
              </button>
            </div>

            {showAdvanced && (
              <>
                <div>
                  <label className="block text-xs font-medium text-text-secondary mb-1">
                    Treyler URL (ixtiyoriy)
                  </label>
                  <input
                    type="text"
                    value={form.trailer_url}
                    onChange={(e) => setForm({ ...form, trailer_url: e.target.value })}
                    placeholder="https://youtube.com/watch?v=..."
                    className="w-full bg-surface-container-lowest border border-white/10 rounded-xl p-2.5 text-sm text-text-primary focus:border-primary-container focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-text-secondary mb-1">Rejissyor</label>
                  <input
                    type="text"
                    value={form.director}
                    onChange={(e) => setForm({ ...form, director: e.target.value })}
                    className="w-full bg-surface-container-lowest border border-white/10 rounded-xl p-2.5 text-sm text-text-primary focus:border-primary-container focus:outline-none"
                  />
                </div>
                <div className="md:col-span-2">
                  <label className="block text-xs font-medium text-text-secondary mb-1">Aktyorlar</label>
                  <input
                    type="text"
                    value={form.cast}
                    onChange={(e) => setForm({ ...form, cast: e.target.value })}
                    className="w-full bg-surface-container-lowest border border-white/10 rounded-xl p-2.5 text-sm text-text-primary focus:border-primary-container focus:outline-none"
                  />
                </div>
              </>
            )}

            {/* Auto-topic */}
            {!editingId && (
              <div className="md:col-span-2 bg-surface-container-high/40 border border-white/10 rounded-xl p-3">
                <label className="flex items-start gap-2.5 cursor-pointer text-xs">
                  <input
                    type="checkbox"
                    checked={autoOpenTopic}
                    onChange={(e) => setAutoOpenTopic(e.target.checked)}
                    className="mt-0.5 w-4 h-4 rounded border-white/10 bg-surface-container-lowest text-primary-container"
                  />
                  <div>
                    <span className="font-semibold text-text-primary">
                      Telegram guruhida avtomatik Topic ochilsin
                    </span>
                    <p className="text-text-secondary mt-0.5">
                      Saqlanishi bilan topic ochiladi — video tashlansa bot avto-indekslaydi.
                    </p>
                  </div>
                </label>
              </div>
            )}

            {showAdvanced && (
              <>
                <div className="md:col-span-2 grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-medium text-text-secondary mb-1">
                      Manba (Source)
                    </label>
                    <select
                      value={form.source_id}
                      onChange={(e) =>
                        setForm({ ...form, source_id: e.target.value === "" ? "" : parseInt(e.target.value, 10) })
                      }
                      className="w-full bg-surface-container-lowest border border-white/10 rounded-xl p-2.5 text-xs sm:text-sm text-text-primary focus:border-primary-container focus:outline-none"
                    >
                      <option value="">Avtomatik topic / tanlanmagan</option>
                      {sources.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.name} ({s.type})
                        </option>
                      ))}
                    </select>
                    {editingId && existingTopicId && (
                      <p className="text-[11px] text-emerald-400 mt-1">Faol Topic: #{existingTopicId}</p>
                    )}
                  </div>

                  <div>
                    <label className="block text-xs font-medium text-text-secondary mb-1">
                      Ovoz / Studiya
                    </label>
                    <div className="flex gap-1.5">
                      {[
                        { id: "uzmovi", label: "Uzmovi" },
                        { id: "asilmedia", label: "Asilmedia" },
                        { id: "boshqa", label: "Boshqa" },
                      ].map((opt) => (
                        <button
                          key={opt.id}
                          type="button"
                          onClick={() => setForm({ ...form, source_type: opt.id })}
                          className={`flex-1 py-2.5 px-2 rounded-xl text-xs font-semibold border transition-colors ${
                            form.source_type === opt.id
                              ? "bg-primary-container text-white border-primary-container"
                              : "bg-surface-container-lowest text-text-secondary border-white/10 hover:text-white"
                          }`}
                        >
                          {opt.label}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>

                {form.source_type === "boshqa" && (
                  <div className="md:col-span-2 grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <input
                      type="text"
                      placeholder="Studiya nomi..."
                      value={form.custom_source_name}
                      onChange={(e) => setForm({ ...form, custom_source_name: e.target.value })}
                      className="w-full bg-surface-container-lowest border border-white/10 rounded-xl p-2.5 text-xs text-text-primary"
                    />
                    <input
                      type="text"
                      placeholder="Studiya logo URL..."
                      value={form.custom_source_logo}
                      onChange={(e) => setForm({ ...form, custom_source_logo: e.target.value })}
                      className="w-full bg-surface-container-lowest border border-white/10 rounded-xl p-2.5 text-xs text-text-primary"
                    />
                  </div>
                )}

                <div className="md:col-span-2 bg-red-950/20 border border-red-500/30 rounded-xl p-3">
                  <label className="flex items-center justify-between cursor-pointer text-xs sm:text-sm">
                    <span className="font-semibold text-red-200">🔞 18+ Yosh chegarasi</span>
                    <input
                      type="checkbox"
                      checked={form.is_18_plus}
                      onChange={(e) => setForm({ ...form, is_18_plus: e.target.checked })}
                      className="w-5 h-5 rounded border-red-500/40 bg-surface-container-lowest text-primary-container"
                    />
                  </label>
                </div>
              </>
            )}

            {autoTaxonomyHint && (
              <div className="md:col-span-2 text-xs text-emerald-300 bg-emerald-500/10 border border-emerald-500/20 px-3 py-2 rounded-xl">
                ✨ Avto-belgilandi: <strong>{autoTaxonomyHint}</strong> (xohlasangiz pastdan o&apos;zgartiring)
              </div>
            )}

            {/* Genres */}
            <div className="md:col-span-2">
              <label className="block text-xs font-medium text-text-secondary mb-1.5">
                Janrlar
              </label>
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
                      className={`px-3 py-1.5 rounded-xl text-xs border transition-colors ${
                        checked
                          ? "bg-primary-container/20 border-primary-container text-white font-semibold"
                          : "bg-surface-container-lowest border-white/10 text-text-secondary hover:text-white"
                      }`}
                    >
                      {c.name}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Collections */}
            <CollectionPickerField
              selectedIds={selectedCollectionIds}
              onChange={(nextIds) => {
                setSelectedCollectionIds(nextIds);
                setCollectionsDirty(true);
              }}
              disabled={submitting}
            />

            {/* Pages */}
            <div className="md:col-span-2">
              <label className="block text-xs font-medium text-text-secondary mb-1.5">
                Sahifalar
              </label>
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
                      className={`px-3 py-1.5 rounded-xl text-xs border transition-colors ${
                        checked
                          ? "bg-primary-container/20 border-primary-container text-white font-semibold"
                          : "bg-surface-container-lowest border-white/10 text-text-secondary hover:text-white"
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
