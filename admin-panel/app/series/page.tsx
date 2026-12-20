"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { fetchApi } from "@/lib/api";
import SeriesFormModal, { SeriesFormState } from "@/components/SeriesFormModal";
import QuickCollectionModal from "@/components/QuickCollectionModal";

type Category = { id: number; name: string };
type PageItem = { id: number; title: string };
type Source = { id: number; name: string; chat_id: number; topic_id: number | null; type: string };
type Series = {
  id: number;
  title: string;
  description: string | null;
  poster_url: string | null;
  trailer_url: string | null;
  imdb_rating: number | null;
  tmdb_id?: number | null;
  release_year: number | null;
  director: string | null;
  cast: string | null;
  categories: Category[];
  pages: PageItem[];
  source_id: number | null;
  source: Source | null;
  status: string;
  is_18_plus?: boolean;
  source_type?: string;
  custom_source_name?: string | null;
  custom_source_logo?: string | null;
};

const makeEmptySeriesForm = (): SeriesFormState => ({
  title: "",
  description: "",
  poster_url: "",
  trailer_url: "",
  imdb_rating: 0,
  tmdb_id: null,
  release_year: new Date().getFullYear(),
  director: "",
  cast: "",
  category_ids: [],
  page_ids: [],
  source_id: "",
  status: "ongoing",
  is_18_plus: false,
  source_type: "uzmovi",
  custom_source_name: "",
  custom_source_logo: "",
});

