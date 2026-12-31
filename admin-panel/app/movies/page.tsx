"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { fetchApi } from "@/lib/api";
import VideoUploadModal from "@/components/VideoUploadModal";
import R2UrlInlineButton from "@/components/R2UrlInlineButton";
import MovieFormModal, { MovieFormState } from "@/components/MovieFormModal";
import QuickCollectionModal from "@/components/QuickCollectionModal";
import { normalizeOptionalDuration } from "@/lib/tmdbFormHelpers.mjs";

type Category = { id: number; name: string };
type PageItem = { id: number; title: string };
type Movie = {
  id: number;
  title: string;
  code: string;
  description: string | null;
  genres: string | null;
  director: string | null;
  cast: string | null;
  imdb_rating: number | null;
  tmdb_id?: number | null;
  poster_url: string | null;
  trailer_url: string | null;
  release_year: number | null;
  duration_minutes?: number;
  runtime?: number | null;
  is_18_plus?: boolean;
  publish_status?: string;
  categories: Category[];
  pages: PageItem[];
  source_id?: number | null;
  source_chat_id?: number | null;
  source_topic_id?: number | null;
  source_link?: string | null;
  translations: { id: number; language: string; part_number?: number | null; telegram_file_id: string; external_stream_url?: string | null }[];
  source_type?: string;
  custom_source_name?: string | null;
  custom_source_logo?: string | null;
};

const makeEmptyForm = (): MovieFormState => ({
  title: "",
  description: "",
  genres: "",
  tmdb_id: null,
  release_year: new Date().getFullYear(),
  duration_minutes: null,
  poster_url: "",
  trailer_url: "",
  director: "",
  cast: "",
  imdb_rating: 0,
  category_ids: [],
  page_ids: [],
  source_id: "",
  is_18_plus: false,
  source_type: "uzmovi",
  custom_source_name: "",
  custom_source_logo: "",
});

