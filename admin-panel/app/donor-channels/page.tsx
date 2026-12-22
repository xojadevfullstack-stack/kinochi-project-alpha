"use client";

import { useEffect, useState } from "react";
import { fetchApi } from "@/lib/api";

type DonorChannel = {
  id: number;
  title: string | null;
  channel_ref: string;
  telegram_chat_id: number | null;
  media_type_hint: string;
  min_year: number | null;
  forwards_allowed: boolean | null;
  is_active: boolean;
  auto_poll: boolean;
  newest_message_id: number;
  oldest_message_id: number;
  total_forwarded: number;
  last_status: string | null;
  last_error: string | null;
  last_probed_at: string | null;
  last_scanned_at: string | null;
};

type DonorLiveActivity = {
  state: "running" | "idle";
  donor_id?: number | null;
  channel_ref?: string | null;
  channel_title?: string | null;
  title?: string | null;
  media_type?: string | null;
  stage?: string | null;
  progress_pct: number;
  elapsed_sec: number;
  last_summary?: string | null;
  updated_at?: number | null;
};

type ScanResult = {
  donorId: number;
  dryRun: boolean;
  scanned: number;
  forwarded: number;
  skipped: number;
  errors: number;
  status?: string;
  items: { msg_id?: number; title?: string; status: string; tmdb_id?: number; movie_id?: number }[];
};

const MEDIA_HINTS = [
  { value: "auto", label: "Avto (Barchasi: Kino, Serial, Anime, Multfilm, Dorama)" },
  { value: "movie", label: "Faqat Kino" },
  { value: "series", label: "Faqat Serial" },
  { value: "anime", label: "Anime" },
  { value: "cartoon", label: "Multfilm" },
  { value: "dorama", label: "Dorama" },
];