function SeriesListPageContent() {
  const router = useRouter();
  const searchParams = useSearchParams();

  const [seriesList, setSeriesList] = useState<Series[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [pages, setPages] = useState<PageItem[]>([]);
  const [sources, setSources] = useState<Source[]>([]);
  const [loading, setLoading] = useState(true);

  // Modal state
  const [formModalOpen, setFormModalOpen] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [modalInitialForm, setModalInitialForm] = useState<SeriesFormState>(makeEmptySeriesForm);
  const [collectionTargets, setCollectionTargets] = useState<
    { id: number; title: string; release_year?: number | null }[]
  >([]);

  // Bulk & Action states
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [bulkPageId, setBulkPageId] = useState("");
  const [bulkBusy, setBulkBusy] = useState(false);
  const [openingTopicId, setOpeningTopicId] = useState<number | null>(null);
  const [autoFixingId, setAutoFixingId] = useState<number | null>(null);

  // Filters
  const [totalSeries, setTotalSeries] = useState(0);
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
    const t = setTimeout(() => setDebouncedQuery(searchQuery.trim()), 350);
    return () => clearTimeout(t);
  }, [searchQuery]);

  useEffect(() => {
    setIsSearching(true);
    loadSeries(true, debouncedQuery).finally(() => {
      setIsSearching(false);
      setLoading(false);
    });
  }, [debouncedQuery, selectedStatus, selectedCategory, selectedSource]);

  const loadSeries = async (reset = true, queryOverride?: string) => {
    try {
      const query = queryOverride !== undefined ? queryOverride : debouncedQuery;
      const skip = reset ? 0 : seriesList.length;
      const statusParam = `&publish_status=${selectedStatus}`;
      const catParam = selectedCategory ? `&category_id=${selectedCategory}` : "";
      const url =
        query.length >= 2
          ? `/series/search?q=${encodeURIComponent(query)}&skip=${skip}&limit=${PAGE_SIZE}${statusParam}${catParam}`
          : `/series?skip=${skip}&limit=${PAGE_SIZE}${statusParam}${catParam}`;

      const data = await fetchApi(url);
      let items: Series[] = data.items || [];
      if (selectedSource !== "all") {
        items = items.filter((s) => s.source_type === selectedSource);
      }

      if (reset) setSeriesList(items);
      else {
        setSeriesList((prev) => {
          const ids = new Set(prev.map((s) => s.id));
          return [...prev, ...items.filter((s) => !ids.has(s.id))];
        });
      }
      if (typeof data.total === "number") setTotalSeries(data.total);
    } catch (e: any) {
      setErrorMsg(e.message || "Seriallarni yuklab bo'lmadi");
    }
  };

  useEffect(() => {
    const editParam = searchParams.get("edit");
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
      const local = seriesList.find((s) => s.id === id);
      if (local) handleEdit(local);
      else fetchApi(`/series/${id}?publish_status=all`).then(handleEdit).catch(() => {});
    }
  }, [searchParams]);

  const openCreateModal = () => {
    setEditingId(null);
    setModalInitialForm(makeEmptySeriesForm());
    setFormModalOpen(true);
  };

  const handleEdit = (s: Series) => {
    setEditingId(s.id);
    setModalInitialForm({
      title: s.title || "",
      description: s.description || "",
      poster_url: s.poster_url || "",
      trailer_url: s.trailer_url || "",
      imdb_rating: s.imdb_rating ?? 0,
      tmdb_id: s.tmdb_id || null,
      release_year: s.release_year ?? new Date().getFullYear(),
      director: s.director || "",
      cast: s.cast || "",
      category_ids: s.categories?.map((c) => c.id) || [],
      page_ids: s.pages?.map((p) => p.id) || [],
      source_id: s.source_id || "",
      status: s.status || "ongoing",
      is_18_plus: Boolean(s.is_18_plus),
      source_type: s.source_type || "uzmovi",
      custom_source_name: s.custom_source_name || "",
      custom_source_logo: s.custom_source_logo || "",
    });
    setFormModalOpen(true);
  };

  const handleOpenTopic = async (s: Series) => {
    setOpeningTopicId(s.id);
    setErrorMsg(null);
    try {
      const openBody = s.source?.chat_id ? JSON.stringify({ chat_id: s.source.chat_id }) : undefined;
      const res = await fetchApi(`/series/${s.id}/open-topic`, { method: "POST", body: openBody });
      setSuccessMsg(res.message || `"${s.title}" uchun topic ochildi!`);
      loadSeries(true);
    } catch (e: any) {
      setErrorMsg("Topic ochishda xatolik: " + e.message);
    } finally {
      setOpeningTopicId(null);
    }
  };

  const handleAutoInfo = async (s: Series) => {
    setAutoFixingId(s.id);
    setErrorMsg(null);
    try {
      const fixRes = await fetchApi(`/audit/autofix/series/${s.id}`, { method: "POST" });
      if (!s.poster_url || !s.poster_url.includes("/posters/tg/")) {
        try {
          await fetchApi(`/posters/localize/series/${s.id}`, { method: "POST" });
        } catch {
          // best-effort
        }
      }
      const fields = Array.isArray(fixRes?.fixed_fields) ? fixRes.fixed_fields.join(", ") : "";
      setSuccessMsg(
        fields ? `"${s.title}" yangilandi: ${fields}` : `"${s.title}" tekshirildi`
      );
      loadSeries(true);
    } catch (e: any) {
      setErrorMsg(`Avto-Info xatosi (${s.title}): ${e.message}`);
    } finally {
      setAutoFixingId(null);
    }
  };

  const handleDelete = async (s: Series) => {
    if (!confirm(`"${s.title}" o'chirilsinmi? (Barcha fasl va qismlar ham o'chadi!)`)) return;
    try {
      await fetchApi(`/series/${s.id}`, { method: "DELETE" });
      setSeriesList((prev) => prev.filter((item) => item.id !== s.id));
      setSelectedIds((prev) => prev.filter((x) => x !== s.id));
      setSuccessMsg(`"${s.title}" o'chirildi.`);
    } catch (e: any) {
      setErrorMsg("O'chirishda xato: " + e.message);
    }
  };

  const selectedSeries = useMemo(
    () => seriesList.filter((s) => selectedIds.includes(s.id)),
    [seriesList, selectedIds]
  );

  if (loading) {
    return <div className="p-8 text-center text-text-secondary">Yuklanmoqda...</div>;
  }

  return (
    <div className="p-4 sm:p-6 lg:p-8 max-w-7xl mx-auto pb-24 md:pb-8">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6">
        <div>
          <h1 className="text-2xl sm:text-3xl font-bold text-text-primary tracking-tight">
            Seriallar
          </h1>
          <p className="text-xs sm:text-sm text-text-secondary mt-1">
            Pop-up qo&apos;shish, 1-klik Avto-Info, Topic va Xronologiyaga biriktirish
          </p>
        </div>
        <button
          type="button"
          onClick={openCreateModal}
          className="inline-flex items-center justify-center gap-2 bg-primary-container hover:opacity-90 text-white font-bold text-sm px-5 py-3 rounded-xl shadow-lg shadow-primary-container/25 min-h-[44px]"
        >
          <span className="material-symbols-outlined text-lg">add_circle</span>
          <span>Yangi Serial Qo&apos;shish</span>
        </button>
      </div>

      {successMsg && (
        <div className="mb-4 p-3.5 bg-emerald-500/15 border border-emerald-500/30 rounded-2xl text-xs sm:text-sm text-emerald-200 flex items-center justify-between gap-2">
          <span>{successMsg}</span>
          <button onClick={() => setSuccessMsg(null)} className="p-1">✕</button>
        </div>
      )}

      {errorMsg && (
        <div className="mb-4 p-3.5 bg-red-500/15 border border-red-500/30 rounded-2xl text-xs sm:text-sm text-red-200 flex items-center justify-between gap-2">
          <span>{errorMsg}</span>
          <button onClick={() => setErrorMsg(null)} className="p-1">✕</button>
        </div>
      )}

      {/* Filter Bar */}
      <div className="metric-card p-4 rounded-2xl mb-6 space-y-3">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <span className="font-bold text-white text-sm sm:text-base">Seriallar katalogi</span>
            <span className="text-xs bg-white/5 border border-white/10 text-text-secondary px-2.5 py-0.5 rounded-full font-mono">
              {totalSeries > 0 ? `${seriesList.length} / ${totalSeries}` : seriesList.length}
            </span>
            {isSearching && (
              <span className="w-3.5 h-3.5 border-2 border-primary-container border-t-transparent rounded-full animate-spin" />
            )}
          </div>

          <div className="grid grid-cols-2 sm:flex sm:flex-wrap items-center gap-2">
            <select
              value={selectedStatus}
              onChange={(e) => setSelectedStatus(e.target.value)}
              className="bg-surface-container-lowest border border-white/10 rounded-xl px-3 py-2 text-xs text-text-primary min-h-[38px]"
            >
              <option value="all">Barcha holatlar</option>
              <option value="published">Chop etilgan</option>
              <option value="pending">Qoralama</option>
            </select>
            <select
              value={selectedCategory}
              onChange={(e) => setSelectedCategory(e.target.value)}
              className="bg-surface-container-lowest border border-white/10 rounded-xl px-3 py-2 text-xs text-text-primary min-h-[38px]"
            >
              <option value="">Barcha kategoriyalar</option>
              {categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
            <select
              value={selectedSource}
              onChange={(e) => setSelectedSource(e.target.value)}
              className="bg-surface-container-lowest border border-white/10 rounded-xl px-3 py-2 text-xs text-text-primary min-h-[38px]"
            >
              <option value="all">Barcha manbalar</option>
              <option value="uzmovi">UzMovi</option>
              <option value="asilmedia">AsilMedia</option>
              <option value="anitoob">AniToob</option>
              <option value="animeelar">Animeelar</option>
              <option value="kinochilar">Kinochilar</option>
            </select>
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Serial nomi yoki ID..."
              className="col-span-2 sm:w-60 bg-surface-container-lowest border border-white/10 rounded-xl px-3 py-2 text-xs sm:text-sm text-white min-h-[38px]"
            />
          </div>
        </div>

        {selectedIds.length > 0 && (
          <div className="pt-3 border-t border-white/10 flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-bold text-white">{selectedIds.length} ta serial tanlandi</span>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={bulkBusy}
                onClick={async () => {
                  setBulkBusy(true);
                  let ok = 0;
                  for (const s of selectedSeries) {
                    try {
                      await fetchApi(`/audit/autofix/series/${s.id}`, { method: "POST" });
                      ok += 1;
                    } catch {
                      // continue
                    }
                  }
                  setBulkBusy(false);
                  setSuccessMsg(`${ok}/${selectedSeries.length} ta serial yangilandi.`);
                  loadSeries(true);
                }}
                className="px-3 py-1.5 rounded-xl bg-white/10 text-white text-xs font-semibold"
              >
                ✨ Avto-Info
              </button>
              <button
                type="button"
                disabled={bulkBusy}
                onClick={() =>
                  setCollectionTargets(
                    selectedSeries.map((s) => ({
                      id: s.id,
                      title: s.title,
                      release_year: s.release_year,
                    }))
                  )
                }
                className="px-3 py-1.5 rounded-xl bg-white/10 text-white text-xs font-semibold"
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
                  setBulkBusy(true);
                  try {
                    await fetchApi("/pages/bulk-reassign", {
                      method: "POST",
                      body: JSON.stringify({
                        series_ids: selectedIds,
                        target_page_ids: [parseInt(bulkPageId, 10)],
                        replace: true,
                      }),
                    });
                    setSuccessMsg(`${selectedIds.length} ta serial ko'chirildi.`);
                    setSelectedIds([]);
                    loadSeries(true);
                  } catch (e: any) {
                    setErrorMsg(e.message);
                  } finally {
                    setBulkBusy(false);
                  }
                }}
                className="px-3 py-1.5 rounded-xl bg-primary-container text-white text-xs font-bold disabled:opacity-40"
              >
                Ko&apos;chirish
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Responsive Cards Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4 sm:gap-5">
        {seriesList.map((s) => (
          <div
            key={s.id}
            className="metric-card rounded-2xl overflow-hidden flex flex-col border border-white/5 hover:border-primary-container/40 transition-colors"
          >
            <div className="flex gap-3 p-4">
              <div className="relative shrink-0">
                <input
                  type="checkbox"
                  checked={selectedIds.includes(s.id)}
                  onChange={() =>
                    setSelectedIds((prev) =>
                      prev.includes(s.id) ? prev.filter((x) => x !== s.id) : [...prev, s.id]
                    )
                  }
                  className="absolute top-1.5 left-1.5 z-10 w-4 h-4 rounded border-white/30 bg-black/70 text-primary-container"
                />
                {s.poster_url ? (
                  <img
                    src={s.poster_url}
                    alt={s.title}
                    className="w-20 h-28 object-cover rounded-xl border border-white/10"
                  />
                ) : (
                  <div className="w-20 h-28 rounded-xl bg-surface-container-high border border-white/10" />
                )}
              </div>

              <div className="min-w-0 flex-1 flex flex-col justify-between">
                <div>
                  <div className="flex items-center justify-between gap-1.5">
                    <span className="text-[11px] font-mono text-primary-container font-bold">
                      s_{s.id}
                    </span>
                    {s.imdb_rating ? (
                      <span className="text-xs font-bold text-rating-gold">★ {s.imdb_rating}</span>
                    ) : null}
                  </div>
                  <h3 className="text-sm sm:text-base font-bold text-white line-clamp-2 mt-0.5">
                    {s.title}
                  </h3>
                  <div className="text-[11px] text-text-secondary mt-1 flex flex-wrap items-center gap-1.5">
                    <span>{s.release_year || "?"}</span>
                    <span>• {s.status === "completed" ? "Tugallangan" : "Davom etmoqda"}</span>
                    {s.source_type && (
                      <span className="px-1.5 py-0.5 rounded bg-white/5 border border-white/10 uppercase text-[10px]">
                        {s.source_type}
                      </span>
                    )}
                  </div>
                </div>

                {s.source?.topic_id ? (
                  <a
                    href={`https://t.me/c/${String(s.source.chat_id || "3847632555").replace("-100", "")}/${s.source.topic_id}`}
                    target="_blank"
                    rel="noreferrer"
                    className="mt-2 inline-flex items-center gap-1 text-[11px] text-emerald-400 bg-emerald-500/10 border border-emerald-500/20 px-2 py-0.5 rounded-lg w-fit"
                  >
                    <span className="material-symbols-outlined text-[13px]">forum</span>
                    Topic #{s.source.topic_id}
                  </a>
                ) : (
                  <button
                    type="button"
                    onClick={() => handleOpenTopic(s)}
                    disabled={openingTopicId === s.id}
                    className="mt-2 inline-flex items-center gap-1 text-[11px] text-white bg-white/5 hover:bg-primary-container/20 border border-white/10 px-2 py-0.5 rounded-lg w-fit"
                  >
                    {openingTopicId === s.id ? "..." : "💬 Topic ochish"}
                  </button>
                )}
              </div>
            </div>

            <div className="mt-auto px-4 pb-4 pt-2 border-t border-white/5 grid grid-cols-4 gap-1.5">
              <Link
                href={`/series/${s.id}`}
                className="col-span-2 bg-primary-container text-white text-center py-2 rounded-xl text-xs font-bold hover:opacity-90 flex items-center justify-center gap-1 min-h-[38px]"
              >
                <span className="material-symbols-outlined text-sm">layers</span>
                Fasllar
              </Link>
              <button
                type="button"
                onClick={() => handleAutoInfo(s)}
                disabled={autoFixingId === s.id}
                className="bg-white/5 border border-white/10 hover:bg-white/15 text-white text-xs rounded-xl min-h-[38px]"
                title="Avto-Info (TMDb + Poster)"
              >
                {autoFixingId === s.id ? "..." : "✨"}
              </button>
              <button
                type="button"
                onClick={() => handleEdit(s)}
                className="bg-white/5 border border-white/10 hover:bg-white/15 text-white text-xs rounded-xl min-h-[38px]"
                title="Tahrirlash"
              >
                ✏️
              </button>
              <button
                type="button"
                onClick={() =>
                  setCollectionTargets([
                    { id: s.id, title: s.title, release_year: s.release_year },
                  ])
                }
                className="col-span-2 bg-white/5 border border-white/10 hover:bg-white/15 text-text-secondary hover:text-white text-xs rounded-xl py-1.5 min-h-[36px]"
              >
                📚 To&apos;plamga
              </button>
              <button
                type="button"
                onClick={() => handleDelete(s)}
                className="col-span-2 bg-red-500/10 border border-red-500/20 hover:bg-red-500/20 text-red-400 text-xs rounded-xl py-1.5 min-h-[36px]"
              >
                O&apos;chirish
              </button>
            </div>
          </div>
        ))}
      </div>

      {seriesList.length < totalSeries && (
        <div className="mt-8 flex flex-col items-center gap-2">
          <button
            type="button"
            disabled={loadingMore}
            onClick={async () => {
              setLoadingMore(true);
              await loadSeries(false, debouncedQuery);
              setLoadingMore(false);
            }}
            className="px-6 py-2.5 rounded-xl bg-white/10 hover:bg-white/15 border border-white/15 text-xs sm:text-sm font-semibold text-white min-h-[42px]"
          >
            {loadingMore ? "Yuklanmoqda..." : "Yana yuklash"}
          </button>
          <span className="text-xs text-text-secondary">
            {seriesList.length} / {totalSeries}
          </span>
        </div>
      )}

      {seriesList.length === 0 && (
        <div className="p-8 text-center text-sm text-text-secondary metric-card rounded-2xl">
          Hech qanday serial topilmadi
        </div>
      )}

      <button
        type="button"
        onClick={openCreateModal}
        className="md:hidden fixed bottom-5 right-5 z-30 w-14 h-14 rounded-full bg-primary-container text-white shadow-xl shadow-primary-container/40 flex items-center justify-center"
        aria-label="Yangi serial qo'shish"
      >
        <span className="material-symbols-outlined text-2xl">add</span>
      </button>

      <SeriesFormModal
        isOpen={formModalOpen}
        onClose={() => setFormModalOpen(false)}
        editingId={editingId}
        initialState={modalInitialForm}
        categories={categories}
        pages={pages}
        sources={sources}
        onSaved={(saved, isNew, topicMsg) => {
          setSuccessMsg(
            isNew
              ? `"${saved.title}" yaratildi (s_${saved.id}). ${topicMsg || ""}`
              : `"${saved.title}" yangilandi!`
          );
          loadSeries(true);
        }}
        onGoToSeasons={(id) => router.push(`/series/${id}`)}
      />

      <QuickCollectionModal
        isOpen={collectionTargets.length > 0}
        onClose={() => setCollectionTargets([])}
        mediaType="series"
        targets={collectionTargets}
        onSuccess={(msg) => {
          setSuccessMsg(msg);
          setSelectedIds([]);
        }}
      />
    </div>
  );
}

export default function SeriesListPage() {
  return (
    <Suspense fallback={<div className="p-8 text-center text-text-secondary">Yuklanmoqda...</div>}>
      <SeriesListPageContent />
    </Suspense>
  );
}