function MoviesPageContent() {
  const searchParams = useSearchParams();
  const [movies, setMovies] = useState<Movie[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [pages, setPages] = useState<PageItem[]>([]);
  const [sources, setSources] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  // Form Modal
  const [formModalOpen, setFormModalOpen] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [modalInitialForm, setModalInitialForm] = useState<MovieFormState>(makeEmptyForm);

  // Video Modal
  const [videoModalOpen, setVideoModalOpen] = useState(false);
  const [videoMovieId, setVideoMovieId] = useState<number | null>(null);
  const [videoMovieTitle, setVideoMovieTitle] = useState<string>("Kino");

  // Quick Collection Modal
  const [collectionTargets, setCollectionTargets] = useState<
    { id: number; title: string; release_year?: number | null }[]
  >([]);

  // Action states
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [bulkPageId, setBulkPageId] = useState<string>("");
  const [bulkBusy, setBulkBusy] = useState(false);
  const [openingTopicId, setOpeningTopicId] = useState<number | null>(null);
  const [autoFixingId, setAutoFixingId] = useState<number | null>(null);
  const [quickPinBusyKey, setQuickPinBusyKey] = useState<string | null>(null);

  // Filters & Pagination
  const [totalMovies, setTotalMovies] = useState(0);
  const [searchQuery, setSearchQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [loadingMore, setLoadingMore] = useState(false);
  const [isSearching, setIsSearching] = useState(false);
  const [selectedStatus, setSelectedStatus] = useState("all");
  const [selectedCategory, setSelectedCategory] = useState("");
  const [selectedSource, setSelectedSource] = useState("all");

  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const PAGE_SIZE = 50;

  useEffect(() => {
    Promise.all([
      fetchApi("/categories").then((d) => setCategories(Array.isArray(d) ? d : d?.items || [])).catch(() => {}),
      fetchApi("/pages").then((d) => setPages(d?.items || (Array.isArray(d) ? d : []))).catch(() => {}),
      fetchApi("/sources").then((d) => setSources(Array.isArray(d) ? d : d?.items || [])).catch(() => {}),
    ]);
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedQuery(searchQuery.trim()), 350);
    return () => clearTimeout(timer);
  }, [searchQuery]);

  useEffect(() => {
    setIsSearching(true);
    loadMovies(true, debouncedQuery).finally(() => {
      setIsSearching(false);
      setLoading(false);
    });
  }, [debouncedQuery, selectedStatus, selectedCategory, selectedSource]);

  const buildMoviesUrl = (skip: number, query: string) => {
    const params = new URLSearchParams({
      skip: String(skip),
      limit: String(PAGE_SIZE),
      publish_status: selectedStatus,
    });
    if (query.length >= 2) params.set("search", query);
    if (selectedCategory) params.set("category_id", selectedCategory);
    if (selectedSource !== "all") params.set("source_type", selectedSource);
    return `/movies?${params.toString()}`;
  };

  const loadMovies = async (reset = true, queryOverride?: string) => {
    try {
      const query = queryOverride !== undefined ? queryOverride : debouncedQuery;
      const skip = reset ? 0 : movies.length;
      const data = await fetchApi(buildMoviesUrl(skip, query));
      const items: Movie[] = data.items || [];

      if (reset) {
        setMovies(items);
      } else {
        setMovies((prev) => {
          const existing = new Set(prev.map((m) => m.id));
          return [...prev, ...items.filter((m) => !existing.has(m.id))];
        });
      }
      if (typeof data.total === "number") setTotalMovies(data.total);
    } catch (e: any) {
      setErrorMsg(e.message || "Kinolarni yuklab bo'lmadi.");
    }
  };

  // Support direct ?edit=<id> or ?video=<id> from global quick search
  useEffect(() => {
    const editParam = searchParams.get("edit");
    const videoParam = searchParams.get("video");
    const newParam = searchParams.get("new");
    const statusParam = searchParams.get("status");
    if (statusParam === "pending" || statusParam === "published" || statusParam === "all") {
      setSelectedStatus(statusParam);
    }
    if (newParam === "1") {
      openCreateModal();
      return;
    }
    if (editParam && /^\d+$/.test(editParam)) {
      const id = parseInt(editParam, 10);
      const local = movies.find((m) => m.id === id);
      if (local) handleEdit(local);
      else fetchApi(`/movies/${id}?publish_status=all`).then(handleEdit).catch(() => {});
    } else if (videoParam && /^\d+$/.test(videoParam)) {
      const id = parseInt(videoParam, 10);
      const local = movies.find((m) => m.id === id);
      openVideoModal(id, local?.title || `Kino #${id}`);
    }
  }, [searchParams]);

  const openCreateModal = () => {
    setEditingId(null);
    setModalInitialForm(makeEmptyForm());
    setFormModalOpen(true);
  };

  const handleEdit = (m: Movie) => {
    let matchedSourceId: number | "" = "";
    if (m.source_chat_id) {
      const source = sources.find(
        (s) => s.chat_id === m.source_chat_id && s.topic_id === m.source_topic_id
      );
      if (source) matchedSourceId = source.id;
    }
    setEditingId(m.id);
    setModalInitialForm({
      title: m.title || "",
      description: m.description || "",
      genres: m.genres || "",
      tmdb_id: m.tmdb_id || null,
      release_year: m.release_year ?? new Date().getFullYear(),
      duration_minutes: normalizeOptionalDuration(m.runtime ?? m.duration_minutes),
      poster_url: m.poster_url || "",
      trailer_url: m.trailer_url || "",
      director: m.director || "",
      cast: m.cast || "",
      imdb_rating: m.imdb_rating ?? 0,
      category_ids: m.categories?.map((c) => c.id) || [],
      page_ids: m.pages?.map((p) => p.id) || [],
      source_id: matchedSourceId,
      is_18_plus: Boolean(m.is_18_plus),
      source_type: m.source_type || "uzmovi",
      custom_source_name: m.custom_source_name || "",
      custom_source_logo: m.custom_source_logo || "",
    });
    setFormModalOpen(true);
  };

  const openVideoModal = (id: number, title: string) => {
    setVideoMovieId(id);
    setVideoMovieTitle(title);
    setVideoModalOpen(true);
  };

  const handleOpenTopic = async (movie: Movie) => {
    setOpeningTopicId(movie.id);
    setErrorMsg(null);
    try {
      const selectedSource = sources.find((s) => s.id === movie.source_id);
      const openBody = selectedSource?.chat_id ? JSON.stringify({ chat_id: selectedSource.chat_id }) : undefined;
      const res = await fetchApi(`/movies/${movie.id}/open-topic`, {
        method: "POST",
        body: openBody,
      });
      setSuccessMsg(res.message || `"${movie.title}" uchun topic ochildi!`);
      loadMovies(true);
    } catch (e: any) {
      setErrorMsg("Topic ochishda xatolik: " + e.message);
    } finally {
      setOpeningTopicId(null);
    }
  };

  const handleAutoInfo = async (movie: Movie) => {
    setAutoFixingId(movie.id);
    setErrorMsg(null);
    try {
      const fixRes = await fetchApi(`/audit/autofix/movie/${movie.id}`, { method: "POST" });
      let locNote = "";
      if (!movie.poster_url || !movie.poster_url.includes("/posters/tg/")) {
        try {
          await fetchApi(`/posters/localize/movie/${movie.id}`, { method: "POST" });
          locNote = " + Poster lokalizatsiya qilindi";
        } catch {
          // best effort poster localization
        }
      }
      const fields = Array.isArray(fixRes?.fixed_fields) ? fixRes.fixed_fields.join(", ") : "";
      setSuccessMsg(
        fields
          ? `"${movie.title}" yangilandi: ${fields}${locNote}`
          : `"${movie.title}" ma'lumotlari tekshirildi${locNote}`
      );
      loadMovies(true);
    } catch (e: any) {
      setErrorMsg(`Avto-Info xatosi (${movie.title}): ${e.message}`);
    } finally {
      setAutoFixingId(null);
    }
  };

  const handleDelete = async (m: Movie) => {
    if (!confirm(`"${m.title}" o'chirilsinmi?`)) return;
    try {
      await fetchApi(`/movies/${m.id}`, { method: "DELETE" });
      setMovies((prev) => prev.filter((item) => item.id !== m.id));
      setSelectedIds((prev) => prev.filter((x) => x !== m.id));
      setSuccessMsg(`"${m.title}" o'chirildi.`);
    } catch (e: any) {
      setErrorMsg("O'chirishda xato: " + e.message);
    }
  };

  const handleDeleteTranslation = async (translationId: number) => {
    if (!confirm("Bu video (studiya) o'chirilsinmi?")) return;
    try {
      await fetchApi(`/movies/translations/${translationId}`, { method: "DELETE" });
      setSuccessMsg("Video o'chirildi.");
      loadMovies(true);
    } catch (e: any) {
      setErrorMsg("Videoni o'chirishda xato: " + e.message);
    }
  };

  const selectedMovies = useMemo(
    () => movies.filter((m) => selectedIds.includes(m.id)),
    [movies, selectedIds]
  );

  const handleBulkAutoInfo = async () => {
    if (selectedMovies.length === 0) return;
    setBulkBusy(true);
    setErrorMsg(null);
    let ok = 0;
    for (const m of selectedMovies) {
      try {
        await fetchApi(`/audit/autofix/movie/${m.id}`, { method: "POST" });
        ok += 1;
      } catch {
        // continue batch
      }
    }
    setBulkBusy(false);
    setSuccessMsg(`${ok}/${selectedMovies.length} ta kino TMDb orqali yangilandi.`);
    loadMovies(true);
  };

  const handleQuickPin = async (movie: Movie, section: "hero" | "top10") => {
    const busyKey = `${section}-${movie.id}`;
    setQuickPinBusyKey(busyKey);
    setErrorMsg(null);
    try {
      await fetchApi("/featured/quick-pin", {
        method: "POST",
        body: JSON.stringify({
          section,
          category: "all",
          media_type: "movie",
          media_id: movie.id,
          position: 1,
        }),
      });
      setSuccessMsg(
        `"${movie.title}" ${section === "hero" ? "Hero Banner" : "TOP 10"} #1 o'ringa qadaldi!`
      );
    } catch (e: any) {
      setErrorMsg(`Qadashda xato: ${e.message}`);
    } finally {
      setQuickPinBusyKey(null);
    }
  };

  const handleBulkStatus = async (status: "published" | "draft" | "pending") => {
    if (selectedIds.length === 0) return;
    setBulkBusy(true);
    setErrorMsg(null);
    try {
      const res = await fetchApi("/movies/bulk-status", {
        method: "POST",
        body: JSON.stringify({ movie_ids: selectedIds, publish_status: status }),
      });
      const label = status === "published" ? "nashr qilindi" : status === "draft" ? "qoralamaga o'tkazildi" : "kutilmoqda holatiga o'tkazildi";
      setSuccessMsg(`${res?.updated_count ?? selectedIds.length} ta kino ${label}.`);
      setSelectedIds([]);
      loadMovies(true);
    } catch (e: any) {
      setErrorMsg("Holatni yangilashda xato: " + e.message);
    } finally {
      setBulkBusy(false);
    }
  };

  const handleBulkTopics = async () => {
    const needTopic = selectedMovies.filter((m) => !m.source_topic_id);
    if (needTopic.length === 0) {
      setSuccessMsg("Tanlangan kinolarning barchasida Topic allaqachon bor.");
      return;
    }
    setBulkBusy(true);
    setErrorMsg(null);
    let ok = 0;
    for (const m of needTopic) {
      try {
        await fetchApi(`/movies/${m.id}/open-topic`, { method: "POST" });
        ok += 1;
      } catch {
        // continue batch
      }
    }
    setBulkBusy(false);
    setSuccessMsg(`${ok}/${needTopic.length} ta kinoga Telegram Topic ochildi.`);
    loadMovies(true);
  };

  const editingMovie = editingId ? movies.find((m) => m.id === editingId) : undefined;

  if (loading) {
    return <div className="p-8 text-center text-text-secondary">Yuklanmoqda...</div>;
  }

  return (
    <div className="p-4 sm:p-6 lg:p-8 max-w-7xl mx-auto pb-24 md:pb-8">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6">
        <div>
          <h1 className="text-2xl sm:text-3xl font-bold text-text-primary tracking-tight">
            Kinolar
          </h1>
          <p className="text-xs sm:text-sm text-text-secondary mt-1">
            Pop-up qo&apos;shish, Drag & Drop video, 1-klik Avto-Info va Topic boshqaruvi
          </p>
        </div>

        <button
          type="button"
          onClick={openCreateModal}
          className="inline-flex items-center justify-center gap-2 bg-primary-container hover:opacity-90 text-white font-bold text-sm px-5 py-3 rounded-xl shadow-lg shadow-primary-container/25 transition-all min-h-[44px]"
        >
          <span className="material-symbols-outlined text-lg">add_circle</span>
          <span>Yangi Kino Qo&apos;shish</span>
        </button>
      </div>

      {/* Notifications */}
      {successMsg && (
        <div className="mb-4 p-3.5 bg-emerald-500/15 border border-emerald-500/30 rounded-2xl text-xs sm:text-sm text-emerald-200 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <span className="material-symbols-outlined text-emerald-400">check_circle</span>
            <span>{successMsg}</span>
          </div>
          <button onClick={() => setSuccessMsg(null)} className="text-emerald-300 p-1">✕</button>
        </div>
      )}

      {errorMsg && (
        <div className="mb-4 p-3.5 bg-red-500/15 border border-red-500/30 rounded-2xl text-xs sm:text-sm text-red-200 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <span className="material-symbols-outlined text-red-400">error</span>
            <span>{errorMsg}</span>
          </div>
          <button onClick={() => setErrorMsg(null)} className="text-red-300 p-1">✕</button>
        </div>
      )}

      {/* Catalog Container */}
      <div className="metric-card rounded-2xl overflow-hidden shadow-xl">
        {/* Toolbar & Filters */}
        <div className="p-4 sm:p-5 border-b border-white/5 bg-[#1a0908]/80 flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <h2 className="font-display font-bold text-base sm:text-lg text-text-primary">
              Katalog
            </h2>
            <span className="text-xs bg-white/5 border border-white/10 text-text-secondary px-2.5 py-1 rounded-full font-mono">
              {totalMovies > 0 ? `${movies.length} / ${totalMovies}` : movies.length}
            </span>
            {isSearching && (
              <span className="w-3.5 h-3.5 border-2 border-primary-container border-t-transparent rounded-full animate-spin" />
            )}
          </div>

          <div className="grid grid-cols-2 sm:flex sm:flex-wrap items-center gap-2">
            <select
              value={selectedStatus}
              onChange={(e) => setSelectedStatus(e.target.value)}
              className="bg-surface-container-lowest border border-white/10 rounded-xl px-3 py-2 text-xs text-text-primary focus:border-primary-container focus:outline-none min-h-[38px]"
            >
              <option value="all">Barcha holatlar</option>
              <option value="published">Chop etilgan</option>
              <option value="pending">⚠️ Videosiz / Qoralama</option>
            </select>

            <select
              value={selectedCategory}
              onChange={(e) => setSelectedCategory(e.target.value)}
              className="bg-surface-container-lowest border border-white/10 rounded-xl px-3 py-2 text-xs text-text-primary focus:border-primary-container focus:outline-none min-h-[38px]"
            >
              <option value="">Barcha janrlar</option>
              {categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>

            <select
              value={selectedSource}
              onChange={(e) => setSelectedSource(e.target.value)}
              className="bg-surface-container-lowest border border-white/10 rounded-xl px-3 py-2 text-xs text-text-primary focus:border-primary-container focus:outline-none min-h-[38px]"
            >
              <option value="all">Barcha manbalar</option>
              <option value="uzmovi">UzMovi</option>
              <option value="asilmedia">AsilMedia</option>
              <option value="anitoob">AniToob</option>
              <option value="boshqa">Boshqa</option>
            </select>

            <div className="relative col-span-2 sm:w-64">
              <span className="material-symbols-outlined absolute left-3 top-1/2 -translate-y-1/2 text-text-secondary text-[18px]">
                search
              </span>
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Nomi, kodi yoki ID..."
                className="w-full bg-surface-container-lowest border border-white/10 rounded-xl pl-9 pr-8 py-2 text-xs sm:text-sm text-text-primary placeholder:text-text-secondary/50 focus:border-primary-container focus:outline-none min-h-[38px]"
              />
              {searchQuery && (
                <button
                  type="button"
                  onClick={() => setSearchQuery("")}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-text-secondary hover:text-white text-xs p-1"
                >
                  ✕
                </button>
              )}
            </div>
          </div>
        </div>

        {/* Bulk Action Toolbar */}
        {selectedIds.length > 0 && (
          <div className="p-3.5 bg-primary-container/15 border-b border-primary-container/30 flex flex-wrap items-center justify-between gap-2.5">
            <span className="text-xs sm:text-sm font-bold text-white">
              {selectedIds.length} ta kino tanlandi
            </span>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={bulkBusy}
                onClick={() => handleBulkStatus("published")}
                className="px-3 py-1.5 rounded-xl bg-[#E50914] hover:bg-[#B80710] text-white text-xs font-bold disabled:opacity-50"
              >
                Nashr qilish
              </button>
              <button
                type="button"
                disabled={bulkBusy}
                onClick={() => handleBulkStatus("draft")}
                className="px-3 py-1.5 rounded-xl bg-white/10 hover:bg-white/20 text-white text-xs font-semibold disabled:opacity-50"
              >
                Qoralama
              </button>
              <button
                type="button"
                disabled={bulkBusy}
                onClick={handleBulkAutoInfo}
                className="px-3 py-1.5 rounded-xl bg-white/10 hover:bg-white/20 text-white text-xs font-semibold disabled:opacity-50"
              >
                ✨ Avto-Info
              </button>
              <button
                type="button"
                disabled={bulkBusy}
                onClick={handleBulkTopics}
                className="px-3 py-1.5 rounded-xl bg-white/10 hover:bg-white/20 text-white text-xs font-semibold disabled:opacity-50"
              >
                💬 Topic ochish
              </button>
              <button
                type="button"
                disabled={bulkBusy}
                onClick={() =>
                  setCollectionTargets(
                    selectedMovies.map((m) => ({
                      id: m.id,
                      title: m.title,
                      release_year: m.release_year,
                    }))
                  )
                }
                className="px-3 py-1.5 rounded-xl bg-white/10 hover:bg-white/20 text-white text-xs font-semibold disabled:opacity-50"
              >
                📚 To&apos;plamga
              </button>
              <select
                value={bulkPageId}
                onChange={(e) => setBulkPageId(e.target.value)}
                className="bg-surface-container-lowest border border-white/20 rounded-xl px-2.5 py-1.5 text-xs text-white"
              >
                <option value="">Sahifa...</option>
                {pages.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.title}
                  </option>
                ))}
              </select>
              <button
                type="button"
                disabled={!bulkPageId || bulkBusy}
                onClick={async () => {
                  try {
                    setBulkBusy(true);
                    await fetchApi("/pages/bulk-reassign", {
                      method: "POST",
                      body: JSON.stringify({
                        movie_ids: selectedIds,
                        target_page_ids: [parseInt(bulkPageId, 10)],
                        replace: true,
                      }),
                    });
                    setSuccessMsg(`${selectedIds.length} ta kino ko'chirildi!`);
                    setSelectedIds([]);
                    setBulkPageId("");
                    loadMovies(true);
                  } catch (e: any) {
                    setErrorMsg("Ko'chirishda xatolik: " + e.message);
                  } finally {
                    setBulkBusy(false);
                  }
                }}
                className="px-3 py-1.5 rounded-xl bg-primary-container text-white text-xs font-bold disabled:opacity-40"
              >
                Ko&apos;chirish
              </button>
              <button
                type="button"
                onClick={() => setSelectedIds([])}
                className="text-xs text-text-secondary hover:text-white px-2 py-1"
              >
                Bekor
              </button>
            </div>
          </div>
        )}

        {/* Mobile Cards View (< md) */}
        <div className="md:hidden divide-y divide-white/5">
          {movies.map((m) => (
            <div key={m.id} className="p-4 space-y-3">
              <div className="flex items-start gap-3">
                <input
                  type="checkbox"
                  checked={selectedIds.includes(m.id)}
                  onChange={() =>
                    setSelectedIds((prev) =>
                      prev.includes(m.id) ? prev.filter((x) => x !== m.id) : [...prev, m.id]
                    )
                  }
                  className="mt-1 w-4 h-4 rounded border-white/20 bg-surface-container-lowest text-primary-container"
                />
                {m.poster_url ? (
                  <img
                    src={m.poster_url}
                    alt={m.title}
                    className="w-12 h-16 object-cover rounded-lg border border-white/10 shrink-0"
                  />
                ) : (
                  <div className="w-12 h-16 rounded-lg bg-surface-container-high shrink-0" />
                )}
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-bold text-primary-container">#{m.code}</span>
                    {m.imdb_rating ? (
                      <span className="text-xs font-bold text-rating-gold">★ {m.imdb_rating}</span>
                    ) : null}
                  </div>
                  <h3 className="text-sm font-bold text-text-primary truncate">{m.title}</h3>
                  <p className="text-xs text-text-secondary">
                    {m.release_year || "?"} • {m.runtime || m.duration_minutes || 0} daq •{" "}
                    {m.translations?.length ? `${m.translations.length} video` : "Video yo'q"}
                  </p>
                </div>
              </div>

              <div className="grid grid-cols-3 gap-1.5">
                <button
                  type="button"
                  onClick={() => openVideoModal(m.id, m.title)}
                  className="py-2 px-2 rounded-xl bg-primary-container/15 border border-primary-container/30 text-white text-xs font-semibold min-h-[38px]"
                >
                  Video
                </button>
                <button
                  type="button"
                  onClick={() => handleAutoInfo(m)}
                  disabled={autoFixingId === m.id}
                  className="py-2 px-2 rounded-xl bg-white/5 border border-white/10 text-text-primary text-xs font-medium min-h-[38px]"
                >
                  {autoFixingId === m.id ? "..." : "✨ Avto"}
                </button>
                <button
                  type="button"
                  onClick={() => handleEdit(m)}
                  className="py-2 px-2 rounded-xl bg-white/5 border border-white/10 text-text-primary text-xs font-medium min-h-[38px]"
                >
                  Tahrir
                </button>
                {!m.source_topic_id ? (
                  <button
                    type="button"
                    onClick={() => handleOpenTopic(m)}
                    disabled={openingTopicId === m.id}
                    className="py-2 px-2 rounded-xl bg-white/5 border border-white/10 text-text-secondary text-xs min-h-[38px]"
                  >
                    {openingTopicId === m.id ? "..." : "Topic"}
                  </button>
                ) : (
                  <a
                    href={
                      m.source_link ||
                      `https://t.me/c/${String(m.source_chat_id || "").replace("-100", "")}/${m.source_topic_id}`
                    }
                    target="_blank"
                    rel="noreferrer"
                    className="py-2 px-2 rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-emerald-300 text-xs text-center min-h-[38px]"
                  >
                    #{m.source_topic_id}
                  </a>
                )}
                <button
                  type="button"
                  onClick={() =>
                    setCollectionTargets([
                      { id: m.id, title: m.title, release_year: m.release_year },
                    ])
                  }
                  className="py-2 px-2 rounded-xl bg-white/5 border border-white/10 text-text-secondary text-xs min-h-[38px]"
                >
                  To&apos;plam
                </button>
                <button
                  type="button"
                  onClick={() => handleDelete(m)}
                  className="py-2 px-2 rounded-xl bg-red-500/10 border border-red-500/20 text-red-400 text-xs min-h-[38px]"
                >
                  O&apos;chirish
                </button>
              </div>
            </div>
          ))}
        </div>

        {/* Desktop Table View (md+) */}
        <div className="hidden md:block overflow-x-auto custom-scrollbar">
          <table className="w-full text-left border-collapse">
            <thead className="bg-surface-container-lowest border-b border-white/10">
              <tr>
                <th className="w-10 px-3 py-3.5">
                  <input
                    type="checkbox"
                    checked={movies.length > 0 && selectedIds.length === movies.length}
                    onChange={() =>
                      setSelectedIds(
                        selectedIds.length === movies.length ? [] : movies.map((m) => m.id)
                      )
                    }
                    className="rounded border-white/20 bg-surface-container-lowest text-primary-container cursor-pointer"
                  />
                </th>
                <th className="px-4 py-3.5 text-xs font-semibold text-text-secondary uppercase">Kod</th>
                <th className="px-4 py-3.5 text-xs font-semibold text-text-secondary uppercase">Sarlavha</th>
                <th className="px-4 py-3.5 text-xs font-semibold text-text-secondary uppercase">Topic</th>
                <th className="px-4 py-3.5 text-xs font-semibold text-text-secondary uppercase">Video</th>
                <th className="px-4 py-3.5 text-xs font-semibold text-text-secondary uppercase text-right">
                  Amallar
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5 text-sm">
              {movies.map((m) => (
                <tr key={m.id} className="data-table-row">
                  <td className="w-10 px-3 py-3.5">
                    <input
                      type="checkbox"
                      checked={selectedIds.includes(m.id)}
                      onChange={() =>
                        setSelectedIds((prev) =>
                          prev.includes(m.id) ? prev.filter((x) => x !== m.id) : [...prev, m.id]
                        )
                      }
                      className="rounded border-white/20 bg-surface-container-lowest text-primary-container cursor-pointer"
                    />
                  </td>
                  <td className="px-4 py-3.5 whitespace-nowrap font-bold text-primary-container font-mono">
                    #{m.code}
                  </td>
                  <td className="px-4 py-3.5 text-text-primary">
                    <div className="flex items-center gap-3 min-w-0">
                      {m.poster_url ? (
                        <img
                          src={m.poster_url}
                          alt={m.title}
                          className="w-9 h-12 object-cover rounded border border-white/10 shrink-0"
                        />
                      ) : (
                        <div className="w-9 h-12 rounded bg-surface-container-high shrink-0" />
                      )}
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="font-semibold truncate max-w-[240px]">{m.title}</span>
                          {m.tmdb_id && (
                            <span className="text-[10px] bg-white/5 text-text-secondary border border-white/10 px-1.5 rounded font-mono">
                              TMDb
                            </span>
                          )}
                        </div>
                        <div className="text-xs text-text-secondary flex items-center gap-2">
                          <span>{m.release_year || "?"}</span>
                          <span>• {m.runtime || m.duration_minutes || 0} daq</span>
                          {m.imdb_rating ? (
                            <span className="text-rating-gold">★ {m.imdb_rating}</span>
                          ) : null}
                        </div>
                      </div>
                    </div>
                  </td>
                  <td className="px-4 py-3.5 whitespace-nowrap text-xs">
                    {m.source_topic_id ? (
                      <a
                        href={
                          m.source_link ||
                          `https://t.me/c/${String(m.source_chat_id || "3847632555").replace("-100", "")}/${m.source_topic_id}`
                        }
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-emerald-400 bg-emerald-500/10 border border-emerald-500/20 px-2 py-1 rounded-lg hover:bg-emerald-500/20"
                      >
                        <span className="material-symbols-outlined text-[14px]">forum</span>
                        #{m.source_topic_id}
                      </a>
                    ) : (
                      <button
                        type="button"
                        onClick={() => handleOpenTopic(m)}
                        disabled={openingTopicId === m.id}
                        className="inline-flex items-center gap-1 text-xs text-text-primary bg-white/5 hover:bg-primary-container/20 border border-white/10 hover:border-primary-container/40 px-2.5 py-1 rounded-lg transition-colors"
                      >
                        <span className="material-symbols-outlined text-[14px]">add_comment</span>
                        {openingTopicId === m.id ? "..." : "Topic"}
                      </button>
                    )}
                  </td>
                  <td className="px-4 py-3.5">
                    {m.translations && m.translations.length > 0 ? (
                      <div className="flex flex-col gap-1 min-w-[120px]">
                        {m.translations.map((t) => (
                          <div
                            key={t.id}
                            className="flex items-center justify-between bg-surface-container-high border border-white/10 px-2 py-1 rounded-lg text-xs text-text-secondary"
                          >
                            <span>
                              ✅ {t.language}
                              {t.part_number ? ` (${t.part_number}-qism)` : ""}
                            </span>
                            <div className="flex items-center">
                              <R2UrlInlineButton
                                mediaType="movie"
                                translationId={t.id}
                                label={`${m.title} — ${t.language}`}
                                currentUrl={t.external_stream_url}
                                onSaved={() => loadMovies(true)}
                              />
                              <button
                                type="button"
                                onClick={() => handleDeleteTranslation(t.id)}
                                className="text-text-secondary hover:text-red-400 ml-2 p-0.5 transition-colors"
                                title="Videoni o'chirish"
                              >
                                ✕
                              </button>
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => openVideoModal(m.id, m.title)}
                        className="text-red-300 hover:bg-primary-container hover:text-white font-semibold text-xs bg-red-500/15 border border-red-500/30 px-2.5 py-1 rounded-lg transition-colors"
                      >
                        ⚠️ Video yuklash
                      </button>
                    )}
                  </td>
                  <td className="px-4 py-3.5 whitespace-nowrap text-right">
                    <div className="flex items-center justify-end gap-1.5">
                      <button
                        type="button"
                        onClick={() => handleQuickPin(m, "hero")}
                        disabled={quickPinBusyKey === `hero-${m.id}`}
                        className="text-xs bg-white/5 border border-white/10 hover:border-[#E50914] hover:bg-[#E50914]/15 text-text-secondary hover:text-white px-2 py-1.5 rounded-lg transition-colors"
                        title="Hero Banner #1 o'ringa qadash"
                      >
                        {quickPinBusyKey === `hero-${m.id}` ? "..." : "Hero"}
                      </button>
                      <button
                        type="button"
                        onClick={() => handleQuickPin(m, "top10")}
                        disabled={quickPinBusyKey === `top10-${m.id}`}
                        className="text-xs bg-white/5 border border-white/10 hover:border-[#E50914] hover:bg-[#E50914]/15 text-text-secondary hover:text-white px-2 py-1.5 rounded-lg transition-colors"
                        title="TOP 10 #1 o'ringa qadash"
                      >
                        {quickPinBusyKey === `top10-${m.id}` ? "..." : "TOP"}
                      </button>
                      <button
                        type="button"
                        onClick={() => handleAutoInfo(m)}
                        disabled={autoFixingId === m.id}
                        className="text-xs bg-white/5 border border-white/10 hover:border-primary-container/50 hover:text-white text-text-secondary px-2.5 py-1.5 rounded-lg transition-colors"
                        title="TMDb orqali Avto-Info + Poster"
                      >
                        {autoFixingId === m.id ? "..." : "✨ Avto"}
                      </button>
                      <button
                        type="button"
                        onClick={() => openVideoModal(m.id, m.title)}
                        className="text-xs font-bold bg-primary-container/20 text-white hover:bg-primary-container border border-primary-container/40 px-2.5 py-1.5 rounded-lg transition-colors"
                      >
                        Video
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          setCollectionTargets([
                            { id: m.id, title: m.title, release_year: m.release_year },
                          ])
                        }
                        className="text-xs bg-white/5 border border-white/10 hover:bg-white/15 text-text-secondary hover:text-white px-2.5 py-1.5 rounded-lg transition-colors"
                        title="To'plamga qo'shish"
                      >
                        To&apos;plam
                      </button>
                      <button
                        type="button"
                        onClick={() => handleEdit(m)}
                        className="text-xs bg-white/5 border border-white/10 hover:bg-white/15 text-text-primary px-2.5 py-1.5 rounded-lg transition-colors"
                      >
                        Tahrir
                      </button>
                      <button
                        type="button"
                        onClick={() => handleDelete(m)}
                        className="text-xs bg-red-500/10 border border-red-500/20 hover:bg-red-500/20 text-red-400 px-2.5 py-1.5 rounded-lg transition-colors"
                      >
                        O&apos;chirish
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {movies.length === 0 && (
          <div className="p-8 text-center text-sm text-text-secondary">
            {searchQuery ? `"${searchQuery}" bo'yicha kino topilmadi` : "Hech qanday kino topilmadi"}
          </div>
        )}

        {/* Load More */}
        {movies.length < totalMovies && (
          <div className="p-4 border-t border-white/5 flex flex-col items-center gap-2 bg-surface-container-lowest/50">
            <button
              type="button"
              onClick={async () => {
                setLoadingMore(true);
                await loadMovies(false, debouncedQuery);
                setLoadingMore(false);
              }}
              disabled={loadingMore}
              className="px-6 py-2.5 rounded-xl bg-white/10 hover:bg-white/15 border border-white/15 text-xs sm:text-sm font-semibold text-white min-h-[42px]"
            >
              {loadingMore ? "Yuklanmoqda..." : "Yana yuklash"}
            </button>
            <span className="text-xs text-text-secondary">
              {movies.length} / {totalMovies}
            </span>
          </div>
        )}
      </div>

      {/* Mobile Floating Add Button */}
      <button
        type="button"
        onClick={openCreateModal}
        className="md:hidden fixed bottom-5 right-5 z-30 w-14 h-14 rounded-full bg-primary-container text-white shadow-xl shadow-primary-container/40 flex items-center justify-center active:scale-95 transition-transform"
        aria-label="Yangi kino qo'shish"
      >
        <span className="material-symbols-outlined text-2xl">add</span>
      </button>

      {/* Modals */}
      <MovieFormModal
        isOpen={formModalOpen}
        onClose={() => setFormModalOpen(false)}
        editingId={editingId}
        initialState={modalInitialForm}
        categories={categories}
        pages={pages}
        sources={sources}
        existingTopicId={editingMovie?.source_topic_id}
        onSaved={(saved, isNew, topicNotice) => {
          setSuccessMsg(
            isNew
              ? `"${saved.title}" saqlandi (#${saved.code}). ${topicNotice || ""}`
              : `"${saved.title}" yangilandi!`
          );
          loadMovies(true);
        }}
        onOpenVideo={(id, title) => openVideoModal(id, title)}
      />

      <VideoUploadModal
        isOpen={videoModalOpen}
        onClose={() => {
          setVideoModalOpen(false);
          setVideoMovieId(null);
        }}
        entityName={videoMovieTitle}
        entityId={videoMovieId}
        uploadEndpoint={`/movies/${videoMovieId}/upload-video`}
        linkEndpoint={`/movies/${videoMovieId}/link-video`}
        onSuccess={() => loadMovies(true)}
        supportsParts
      />

      <QuickCollectionModal
        isOpen={collectionTargets.length > 0}
        onClose={() => setCollectionTargets([])}
        mediaType="movie"
        targets={collectionTargets}
        onSuccess={(msg) => {
          setSuccessMsg(msg);
          setSelectedIds([]);
        }}
      />
    </div>
  );
}

export default function MoviesPage() {
  return (
    <Suspense fallback={<div className="p-8 text-center text-text-secondary">Yuklanmoqda...</div>}>
      <MoviesPageContent />
    </Suspense>
  );
}