export default function DonorChannelsPage() {
  const [items, setItems] = useState<DonorChannel[]>([]);
  const [activity, setActivity] = useState<DonorLiveActivity | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [notice, setNotice] = useState<{ type: "ok" | "err"; text: string } | null>(null);
  const [scanResult, setScanResult] = useState<ScanResult | null>(null);
  const [form, setForm] = useState({
    channel_ref: "",
    title: "",
    media_type_hint: "auto",
    min_year: "",
    auto_poll: true,
  });

  const loadChannels = async () => {
    try {
      const [data, act] = await Promise.all([
        fetchApi("/donor-channels"),
        fetchApi("/donor-channels/activity").catch(() => null),
      ]);
      setItems(Array.isArray(data?.items) ? data.items : []);
      if (act) setActivity(act);
    } catch (e: any) {
      setNotice({ type: "err", text: e.message || "Donor kanallarni yuklashda xatolik" });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadChannels();
    const timer = setInterval(loadChannels, activity?.state === "running" ? 8000 : 15000);
    return () => clearInterval(timer);
  }, [activity?.state]);

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!form.channel_ref.trim()) return;
    setSubmitting(true);
    setNotice(null);
    try {
      await fetchApi("/donor-channels", {
        method: "POST",
        body: JSON.stringify({
          channel_ref: form.channel_ref.trim(),
          title: form.title.trim() || null,
          media_type_hint: form.media_type_hint,
          min_year: form.min_year.trim() ? Number(form.min_year) : null,
          is_active: true,
          auto_poll: form.auto_poll,
        }),
      });
      setForm({ channel_ref: "", title: "", media_type_hint: "auto", min_year: "", auto_poll: true });
      setNotice({ type: "ok", text: "Donor kanal qo'shildi. Endi 'Tekshirish' tugmasini bosing." });
      await loadChannels();
    } catch (e: any) {
      setNotice({ type: "err", text: e.message || "Qo'shishda xato" });
    } finally {
      setSubmitting(false);
    }
  };

  const handleProbe = async (id: number) => {
    setBusyId(id);
    setNotice(null);
    try {
      const res = await fetchApi(`/donor-channels/${id}/probe`, { method: "POST" });
      setNotice({
        type: res.queued_for_worker ? "ok" : res.forwards_allowed ? "ok" : "err",
        text: res.queued_for_worker
          ? (res.message || "Tekshirish Render B ishchisiga navbatga yuborildi.")
          : `${res.title || res.channel_ref}: ${res.forwards_allowed ? "Forward ochiq ✅" : "Forward taqiqlangan 🔒"} · Oxirgi 25 postda ${res.sample_videos ?? 0} ta video`,
      });
      await loadChannels();
    } catch (e: any) {
      setNotice({ type: "err", text: e.message || "Tekshirish xatosi" });
      await loadChannels();
    } finally {
      setBusyId(null);
    }
  };

  const handleScan = async (id: number, dryRun: boolean) => {
    setBusyId(id);
    setNotice(null);
    try {
      const limit = dryRun ? 15 : 10;
      const res = await fetchApi(`/donor-channels/${id}/scan?limit=${limit}&dry_run=${dryRun}`, { method: "POST" });
      if (res.queued_for_worker) {
        setNotice({ type: "ok", text: res.message || "Skanerlash Render B ishchisiga navbatga yuborildi." });
      } else {
        setScanResult({ donorId: id, dryRun, ...res });
        setNotice({
          type: res.errors > 0 ? "err" : "ok",
          text: `${dryRun ? "Dry-run test" : "Forward skan"}: ${res.scanned} video tekshirildi, ${res.forwarded} ta ${dryRun ? "tayyor" : "yuklandi"}, ${res.skipped} ta o'tkazildi.`,
        });
      }
      await loadChannels();
    } catch (e: any) {
      setNotice({ type: "err", text: e.message || "Skanerlash xatosi" });
    } finally {
      setBusyId(null);
    }
  };

  const handleToggle = async (d: DonorChannel, field: "is_active" | "auto_poll") => {
    setBusyId(d.id);
    try {
      await fetchApi(`/donor-channels/${d.id}`, {
        method: "PUT",
        body: JSON.stringify({ [field]: !d[field] }),
      });
      await loadChannels();
    } catch (e: any) {
      setNotice({ type: "err", text: e.message || "Yangilashda xato" });
    } finally {
      setBusyId(null);
    }
  };

  const handleUpdateHint = async (d: DonorChannel, media_type_hint: string) => {
    setBusyId(d.id);
    try {
      await fetchApi(`/donor-channels/${d.id}`, {
        method: "PUT",
        body: JSON.stringify({ media_type_hint }),
      });
      setNotice({ type: "ok", text: `${d.title || d.channel_ref} turi yangilandi.` });
      await loadChannels();
    } catch (e: any) {
      setNotice({ type: "err", text: e.message || "Turini yangilashda xato" });
    } finally {
      setBusyId(null);
    }
  };

  const handleDelete = async (id: number) => {
    try {
      await fetchApi(`/donor-channels/${id}`, { method: "DELETE" });
      setItems((prev) => prev.filter((x) => x.id !== id));
    } catch (e: any) {
      setNotice({ type: "err", text: e.message || "O'chirishda xato" });
    }
  };

  return (
    <div className="p-4 sm:p-6 lg:p-8 max-w-7xl mx-auto">
      <div className="mb-6">
        <h1 className="text-2xl sm:text-3xl font-bold text-text-primary tracking-tight">Donor Kanallar</h1>
        <p className="text-xs sm:text-sm text-text-secondary mt-1">
          Telegram kanallardan yuklab olmasdan (Forward-Only) TMDb va dublikat tekshiruvi bilan media tortish
        </p>
      </div>

      {notice && (
        <div className={`mb-5 px-4 py-3 rounded-xl border text-xs sm:text-sm ${notice.type === "ok" ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-300" : "bg-red-500/10 border-red-500/30 text-red-300"}`}>
          {notice.text}
        </div>
      )}

      <div className={`metric-card p-4 sm:p-5 rounded-2xl mb-6 border ${activity?.state === "running" ? "border-cyan-500/40" : "border-white/10"}`}>
        <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5">
          <div className="flex items-center gap-2 min-w-0">
            <span className={`w-2.5 h-2.5 rounded-full shrink-0 ${activity?.state === "running" ? "bg-cyan-400 animate-pulse" : "bg-emerald-400/70"}`} />
            <span className="text-[11px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full bg-cyan-500/15 text-cyan-300 border border-cyan-500/30">
              📡 Donor Jarayon
            </span>
            <h2 className="text-sm sm:text-base font-bold text-text-primary truncate">
              {activity?.state === "running"
                ? `${activity.channel_title || activity.channel_ref || "Kanal"}: ${activity.title || "Media tekshirilmoqda"}`
                : (activity?.stage || "Keyingi avtomatik tik kutilmoqda")}
            </h2>
          </div>
          <span className="text-[11px] text-text-secondary">
            {activity?.state === "running"
              ? `${activity.stage || "Ishlanmoqda"} · ${activity.elapsed_sec}s · ${activity.progress_pct}%`
              : "Har 15s da jonli yangilanadi"}
          </span>
        </div>
        <div className="w-full h-2 rounded-full bg-white/10 overflow-hidden mb-2">
          <div
            className={`h-full rounded-full transition-all duration-500 ${
              activity?.state === "running"
                ? "bg-gradient-to-r from-cyan-500 to-teal-400"
                : "bg-cyan-500/25"
            }`}
            style={{ width: `${activity?.state === "running" ? Math.max(12, Math.min(98, activity.progress_pct || 18)) : 100}%` }}
          />
        </div>
        {activity?.last_summary && (
          <p className="text-xs text-text-secondary">
            {activity.last_summary}
            {activity.updated_at
              ? ` · ${Math.max(1, Math.floor((Date.now() / 1000 - activity.updated_at) / 60))} daq oldin`
              : ""}
          </p>
        )}
      </div>

      <form onSubmit={handleAdd} className="metric-card p-4 sm:p-6 rounded-2xl mb-6 grid grid-cols-1 md:grid-cols-12 gap-3">
        <input
          type="text"
          required
          value={form.channel_ref}
          onChange={(e) => setForm((p) => ({ ...p, channel_ref: e.target.value }))}
          placeholder="t.me/kanal, t.me/+invite yoki -100..."
          className="md:col-span-4 px-3.5 py-2.5 rounded-xl bg-white/5 border border-white/10 text-sm text-text-primary focus:outline-none focus:border-primary-container"
        />
        <input
          type="text"
          value={form.title}
          onChange={(e) => setForm((p) => ({ ...p, title: e.target.value }))}
          placeholder="Kanal nomi (ixtiyoriy)"
          className="md:col-span-3 px-3.5 py-2.5 rounded-xl bg-white/5 border border-white/10 text-sm text-text-primary focus:outline-none focus:border-primary-container"
        />
        <select
          value={form.media_type_hint}
          onChange={(e) => setForm((p) => ({ ...p, media_type_hint: e.target.value }))}
          className="md:col-span-2 px-3 py-2.5 rounded-xl bg-[#11151F] border border-white/10 text-sm text-text-primary focus:outline-none focus:border-primary-container"
        >
          {MEDIA_HINTS.map((m) => (
            <option key={m.value} value={m.value}>{m.label}</option>
          ))}
        </select>
        <input
          type="number"
          min={1950}
          max={2035}
          value={form.min_year}
          onChange={(e) => setForm((p) => ({ ...p, min_year: e.target.value }))}
          placeholder="Min yil (mas. 2024)"
          className="md:col-span-2 px-3 py-2.5 rounded-xl bg-white/5 border border-white/10 text-sm text-text-primary focus:outline-none focus:border-primary-container"
        />
        <button
          type="submit"
          disabled={submitting}
          className="md:col-span-1 bg-[#E50914] hover:bg-[#c40812] text-white font-semibold text-sm py-2.5 px-4 rounded-xl transition-all disabled:opacity-50"
        >
          {submitting ? "..." : "Qo'shish"}
        </button>
      </form>

      {scanResult && (
        <div className="metric-card p-4 rounded-2xl mb-6 border border-primary-container/30">
          <div className="flex items-center justify-between mb-2">
            <span className="text-sm font-bold text-text-primary">
              Skan natijasi (#{scanResult.donorId} · {scanResult.dryRun ? "Dry-Run Test" : "Real Forward"})
            </span>
            <button onClick={() => setScanResult(null)} className="text-xs text-text-secondary hover:text-white">Yopish</button>
          </div>
          <div className="max-h-52 overflow-y-auto space-y-1.5 text-xs">
            {scanResult.items.map((it, idx) => (
              <div key={idx} className="flex items-center justify-between px-3 py-1.5 rounded-lg bg-white/5">
                <span className="truncate text-text-primary">{it.title || `Post #${it.msg_id}`}</span>
                <span className="font-mono text-[11px] text-text-secondary ml-2 shrink-0">{it.status}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {loading ? (
        <div className="p-8 text-center text-text-secondary text-sm">Yuklanmoqda...</div>
      ) : items.length === 0 ? (
        <div className="metric-card p-8 rounded-2xl text-center text-text-secondary text-sm">Hozircha donor kanallar qo&apos;shilmagan.</div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {items.map((d) => {
            const busy = busyId === d.id;
            return (
              <div key={d.id} className="metric-card p-4 sm:p-5 rounded-2xl flex flex-col gap-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h3 className="text-base font-bold text-text-primary truncate">{d.title || d.channel_ref}</h3>
                    <p className="text-xs text-text-secondary truncate">{d.channel_ref} {d.telegram_chat_id ? `· ${d.telegram_chat_id}` : ""}</p>
                  </div>
                  <span className={`px-2.5 py-1 rounded-full text-[11px] font-semibold shrink-0 ${
                    d.forwards_allowed === true ? "bg-emerald-500/15 text-emerald-300" : d.forwards_allowed === false ? "bg-red-500/15 text-red-300" : "bg-white/10 text-text-secondary"
                  }`}>
                    {d.forwards_allowed === true ? "Forward Ochiq" : d.forwards_allowed === false ? "NoForwards" : "Tekshirilmagan"}
                  </span>
                </div>

                <div className="flex flex-wrap items-center gap-2 text-[11px] text-text-secondary">
                  <select
                    value={d.media_type_hint}
                    disabled={busy}
                    onChange={(e) => handleUpdateHint(d, e.target.value)}
                    aria-label="Kanal turi"
                    className="px-2 py-0.5 rounded bg-[#140707] border border-white/15 text-text-primary text-[11px] focus:outline-none focus:border-cyan-400"
                  >
                    {MEDIA_HINTS.map((h) => (
                      <option key={h.value} value={h.value}>{h.label}</option>
                    ))}
                  </select>
                  {d.min_year && <span className="px-2 py-0.5 rounded bg-white/5">Min yil: {d.min_year}</span>}
                  <span className="px-2 py-0.5 rounded bg-white/5">Forward: {d.total_forwarded}</span>
                  <span className="px-2 py-0.5 rounded bg-white/5">Kursor: {d.newest_message_id} / {d.oldest_message_id}</span>
                </div>

                <div className="flex flex-wrap gap-2 pt-1">
                  <button onClick={() => handleProbe(d.id)} disabled={busy} className="px-3 py-1.5 rounded-xl bg-white/10 hover:bg-white/15 text-xs font-semibold text-white">Tekshirish</button>
                  <button onClick={() => handleScan(d.id, true)} disabled={busy} className="px-3 py-1.5 rounded-xl bg-white/10 hover:bg-white/15 text-xs font-semibold text-white">Test (Dry-Run)</button>
                  <button onClick={() => handleScan(d.id, false)} disabled={busy || d.forwards_allowed === false} className="px-3 py-1.5 rounded-xl bg-[#E50914] hover:bg-[#c40812] text-xs font-semibold text-white disabled:opacity-40">Skanerlash</button>
                  <button onClick={() => handleToggle(d, "auto_poll")} disabled={busy} className={`px-3 py-1.5 rounded-xl text-xs font-semibold ${d.auto_poll ? "bg-emerald-500/20 text-emerald-300" : "bg-white/5 text-text-secondary"}`}>
                    Avto: {d.auto_poll ? "ON" : "OFF"}
                  </button>
                  <button onClick={() => handleDelete(d.id)} disabled={busy} className="px-3 py-1.5 rounded-xl bg-red-500/10 hover:bg-red-500/20 text-xs font-semibold text-red-400 ml-auto">O&apos;chirish</button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
