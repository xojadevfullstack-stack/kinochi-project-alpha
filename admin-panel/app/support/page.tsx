"use client";

import { useEffect, useState } from "react";
import { fetchApi } from "@/lib/api";

interface SupportForm {
  is_enabled: boolean;
  title: string;
  description: string;
  goal_amount: number;
  current_amount: number;
  currency: string;
  donors_count: number;
  card_number: string;
  card_holder: string;
  bank_name: string;
  telegram_stars_url: string;
  payme_url: string;
  click_url: string;
  taps_donate_url: string;
  taps_widget_url: string;
}

const EMPTY_FORM: SupportForm = {
  is_enabled: true,
  title: "MediaPlus VPS & Web Player uchun Yangi yil sovg'asi",
  description: "",
  goal_amount: 1500000,
  current_amount: 0,
  currency: "so'm",
  donors_count: 0,
  card_number: "",
  card_holder: "",
  bank_name: "",
  telegram_stars_url: "",
  payme_url: "",
  click_url: "",
  taps_donate_url: "https://taps.so/mediaplusofficialbot",
  taps_widget_url: "",
};

export default function AdminSupportPage() {
  const [form, setForm] = useState<SupportForm>(EMPTY_FORM);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [statusMsg, setStatusMsg] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  useEffect(() => {
    let active = true;
    fetchApi("/support")
      .then((data) => {
        if (!active || !data) return;
        setForm({
          is_enabled: data.is_enabled ?? true,
          title: data.title || EMPTY_FORM.title,
          description: data.description || "",
          goal_amount: Number(data.goal_amount || 0),
          current_amount: Number(data.current_amount || 0),
          currency: data.currency || "so'm",
          donors_count: Number(data.donors_count || 0),
          card_number: data.card_number || "",
          card_holder: data.card_holder || "",
          bank_name: data.bank_name || "",
          telegram_stars_url: data.telegram_stars_url || "",
          payme_url: data.payme_url || "",
          click_url: data.click_url || "",
          taps_donate_url: data.taps_donate_url || EMPTY_FORM.taps_donate_url,
          taps_widget_url: data.taps_widget_url || "",
        });
      })
      .catch((err) => {
        if (active) setStatusMsg({ type: "err", text: err.message || "Yuklashda xatolik" });
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const progressPct =
    form.goal_amount > 0 ? Math.min(100, Math.round((form.current_amount / form.goal_amount) * 1000) / 10) : 0;

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setStatusMsg(null);
    try {
      await fetchApi("/support", {
        method: "PUT",
        body: JSON.stringify(form),
      });
      setStatusMsg({ type: "ok", text: "Sovg'a va donat sozlamalari saqlandi." });
    } catch (err: any) {
      setStatusMsg({ type: "err", text: err.message || "Saqlashda xatolik" });
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return <div className="p-6 text-sm text-text-secondary">Yuklanmoqda...</div>;
  }

  return (
    <div className="p-4 sm:p-6 max-w-4xl mx-auto space-y-6">
      <div className="rounded-2xl bg-surface-container border border-white/10 p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
          <div>
            <h1 className="text-xl font-bold text-white">Sovg&apos;a &amp; Donat Boshqaruvi</h1>
            <p className="text-xs text-text-secondary mt-0.5">
              Vebsaytdagi `/support` sahifasi maqsadi, karta rekvizitlari va to&apos;lov havolalari
            </p>
          </div>
          <span className="px-3 py-1 rounded-full bg-[#E50914] text-white text-xs font-bold tabular-nums">
            {progressPct}% yig&apos;ildi
          </span>
        </div>
        <div className="w-full h-2.5 rounded-full bg-white/10 overflow-hidden">
          <div style={{ width: `${progressPct}%` }} className="h-full bg-[#E50914] transition-all" />
        </div>
      </div>

      {statusMsg && (
        <div
          className={`rounded-xl px-4 py-3 text-sm border ${
            statusMsg.type === "ok"
              ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-300"
              : "bg-red-500/10 border-red-500/30 text-red-300"
          }`}
        >
          {statusMsg.text}
        </div>
      )}

      <form onSubmit={handleSave} className="rounded-2xl bg-surface-container border border-white/10 p-5 space-y-5">
        <label className="flex items-center gap-2.5 text-sm font-medium text-white cursor-pointer">
          <input
            type="checkbox"
            checked={form.is_enabled}
            onChange={(e) => setForm({ ...form, is_enabled: e.target.checked })}
            className="w-4 h-4 accent-[#E50914]"
          />
          <span>Donat / Sovg&apos;a sahifasi faol</span>
        </label>

        <div className="grid grid-cols-1 gap-4">
          <div>
            <label className="block text-xs text-text-secondary mb-1">Sarlavha</label>
            <input
              type="text"
              value={form.title}
              onChange={(e) => setForm({ ...form, title: e.target.value })}
              className="w-full rounded-xl bg-black/30 border border-white/10 px-3 py-2 text-sm text-white"
              required
            />
          </div>
          <div>
            <label className="block text-xs text-text-secondary mb-1">Nima uchun donat qilinayotgani (Tavsif)</label>
            <textarea
              rows={3}
              value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })}
              className="w-full rounded-xl bg-black/30 border border-white/10 px-3 py-2 text-sm text-white"
              required
            />
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
          <div>
            <label className="block text-xs text-text-secondary mb-1">Maqsad summasi</label>
            <input
              type="number"
              min={0}
              value={form.goal_amount}
              onChange={(e) => setForm({ ...form, goal_amount: Number(e.target.value || 0) })}
              className="w-full rounded-xl bg-black/30 border border-white/10 px-3 py-2 text-sm text-white"
            />
          </div>
          <div>
            <label className="block text-xs text-text-secondary mb-1">Yig&apos;ilgan summa</label>
            <input
              type="number"
              min={0}
              value={form.current_amount}
              onChange={(e) => setForm({ ...form, current_amount: Number(e.target.value || 0) })}
              className="w-full rounded-xl bg-black/30 border border-white/10 px-3 py-2 text-sm text-white"
            />
          </div>
          <div>
            <label className="block text-xs text-text-secondary mb-1">Hissalar soni</label>
            <input
              type="number"
              min={0}
              value={form.donors_count}
              onChange={(e) => setForm({ ...form, donors_count: Number(e.target.value || 0) })}
              className="w-full rounded-xl bg-black/30 border border-white/10 px-3 py-2 text-sm text-white"
            />
          </div>
          <div>
            <label className="block text-xs text-text-secondary mb-1">Valyuta</label>
            <input
              type="text"
              value={form.currency}
              onChange={(e) => setForm({ ...form, currency: e.target.value })}
              className="w-full rounded-xl bg-black/30 border border-white/10 px-3 py-2 text-sm text-white"
            />
          </div>
        </div>

        <div className="flex flex-wrap gap-2">
          {[25000, 50000, 100000].map((inc) => (
            <button
              key={inc}
              type="button"
              onClick={() =>
                setForm((prev) => ({
                  ...prev,
                  current_amount: prev.current_amount + inc,
                  donors_count: prev.donors_count + 1,
                }))
              }
              className="px-3 py-1.5 rounded-lg bg-white/5 hover:bg-[#E50914] border border-white/10 text-xs font-semibold text-white transition cursor-pointer"
            >
              +{inc.toLocaleString("uz-UZ")} (+1 hissa)
            </button>
          ))}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-2 border-t border-white/10">
          <div>
            <label className="block text-xs text-text-secondary mb-1">Karta raqami</label>
            <input
              type="text"
              placeholder="8600 ...."
              value={form.card_number}
              onChange={(e) => setForm({ ...form, card_number: e.target.value })}
              className="w-full rounded-xl bg-black/30 border border-white/10 px-3 py-2 text-sm text-white font-mono"
            />
          </div>
          <div>
            <label className="block text-xs text-text-secondary mb-1">Karta egasi</label>
            <input
              type="text"
              placeholder="Ism Familiya"
              value={form.card_holder}
              onChange={(e) => setForm({ ...form, card_holder: e.target.value })}
              className="w-full rounded-xl bg-black/30 border border-white/10 px-3 py-2 text-sm text-white"
            />
          </div>
          <div>
            <label className="block text-xs text-text-secondary mb-1">Bank / Tizim (Uzcard / Humo)</label>
            <input
              type="text"
              placeholder="Humo / Uzcard"
              value={form.bank_name}
              onChange={(e) => setForm({ ...form, bank_name: e.target.value })}
              className="w-full rounded-xl bg-black/30 border border-white/10 px-3 py-2 text-sm text-white"
            />
          </div>
        </div>

        <div className="grid grid-cols-1 gap-3 pt-2 border-t border-white/10">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs text-text-secondary mb-1">Taps Donat Sahifa URL</label>
              <input
                type="url"
                placeholder="https://taps.so/mediaplusofficialbot"
                value={form.taps_donate_url}
                onChange={(e) => setForm({ ...form, taps_donate_url: e.target.value })}
                className="w-full rounded-xl bg-black/30 border border-white/10 px-3 py-2 text-sm text-white"
              />
            </div>
            <div>
              <label className="block text-xs text-text-secondary mb-1">Taps OBS Maqsad Vidjet URL</label>
              <input
                type="url"
                placeholder="https://pro.taps.so/w/goals?token=..."
                value={form.taps_widget_url}
                onChange={(e) => setForm({ ...form, taps_widget_url: e.target.value })}
                className="w-full rounded-xl bg-black/30 border border-white/10 px-3 py-2 text-sm text-white"
              />
            </div>
          </div>
          <div>
            <label className="block text-xs text-text-secondary mb-1">Telegram Stars URL</label>
            <input
              type="url"
              placeholder="https://t.me/MediaPlusOfficialBot?start=stars"
              value={form.telegram_stars_url}
              onChange={(e) => setForm({ ...form, telegram_stars_url: e.target.value })}
              className="w-full rounded-xl bg-black/30 border border-white/10 px-3 py-2 text-sm text-white"
            />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs text-text-secondary mb-1">Payme Avto-to&apos;lov URL</label>
              <input
                type="url"
                placeholder="https://checkout.paycom.uz/..."
                value={form.payme_url}
                onChange={(e) => setForm({ ...form, payme_url: e.target.value })}
                className="w-full rounded-xl bg-black/30 border border-white/10 px-3 py-2 text-sm text-white"
              />
            </div>
            <div>
              <label className="block text-xs text-text-secondary mb-1">Click Avto-to&apos;lov URL</label>
              <input
                type="url"
                placeholder="https://my.click.uz/..."
                value={form.click_url}
                onChange={(e) => setForm({ ...form, click_url: e.target.value })}
                className="w-full rounded-xl bg-black/30 border border-white/10 px-3 py-2 text-sm text-white"
              />
            </div>
          </div>
        </div>

        <button
          type="submit"
          disabled={saving}
          className="px-5 py-2.5 rounded-xl bg-[#E50914] hover:bg-[#B80710] disabled:opacity-50 text-white text-sm font-bold transition cursor-pointer"
        >
          {saving ? "Saqlanmoqda..." : "Saqlash"}
        </button>
      </form>
    </div>
  );
}
