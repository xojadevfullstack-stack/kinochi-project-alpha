"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import DraggableModal from "@/components/DraggableModal";
import R2UrlInlineButton from "@/components/R2UrlInlineButton";
import VideoUploadModal from "@/components/VideoUploadModal";
import { fetchApi } from "@/lib/api";
import { buildBatchEpisodeNumbers } from "@/lib/operatorHelpers.mjs";

type Episode = {
  id: number;
  season_id: number;
  episode_number: number;
  title: string | null;
  duration: number | null;
  code: string;
  display_code: string;
  translations: { id: number; language: string; telegram_file_id: string; external_stream_url?: string | null }[];
  created_at: string;
};

type Season = {
  id: number;
  season_number: number;
  title: string | null;
  series_id: number;
};

type Series = {
  id: number;
  title: string;
};

export default function EpisodesListPage() {
  const params = useParams();
  const router = useRouter();
  const seriesId = params.seriesId as string;
  const seasonId = params.seasonId as string;

  const [series, setSeries] = useState<Series | null>(null);
  const [season, setSeason] = useState<Season | null>(null);
  const [episodes, setEpisodes] = useState<Episode[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Single Episode Modal
  const [formOpen, setFormOpen] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [form, setForm] = useState({
    season_id: parseInt(seasonId, 10),
    episode_number: 1,
    title: "",
    duration: "",
  });

  // Batch Generator Modal
  const [batchOpen, setBatchOpen] = useState(false);
  const [batchStart, setBatchStart] = useState(1);
  const [batchEnd, setBatchEnd] = useState(12);
  const [batchDuration, setBatchDuration] = useState("45");
  const [batchBusy, setBatchBusy] = useState(false);

  // Video Modal & Translation inline edit
  const [videoModalOpen, setVideoModalOpen] = useState(false);
  const [videoEpisodeId, setVideoEpisodeId] = useState<number | null>(null);
  const [videoEpisodeLabel, setVideoEpisodeLabel] = useState("Qism");
  const [editingTranslationId, setEditingTranslationId] = useState<number | null>(null);
  const [editingLanguage, setEditingLanguage] = useState<string>("");

  // Delete Confirm Modal
  const [confirmTarget, setConfirmTarget] = useState<{
    kind: "episode" | "translation";
    id: number;
    label: string;
  } | null>(null);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    if (seriesId && seasonId) {
      loadData();
    }
  }, [seriesId, seasonId]);

  const loadData = async () => {
    try {
      const [seriesData, seasonData, episodesData] = await Promise.all([
        fetchApi(`/series/${seriesId}?publish_status=all`),
        fetchApi(`/series/seasons/${seasonId}`),
        fetchApi(`/series/seasons/${seasonId}/episodes?publish_status=all`),
      ]);
      setSeries(seriesData);
      setSeason(seasonData);
      const eps: Episode[] = episodesData || [];
      setEpisodes(eps);
      const nextNum = eps.length > 0 ? Math.max(...eps.map((e) => e.episode_number)) + 1 : 1;
      setBatchStart(nextNum);
      setBatchEnd(nextNum + 11);
    } catch (e: any) {
      setErrorMsg("Yuklashda xato: " + e.message);
      if (e.message?.includes("not found")) {
        router.push(`/series/${seriesId}`);
      }
    } finally {
      setLoading(false);
    }
  };

  const openCreateEpisode = () => {
    const nextNum = episodes.length > 0 ? Math.max(...episodes.map((e) => e.episode_number)) + 1 : 1;
    setEditingId(null);
    setForm({ season_id: parseInt(seasonId, 10), episode_number: nextNum, title: "", duration: "" });
    setFormOpen(true);
  };

  const openEditEpisode = (ep: Episode) => {
    setEditingId(ep.id);
    setForm({
      season_id: ep.season_id,
      episode_number: ep.episode_number,
      title: ep.title || "",
      duration: ep.duration ? ep.duration.toString() : "",
    });
    setFormOpen(true);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (saving) return;
    setSaving(true);
    setErrorMsg(null);
    try {
      if (editingId) {
        await fetchApi(`/series/episodes/${editingId}`, {
          method: "PUT",
          body: JSON.stringify({
            episode_number: form.episode_number,
            title: form.title || null,
            duration: form.duration ? parseInt(form.duration, 10) : null,
          }),
        });
        setSuccessMsg(`${form.episode_number}-qism yangilandi.`);
      } else {
        await fetchApi(`/series/seasons/${seasonId}/episodes`, {
          method: "POST",
          body: JSON.stringify({
            season_id: parseInt(seasonId, 10),
            episode_number: form.episode_number,
            title: form.title || null,
            duration: form.duration ? parseInt(form.duration, 10) : null,
          }),
        });
        setSuccessMsg(`${form.episode_number}-qism yaratildi.`);
      }
      setFormOpen(false);
      loadData();
    } catch (e: any) {
      setErrorMsg("Saqlashda xato: " + e.message);
    } finally {
      setSaving(false);
    }
  };

  const handleBatchGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (batchBusy) return;
    setBatchBusy(true);
    setErrorMsg(null);
    try {
      const res = await fetchApi(`/series/seasons/${seasonId}/episodes/batch`, {
        method: "POST",
        body: JSON.stringify({
          start_number: batchStart,
          end_number: batchEnd,
          default_duration: batchDuration ? parseInt(batchDuration, 10) : null,
        }),
      });
      setBatchOpen(false);
      setSuccessMsg(
        `${res.created_count} ta qism ochildi${res.skipped_count ? ` (${res.skipped_count} ta mavjud edi)` : ""}.`
      );
      loadData();
    } catch (e: any) {
      setErrorMsg("Tezkor yaratishda xato: " + e.message);
    } finally {
      setBatchBusy(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!confirmTarget || deleting) return;
    setDeleting(true);
    try {
      if (confirmTarget.kind === "episode") {
        await fetchApi(`/series/episodes/${confirmTarget.id}`, { method: "DELETE" });
      } else {
        await fetchApi(`/series/episodes/translations/${confirmTarget.id}`, { method: "DELETE" });
      }
      setSuccessMsg(`${confirmTarget.label} o'chirildi.`);
      setConfirmTarget(null);
      loadData();
    } catch (e: any) {
      setErrorMsg("O'chirishda xato: " + e.message);
    } finally {
      setDeleting(false);
    }
  };

  const handleEditTranslationSubmit = async (translationId: number) => {
    if (!editingLanguage.trim()) return;
    try {
      await fetchApi(`/series/episodes/translations/${translationId}`, {
        method: "PUT",
        body: JSON.stringify({ language: editingLanguage.trim() }),
      });
      setEditingTranslationId(null);
      loadData();
    } catch (e: any) {
      setErrorMsg("Xato: " + e.message);
    }
  };

  const previewNums = buildBatchEpisodeNumbers(
    batchStart,
    batchEnd,
    episodes.map((e) => e.episode_number)
  );

  if (loading) return <div className="p-8 text-center text-text-secondary">Yuklanmoqda...</div>;

  return (
    <div className="p-4 sm:p-6 lg:p-8 max-w-7xl mx-auto pb-20 md:pb-8 space-y-5">
      <nav className="flex text-xs sm:text-sm text-text-secondary" aria-label="Breadcrumb">
        <ol className="inline-flex items-center space-x-1 sm:space-x-2">
          <li>
            <Link href="/series" className="hover:text-white transition flex items-center gap-1">
              <span className="material-symbols-outlined text-base">arrow_back</span>
              Seriallar
            </Link>
          </li>
          <li>
            <span className="mx-1 text-white/30">/</span>
            <Link href={`/series/${seriesId}`} className="hover:text-white transition truncate max-w-[160px]">
              {series?.title}
            </Link>
          </li>
          <li>
            <span className="mx-1 text-white/30">/</span>
            <span className="text-text-primary font-medium">{season?.season_number}-mavsum</span>
          </li>
        </ol>
      </nav>

      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl sm:text-3xl font-bold text-text-primary tracking-tight">
            {series?.title} ({season?.season_number}-mavsum)
          </h1>
          <p className="text-xs sm:text-sm text-text-secondary mt-1">
            {episodes.length} ta qism • 1 klikda ko&apos;p qism oching va video biriktiring
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setBatchOpen(true)}
            className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-white/5 hover:bg-white/10 border border-white/15 text-white text-xs sm:text-sm font-bold min-h-[44px]"
          >
            <span>⚡ 1..N Tezkor qismlar</span>
          </button>
          <button
            type="button"
            onClick={openCreateEpisode}
            className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-primary-container hover:opacity-90 text-white text-xs sm:text-sm font-bold min-h-[44px]"
          >
            <span className="material-symbols-outlined text-lg">add</span>
            <span>Yangi qism</span>
          </button>
        </div>
      </div>

      {successMsg && (
        <div className="p-3.5 bg-emerald-500/15 border border-emerald-500/30 rounded-2xl text-xs sm:text-sm text-emerald-200 flex items-center justify-between">
          <span>{successMsg}</span>
          <button type="button" onClick={() => setSuccessMsg(null)} className="p-1">✕</button>
        </div>
      )}
      {errorMsg && (
        <div className="p-3.5 bg-red-500/15 border border-red-500/30 rounded-2xl text-xs sm:text-sm text-red-200 flex items-center justify-between">
          <span>{errorMsg}</span>
          <button type="button" onClick={() => setErrorMsg(null)} className="p-1">✕</button>
        </div>
      )}

      {/* Episodes List */}
      <div className="metric-card rounded-2xl overflow-hidden shadow-xl">
        <div className="p-4 sm:p-5 border-b border-white/5 bg-[#1a0908]/80 flex items-center justify-between">
          <h3 className="font-display font-bold text-base sm:text-lg text-text-primary">
            Qismlar ro&apos;yxati ({episodes.length})
          </h3>
        </div>

        {episodes.length === 0 ? (
          <div className="p-8 sm:p-12 text-center space-y-3 text-text-secondary text-sm">
            <div>Hali hech qanday qism qo&apos;shilmagan.</div>
            <button
              type="button"
              onClick={() => setBatchOpen(true)}
              className="px-4 py-2 rounded-xl bg-primary-container text-white text-xs font-bold"
            >
              ⚡ Masalan 1..12 qismlarni 1 klikda ochish
            </button>
          </div>
        ) : (
          <>
            {/* Mobile Cards (< md) */}
            <div className="md:hidden divide-y divide-white/5">
              {episodes.map((ep) => (
                <div key={ep.id} className="p-4 space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <div>
                      <div className="font-bold text-primary-container text-base">
                        {ep.episode_number}-qism {ep.title ? `• ${ep.title}` : ""}
                      </div>
                      <div className="text-[11px] font-mono text-text-secondary">
                        #{ep.code} • {ep.display_code} {ep.duration ? `• ${ep.duration} daq` : ""}
                      </div>
                    </div>
                    <span
                      className={`text-[11px] font-bold px-2 py-1 rounded-lg ${
                        ep.translations?.length > 0
                          ? "bg-emerald-500/15 text-emerald-300"
                          : "bg-red-500/15 text-red-300"
                      }`}
                    >
                      {ep.translations?.length > 0 ? `✅ ${ep.translations.length} video` : "⚠️ Video yo'q"}
                    </span>
                  </div>
                  <div className="grid grid-cols-3 gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        setVideoEpisodeId(ep.id);
                        setVideoEpisodeLabel(`${ep.episode_number}-qism`);
                        setVideoModalOpen(true);
                      }}
                      className="py-2 px-2 rounded-xl bg-primary-container text-white text-xs font-bold min-h-[40px]"
                    >
                      Video
                    </button>
                    <button
                      type="button"
                      onClick={() => openEditEpisode(ep)}
                      className="py-2 px-2 rounded-xl bg-white/5 border border-white/10 text-white text-xs min-h-[40px]"
                    >
                      Tahrir
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        setConfirmTarget({
                          kind: "episode",
                          id: ep.id,
                          label: `${ep.episode_number}-qism`,
                        })
                      }
                      className="py-2 px-2 rounded-xl bg-red-500/10 border border-red-500/20 text-red-400 text-xs min-h-[40px]"
                    >
                      O&apos;chirish
                    </button>
                  </div>
                </div>
              ))}
            </div>

            {/* Desktop Table (md+) */}
            <div className="hidden md:block overflow-x-auto custom-scrollbar">
              <table className="w-full text-left border-collapse">
                <thead className="bg-surface-container-lowest border-b border-white/10">
                  <tr>
                    <th className="px-5 py-3.5 text-xs font-semibold text-text-secondary uppercase">Qism</th>
                    <th className="px-5 py-3.5 text-xs font-semibold text-text-secondary uppercase">Kod</th>
                    <th className="px-5 py-3.5 text-xs font-semibold text-text-secondary uppercase">Video Status</th>
                    <th className="px-5 py-3.5 text-right text-xs font-semibold text-text-secondary uppercase">Amallar</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/5 text-sm">
                  {episodes.map((ep) => (
                    <tr key={ep.id} className="data-table-row">
                      <td className="px-5 py-3.5 whitespace-nowrap">
                        <div className="font-bold text-primary-container text-base">{ep.episode_number}-qism</div>
                        {ep.title && <div className="text-xs text-text-secondary">{ep.title}</div>}
                        {ep.duration && <div className="text-xs text-text-secondary">{ep.duration} daqiqa</div>}
                      </td>
                      <td className="px-5 py-3.5 whitespace-nowrap">
                        <div className="text-xs font-mono text-text-primary bg-surface-container-lowest border border-white/10 px-2.5 py-1 rounded-lg inline-block mb-1">
                          #{ep.code}
                        </div>
                        <div className="text-[11px] text-text-secondary">{ep.display_code}</div>
                      </td>
                      <td className="px-5 py-3.5">
                        {ep.translations && ep.translations.length > 0 ? (
                          <div className="flex flex-col gap-1.5 min-w-[140px]">
                            {ep.translations.map((t) => (
                              <div key={t.id} className="flex flex-col gap-1 bg-surface-container-high border border-white/10 px-2 py-1.5 rounded-lg text-xs text-text-secondary">
                                {editingTranslationId === t.id ? (
                                  <div className="flex items-center gap-1.5">
                                    <input
                                      type="text"
                                      value={editingLanguage}
                                      onChange={(ev) => setEditingLanguage(ev.target.value)}
                                      className="bg-surface-container-lowest border border-white/10 rounded px-2 py-1 text-xs text-text-primary flex-1 min-w-0"
                                    />
                                    <button type="button" onClick={() => handleEditTranslationSubmit(t.id)} className="text-emerald-400 font-bold p-1">Saql</button>
                                    <button type="button" onClick={() => setEditingTranslationId(null)} className="text-text-secondary p-1">Bekor</button>
                                  </div>
                                ) : (
                                  <div className="flex items-center justify-between">
                                    <span>✅ {t.language}</span>
                                    <div className="flex items-center">
                                      <R2UrlInlineButton
                                        mediaType="episode"
                                        translationId={t.id}
                                        label={`${ep.episode_number}-qism — ${t.language}`}
                                        currentUrl={t.external_stream_url}
                                        onSaved={() => loadData()}
                                      />
                                      <button
                                        type="button"
                                        onClick={() => {
                                          setEditingTranslationId(t.id);
                                          setEditingLanguage(t.language);
                                        }}
                                        className="text-primary-container hover:text-white p-1"
                                        title="Tahrirlash"
                                      >
                                        <span className="material-symbols-outlined text-[16px]">edit</span>
                                      </button>
                                      <button
                                        type="button"
                                        onClick={() =>
                                          setConfirmTarget({
                                            kind: "translation",
                                            id: t.id,
                                            label: `${ep.episode_number}-qism (${t.language}) videosi`,
                                          })
                                        }
                                        className="text-red-400 hover:text-red-300 p-1"
                                        title="Videoni o'chirish"
                                      >
                                        ✕
                                      </button>
                                    </div>
                                  </div>
                                )}
                              </div>
                            ))}
                          </div>
                        ) : (
                          <button
                            type="button"
                            onClick={() => {
                              setVideoEpisodeId(ep.id);
                              setVideoEpisodeLabel(`${ep.episode_number}-qism`);
                              setVideoModalOpen(true);
                            }}
                            className="text-red-300 hover:bg-primary-container hover:text-white font-semibold text-xs bg-red-500/15 border border-red-500/30 px-2.5 py-1 rounded-lg transition-colors"
                          >
                            ⚠️ Video yuklash
                          </button>
                        )}
                      </td>
                      <td className="px-5 py-3.5 whitespace-nowrap text-right">
                        <div className="flex items-center justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => {
                              setVideoEpisodeId(ep.id);
                              setVideoEpisodeLabel(`${ep.episode_number}-qism`);
                              setVideoModalOpen(true);
                            }}
                            className="text-xs font-bold bg-primary-container text-white hover:opacity-90 px-3 py-1.5 rounded-lg inline-flex items-center gap-1"
                          >
                            <span className="material-symbols-outlined text-[16px]">upload</span>
                            Video
                          </button>
                          <button
                            type="button"
                            onClick={() => openEditEpisode(ep)}
                            className="text-xs bg-white/5 border border-white/10 hover:bg-white/15 text-text-primary px-3 py-1.5 rounded-lg"
                          >
                            Tahrir
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              setConfirmTarget({
                                kind: "episode",
                                id: ep.id,
                                label: `${ep.episode_number}-qism`,
                              })
                            }
                            className="text-xs bg-red-500/10 border border-red-500/20 hover:bg-red-500/20 text-red-400 px-3 py-1.5 rounded-lg"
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
          </>
        )}
      </div>

      {/* Single Add / Edit Episode Modal */}
      <DraggableModal
        isOpen={formOpen}
        onClose={() => !saving && setFormOpen(false)}
        title={editingId ? "Qismni tahrirlash" : "Yangi qism qo'shish"}
        maxWidthClass="max-w-md"
        footer={
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setFormOpen(false)}
              className="px-4 py-2 rounded-xl border border-white/10 text-xs text-text-secondary"
            >
              Bekor qilish
            </button>
            <button
              type="submit"
              form="episode-single-form"
              disabled={saving}
              className="px-5 py-2 rounded-xl bg-primary-container text-white text-xs font-bold"
            >
              {saving ? "Saqlanmoqda..." : "Saqlash"}
            </button>
          </div>
        }
      >
        <form id="episode-single-form" onSubmit={handleSubmit} className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs text-text-secondary mb-1">Qism raqami *</label>
              <input
                type="number"
                min="1"
                required
                value={form.episode_number}
                onChange={(e) => setForm({ ...form, episode_number: parseInt(e.target.value, 10) || 1 })}
                className="w-full bg-surface-container-lowest border border-white/10 rounded-xl p-2.5 text-sm text-white"
              />
            </div>
            <div>
              <label className="block text-xs text-text-secondary mb-1">Daqiqa (ixtiyoriy)</label>
              <input
                type="number"
                min="1"
                placeholder="45"
                value={form.duration}
                onChange={(e) => setForm({ ...form, duration: e.target.value })}
                className="w-full bg-surface-container-lowest border border-white/10 rounded-xl p-2.5 text-sm text-white"
              />
            </div>
          </div>
          <div>
            <label className="block text-xs text-text-secondary mb-1">Maxsus nom (ixtiyoriy)</label>
            <input
              type="text"
              placeholder="Masalan: Uyga qaytish"
              value={form.title}
              onChange={(e) => setForm({ ...form, title: e.target.value })}
              className="w-full bg-surface-container-lowest border border-white/10 rounded-xl p-2.5 text-sm text-white"
            />
          </div>
        </form>
      </DraggableModal>

      {/* Batch 1..N Generator Modal */}
      <DraggableModal
        isOpen={batchOpen}
        onClose={() => !batchBusy && setBatchOpen(false)}
        title="⚡ Tezkor Qismlar Generatori (1..N)"
        subtitle="Bir martada ko'p qism oching — mavjud raqamlar o'tkazib yuboriladi"
        maxWidthClass="max-w-md"
        footer={
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setBatchOpen(false)}
              className="px-4 py-2 rounded-xl border border-white/10 text-xs text-text-secondary"
            >
              Bekor qilish
            </button>
            <button
              type="submit"
              form="episode-batch-form"
              disabled={batchBusy || previewNums.length === 0}
              className="px-5 py-2 rounded-xl bg-primary-container text-white text-xs font-bold disabled:opacity-40"
            >
              {batchBusy ? "Yaratilmoqda..." : `${previewNums.length} ta qism yaratish`}
            </button>
          </div>
        }
      >
        <form id="episode-batch-form" onSubmit={handleBatchGenerate} className="space-y-4">
          <div className="grid grid-cols-3 gap-2.5">
            <div>
              <label className="block text-xs text-text-secondary mb-1">Dan (#)</label>
              <input
                type="number"
                min="1"
                value={batchStart}
                onChange={(e) => setBatchStart(parseInt(e.target.value, 10) || 1)}
                className="w-full bg-surface-container-lowest border border-white/10 rounded-xl p-2.5 text-sm text-white"
              />
            </div>
            <div>
              <label className="block text-xs text-text-secondary mb-1">Gacha (#)</label>
              <input
                type="number"
                min="1"
                value={batchEnd}
                onChange={(e) => setBatchEnd(parseInt(e.target.value, 10) || 1)}
                className="w-full bg-surface-container-lowest border border-white/10 rounded-xl p-2.5 text-sm text-white"
              />
            </div>
            <div>
              <label className="block text-xs text-text-secondary mb-1">Daqiqa</label>
              <input
                type="number"
                min="1"
                value={batchDuration}
                onChange={(e) => setBatchDuration(e.target.value)}
                className="w-full bg-surface-container-lowest border border-white/10 rounded-xl p-2.5 text-sm text-white"
              />
            </div>
          </div>
          <div className="p-3 rounded-xl bg-white/[0.03] border border-white/10 text-xs text-text-secondary">
            {previewNums.length > 0 ? (
              <span>
                Yangi ochiladi: <strong className="text-white">{previewNums.length} ta</strong> ({previewNums[0]}-dan {previewNums[previewNums.length - 1]}-gacha)
              </span>
            ) : (
              <span className="text-red-300">Ushbu oraliqdagi barcha qismlar allaqachon mavjud.</span>
            )}
          </div>
        </form>
      </DraggableModal>

      {/* Delete Confirm Modal */}
      <DraggableModal
        isOpen={Boolean(confirmTarget)}
        onClose={() => !deleting && setConfirmTarget(null)}
        title="O'chirishni tasdiqlang"
        maxWidthClass="max-w-sm"
        footer={
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setConfirmTarget(null)}
              className="px-4 py-2 rounded-xl border border-white/10 text-xs text-text-secondary"
            >
              Bekor qilish
            </button>
            <button
              type="button"
              disabled={deleting}
              onClick={handleConfirmDelete}
              className="px-4 py-2 rounded-xl bg-red-600 hover:bg-red-500 text-white text-xs font-bold"
            >
              {deleting ? "..." : "Ha, o'chirish"}
            </button>
          </div>
        }
      >
        <p className="text-sm text-text-secondary">
          <strong className="text-white">{confirmTarget?.label}</strong> ni o&apos;chirmoqchimisiz?
        </p>
      </DraggableModal>

      <VideoUploadModal
        isOpen={videoModalOpen}
        onClose={() => {
          setVideoModalOpen(false);
          setVideoEpisodeId(null);
        }}
        entityName={videoEpisodeLabel}
        entityId={videoEpisodeId}
        uploadEndpoint={`/series/episodes/${videoEpisodeId}/upload-video`}
        linkEndpoint={`/series/episodes/${videoEpisodeId}/link-video`}
        onSuccess={() => loadData()}
      />
    </div>
  );
}
