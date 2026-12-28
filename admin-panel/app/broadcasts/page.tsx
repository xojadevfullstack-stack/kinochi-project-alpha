"use client";

import { useEffect, useState, useRef } from "react";
import { fetchApi } from "@/lib/api";

type BroadcastButton = {
  text: string;
  url: string;
  row: number;
};

type Broadcast = {
  id: number;
  message_text: string;
  status: "draft" | "sending" | "completed" | "failed";
  media_type?: "text" | "photo" | "video";
  media_url?: string | null;
  button_text?: string | null;
  button_url?: string | null;
  buttons?: BroadcastButton[] | null;
  target_channel_id?: string | null;
  channel_message_id?: number | null;
  channel_post_status?: string | null;
  channel_post_error?: string | null;
  send_to_users?: boolean;
  total_recipients: number;
  sent_count: number;
  failed_count: number;
  created_at: string;
};

type TopicMediaItem = {
  id: number;
  file_id: string;
  url: string;
  source: string;
  label?: string | null;
  prompt?: string | null;
  created_at?: string | null;
};

function groupButtonsByRow(buttons: BroadcastButton[]): BroadcastButton[][] {
  const map = new Map<number, BroadcastButton[]>();
  buttons.forEach((b, idx) => {
    if (!b.text.trim()) return;
    const rowIdx = Number.isInteger(b.row) && b.row >= 0 ? b.row : idx;
    if (!map.has(rowIdx)) map.set(rowIdx, []);
    map.get(rowIdx)!.push(b);
  });
  return Array.from(map.entries())
    .sort((a, b) => a[0] - b[0])
    .map(([, items]) => items);
}

export default function BroadcastsPage() {
  const [broadcasts, setBroadcasts] = useState<Broadcast[]>([]);
  const [loading, setLoading] = useState(true);
  const [defaultChannelId, setDefaultChannelId] = useState("");
  const [imageMode, setImageMode] = useState<"manual" | "topic" | "ai">("manual");
  const [topicMedia, setTopicMedia] = useState<TopicMediaItem[]>([]);
  const [topicIdLabel, setTopicIdLabel] = useState<number>(10002);
  const [aiHint, setAiHint] = useState("");
  const [aiStyle, setAiStyle] = useState<"formal" | "friendly" | "short" | "promo">("formal");
  const [textBusy, setTextBusy] = useState(false);
  const [prevText, setPrevText] = useState<string | null>(null);
  const [mediaBusy, setMediaBusy] = useState(false);
  const [previewUrl, setPreviewUrl] = useState("");
  const [form, setForm] = useState<{
    message_text: string;
    media_type: "text" | "photo" | "video";
    media_url: string;
    buttons: BroadcastButton[];
    post_to_channel: boolean;
    target_channel_id: string;
    send_to_users: boolean;
  }>({
    message_text: "",
    media_type: "text",
    media_url: "",
    buttons: [],
    post_to_channel: false,
    target_channel_id: "",
    send_to_users: true,
  });
  const [testTelegramId, setTestTelegramId] = useState("");
  
  const pollIntervalRef = useRef<NodeJS.Timeout | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadBroadcasts = async () => {
    try {
      const data = await fetchApi("/broadcasts?limit=100");
      const items = data?.items || [];
      setBroadcasts(items);
      setErrorMsg(null);
      return items as Broadcast[];
    } catch (e: any) {
      console.error("Xato:", e);
      setErrorMsg(e.message || "Xatolik yuz berdi");
      return [];
    }
  };

  const loadTopicMedia = async () => {
    try {
      const res = await fetchApi("/broadcasts/topic-media?limit=30");
      setTopicMedia(res?.items || []);
      if (res?.topic_id) setTopicIdLabel(res.topic_id);
    } catch {
      setTopicMedia([]);
    }
  };

  useEffect(() => {
    loadBroadcasts().then((items) => {
      setLoading(false);
      checkAndStartPolling(items);
    });
    loadTopicMedia();

    const savedTestId = localStorage.getItem("test_telegram_id");
    if (savedTestId) {
      setTestTelegramId(savedTestId);
    }

    fetchApi("/broadcasts/default-channel")
      .then((res) => {
        const ch = (res?.channel_id || "").trim();
        if (ch) {
          setDefaultChannelId(ch);
          setForm((f) => ({ ...f, target_channel_id: f.target_channel_id || ch }));
        }
      })
      .catch(() => {});

    return () => stopPolling();
  }, []);

  const checkAndStartPolling = (items: Broadcast[]) => {
    const isSending = items.some(b => b.status === "sending");
    if (isSending && !pollIntervalRef.current) {
      pollIntervalRef.current = setInterval(async () => {
        const updatedItems = await loadBroadcasts();
        const stillSending = updatedItems.some(b => b.status === "sending");
        if (!stillSending) {
          stopPolling();
        }
      }, 2000);
    } else if (!isSending) {
      stopPolling();
    }
  };

  const stopPolling = () => {
    if (pollIntervalRef.current) {
      clearInterval(pollIntervalRef.current);
      pollIntervalRef.current = null;
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!form.message_text.trim()) {
      alert("Xabar matnini kiriting!");
      return;
    }
    if (form.media_type !== "text" && !form.media_url.trim()) {
      alert("Tanlangan media turi uchun havola (URL yoki Telegram file_id) kiriting!");
      return;
    }
    const cleanedButtons = form.buttons
      .map((b) => ({ text: b.text.trim(), url: b.url.trim(), row: Math.max(0, Number(b.row) || 0) }))
      .filter((b) => b.text || b.url);
    if (cleanedButtons.some((b) => !b.text || !b.url)) {
      alert("Har bir tugma uchun matn va havola (URL) kiritilishi shart!");
      return;
    }
    const channelId = form.post_to_channel ? form.target_channel_id.trim() : "";
    if (!form.send_to_users && !channelId) {
      alert("Kamida bitta maqsad tanlang: bot foydalanuvchilari yoki Telegram kanal!");
      return;
    }

    try {
      await fetchApi("/broadcasts", {
        method: "POST",
        body: JSON.stringify({
          message_text: form.message_text.trim(),
          media_type: form.media_type,
          media_url: form.media_url.trim() || null,
          buttons: cleanedButtons.length > 0 ? cleanedButtons : null,
          button_text: cleanedButtons[0]?.text || null,
          button_url: cleanedButtons[0]?.url || null,
          target_channel_id: channelId || null,
          send_to_users: form.send_to_users,
        }),
      });
      setForm({
        message_text: "",
        media_type: "text",
        media_url: "",
        buttons: [],
        post_to_channel: false,
        target_channel_id: defaultChannelId,
        send_to_users: true,
      });
      setPreviewUrl("");
      setAiHint("");
      const items = await loadBroadcasts();
      checkAndStartPolling(items);
    } catch (e: any) {
      alert("Yaratishda xato: " + e.message);
    }
  };

  const handleTestSend = async (id: number) => {
    if (!testTelegramId) {
      alert("Iltimos, o'zingizning (test) Telegram ID raqamingizni kiriting.");
      return;
    }
    
    localStorage.setItem("test_telegram_id", testTelegramId);

    try {
      await fetchApi(`/broadcasts/${id}/test`, {
        method: "POST",
        body: JSON.stringify({ test_telegram_id: parseInt(testTelegramId) })
      });
      alert("Test xabar Telegram'ga yuborildi! Botingizni tekshiring.");
    } catch (e: any) {
      alert("Test yuborishda xato: " + e.message);
    }
  };

  const handleRealSend = async (b: Broadcast) => {
    const targets = [
      b.target_channel_id ? `kanal (${b.target_channel_id})` : "",
      b.send_to_users !== false ? `${b.total_recipients} ta bot foydalanuvchisi` : "",
    ]
      .filter(Boolean)
      .join(" va ");
    if (!confirm(`DIQQAT! Ushbu xabar ${targets} ga yuboriladi! Tasdiqlaysizmi?`)) {
      return;
    }

    try {
      await fetchApi(`/broadcasts/${b.id}/send`, { method: "POST" });
      const items = await loadBroadcasts();
      checkAndStartPolling(items);
    } catch (e: any) {
      alert("Xabar yuborishni boshlashda xato: " + e.message);
    }
  };

  const handlePostChannel = async (b: Broadcast) => {
    const ch = (b.target_channel_id || defaultChannelId || "").trim();
    const target = ch || window.prompt("Kanal @username yoki ID kiriting (masalan: @MediaPlusOfficial):")?.trim() || "";
    if (!target) return;
    if (!confirm(`Ushbu xabarni ${target} kanaliga hozir joylaysizmi?`)) return;
    try {
      await fetchApi(`/broadcasts/${b.id}/post-channel`, {
        method: "POST",
        body: JSON.stringify({ channel_id: target }),
      });
      alert(`Kanalga muvaffaqiyatli joylandi (${target})!`);
      await loadBroadcasts();
    } catch (e: any) {
      alert("Kanalga joylashda xato: " + e.message);
    }
  };

  const handleUploadImage = async (file: File | null) => {
    if (!file) return;
    setMediaBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("label", form.message_text.trim().slice(0, 60) || file.name);
      const res = await fetchApi("/broadcasts/upload-media", { method: "POST", body: fd });
      if (res?.file_id) {
        setForm((f) => ({ ...f, media_type: "photo", media_url: res.file_id }));
        setPreviewUrl(res.url || "");
        await loadTopicMedia();
      }
    } catch (e: any) {
      alert("Rasm yuklashda xato: " + e.message);
    } finally {
      setMediaBusy(false);
    }
  };

  const handleGenerateAiImage = async () => {
    if (!form.message_text.trim() && !aiHint.trim()) {
      alert("Avval xabar matnini yoki AI uchun qisqa tavsifni kiriting!");
      return;
    }
    setMediaBusy(true);
    try {
      const res = await fetchApi("/broadcasts/generate-image", {
        method: "POST",
        body: JSON.stringify({
          message_text: form.message_text.trim(),
          custom_prompt: aiHint.trim() || null,
        }),
      });
      if (res?.file_id) {
        setForm((f) => ({ ...f, media_type: "photo", media_url: res.file_id }));
        setPreviewUrl(res.url || "");
        await loadTopicMedia();
      }
    } catch (e: any) {
      alert("AI rasm yaratishda xato: " + e.message);
    } finally {
      setMediaBusy(false);
    }
  };

  const handleEnhanceText = async (mode: "enhance" | "emojify" | "fix_grammar" | "style") => {
    if (!form.message_text.trim()) {
      alert("Avval xabar matnini kiriting!");
      return;
    }
    setTextBusy(true);
    try {
      const limit = form.media_type === "text" ? 4096 : 1024;
      const res = await fetchApi("/broadcasts/enhance-text", {
        method: "POST",
        body: JSON.stringify({
          message_text: form.message_text,
          mode,
          style: aiStyle,
          max_length: limit,
        }),
      });
      if (res?.enhanced_text) {
        setPrevText(form.message_text);
        setForm((f) => ({ ...f, message_text: res.enhanced_text }));
      }
    } catch (e: any) {
      alert("AI matn yaxshilashda xato: " + e.message);
    } finally {
      setTextBusy(false);
    }
  };

  const handleDeleteBroadcast = async (id: number) => {
    if (!confirm("Ushbu xabarnomani o'chirishni xohlaysizmi?")) return;
    try {
      await fetchApi(`/broadcasts/${id}`, { method: "DELETE" });
      loadBroadcasts();
    } catch (e: any) {
      alert("O'chirishda xato: " + e.message);
    }
  };

  if (loading) return <div className="p-8 text-center text-text-secondary">Yuklanmoqda...</div>;

  return (
    <div className="p-4 sm:p-6 lg:p-8 max-w-7xl mx-auto space-y-6">
      {/* Title */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl sm:text-3xl font-bold text-text-primary tracking-tight">Ommaviy Xabarnomalar</h1>
          <p className="text-xs sm:text-sm text-text-secondary mt-1">Bot foydalanuvchilariga matn, rasm yoki video va tugmali xabarlar yuborish (Broadcast)</p>
        </div>
      </div>

      {errorMsg && (
        <div className="bg-red-500/10 border border-red-500/30 text-red-400 p-4 rounded-xl text-sm">
          {errorMsg}
        </div>
      )}

      {/* Info Notice Banner */}
      <div className="bg-surface-container-high/40 border border-white/10 rounded-2xl p-4 flex items-start gap-3">
        <span className="material-symbols-outlined text-rating-gold text-xl flex-shrink-0 mt-0.5">info</span>
        <div className="text-xs text-text-secondary space-y-1">
          <p className="text-text-primary font-medium">Xabarnoma yuborish bo‘yicha qo‘llanma:</p>
          <p>
            Rasm va video yuborilganda birinchi foydalanuvchiga yetkazilgach, Telegram uni avtomatik keshlaydi (<code className="text-primary font-mono text-[11px]">file_id</code>) va qolgan barcha foydalanuvchilarga lahzada yetkaziladi. Xabarga bevosita veb-sayt yoki botga olib boruvchi inline tugma ham qo‘shishingiz mumkin.
          </p>
        </div>
      </div>
      
      {/* Create Broadcast Form & Live Preview Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Form Column */}
        <div className="lg:col-span-7 metric-card p-4 sm:p-6 rounded-2xl">
          <h2 className="text-lg sm:text-xl font-semibold mb-4 text-text-primary flex items-center gap-2">
            <span className="material-symbols-outlined text-primary-container">campaign</span>
            Yangi Xabarnoma yaratish
          </h2>
          <form onSubmit={handleCreate} className="space-y-4">
            {/* Media Type Selector */}
            <div>
              <label className="block text-xs sm:text-sm font-medium text-text-secondary mb-2">Media turi</label>
              <div className="grid grid-cols-3 gap-2">
                <button
                  type="button"
                  onClick={() => setForm(f => ({ ...f, media_type: "text" }))}
                  className={`p-3 rounded-xl border text-xs sm:text-sm font-medium flex items-center justify-center gap-2 transition-all ${
                    form.media_type === "text"
                      ? "bg-primary-container text-white border-primary-container shadow-md"
                      : "bg-surface-container-lowest border-white/10 text-text-secondary hover:text-white"
                  }`}
                >
                  <span className="material-symbols-outlined text-base">article</span>
                  Matn
                </button>
                <button
                  type="button"
                  onClick={() => setForm(f => ({ ...f, media_type: "photo" }))}
                  className={`p-3 rounded-xl border text-xs sm:text-sm font-medium flex items-center justify-center gap-2 transition-all ${
                    form.media_type === "photo"
                      ? "bg-primary-container text-white border-primary-container shadow-md"
                      : "bg-surface-container-lowest border-white/10 text-text-secondary hover:text-white"
                  }`}
                >
                  <span className="material-symbols-outlined text-base">image</span>
                  Rasm
                </button>
                <button
                  type="button"
                  onClick={() => setForm(f => ({ ...f, media_type: "video" }))}
                  className={`p-3 rounded-xl border text-xs sm:text-sm font-medium flex items-center justify-center gap-2 transition-all ${
                    form.media_type === "video"
                      ? "bg-primary-container text-white border-primary-container shadow-md"
                      : "bg-surface-container-lowest border-white/10 text-text-secondary hover:text-white"
                  }`}
                >
                  <span className="material-symbols-outlined text-base">videocam</span>
                  Video
                </button>
              </div>
            </div>

            {/* Media URL / 3-Mode Photo Picker */}
            {form.media_type === "photo" && (
              <div className="p-3.5 bg-surface-container-lowest/60 border border-white/5 rounded-xl space-y-3">
                <div className="grid grid-cols-3 gap-1.5">
                  {([
                    { id: "manual", label: "Qo'lda / Fayl" },
                    { id: "topic", label: `Topic #${topicIdLabel}` },
                    { id: "ai", label: "AI Avtomatik" },
                  ] as const).map((tab) => (
                    <button
                      key={tab.id}
                      type="button"
                      onClick={() => {
                        setImageMode(tab.id);
                        if (tab.id === "topic") loadTopicMedia();
                      }}
                      className={`py-2 px-2 rounded-lg text-xs font-semibold border transition-colors ${
                        imageMode === tab.id
                          ? "bg-[#E50914] text-white border-[#E50914]"
                          : "bg-surface-container-lowest text-text-secondary border-white/10 hover:text-white"
                      }`}
                    >
                      {tab.label}
                    </button>
                  ))}
                </div>

                {imageMode === "manual" && (
                  <div className="space-y-2">
                    <input
                      type="text"
                      required
                      placeholder="https://... yoki Telegram file_id"
                      className="w-full bg-surface-container-lowest border border-white/10 rounded-lg p-2.5 text-text-primary focus:ring-2 focus:ring-[#E50914] text-xs sm:text-sm"
                      value={form.media_url}
                      onChange={(e) => {
                        const val = e.target.value;
                        setForm((f) => ({ ...f, media_url: val }));
                        setPreviewUrl(val.startsWith("http") ? val : "");
                      }}
                    />
                    <label className="inline-flex items-center gap-2 px-3 py-2 rounded-lg border border-white/15 bg-white/5 hover:border-[#E50914] text-xs text-text-primary cursor-pointer transition-colors">
                      <span className="material-symbols-outlined text-sm text-[#E50914]">upload</span>
                      <span>{mediaBusy ? "Yuklanmoqda..." : `Rasm yuklash (Topic #${topicIdLabel} ga ham saqlanadi)`}</span>
                      <input
                        type="file"
                        accept="image/*"
                        disabled={mediaBusy}
                        className="hidden"
                        onChange={(e) => handleUploadImage(e.target.files?.[0] || null)}
                      />
                    </label>
                  </div>
                )}

                {imageMode === "topic" && (
                  <div className="space-y-2">
                    <div className="flex gap-2">
                      <input
                        type="text"
                        required
                        placeholder="Telegram file_id kiriting yoki pastdan tanlang"
                        className="flex-1 bg-surface-container-lowest border border-white/10 rounded-lg p-2.5 text-text-primary text-xs"
                        value={form.media_url}
                        onChange={(e) => setForm((f) => ({ ...f, media_url: e.target.value }))}
                      />
                      <button
                        type="button"
                        onClick={loadTopicMedia}
                        className="px-3 rounded-lg border border-white/15 bg-white/5 hover:border-[#E50914] text-xs text-white"
                      >
                        Yangilash
                      </button>
                    </div>
                    {topicMedia.length === 0 ? (
                      <p className="text-[11px] text-text-secondary">
                        Topic #{topicIdLabel} ga rasm tashlang yoki yuqoridan yuklang/AI yarating.
                      </p>
                    ) : (
                      <div className="grid grid-cols-3 sm:grid-cols-4 gap-2 max-h-48 overflow-y-auto pr-1">
                        {topicMedia.map((item) => (
                          <button
                            key={item.id}
                            type="button"
                            onClick={() => {
                              setForm((f) => ({ ...f, media_url: item.file_id }));
                              setPreviewUrl(item.url);
                            }}
                            className={`relative aspect-video rounded-lg overflow-hidden border transition-all ${
                              form.media_url === item.file_id
                                ? "border-[#E50914] ring-2 ring-[#E50914]/50"
                                : "border-white/10 hover:border-white/30"
                            }`}
                            title={item.label || item.source}
                          >
                            <img src={item.url} alt={item.label || "media"} className="w-full h-full object-cover" />
                            <span className="absolute bottom-0.5 right-0.5 text-[9px] px-1 rounded bg-black/75 text-white uppercase">
                              {item.source}
                            </span>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {imageMode === "ai" && (
                  <div className="space-y-2">
                    <input
                      type="text"
                      placeholder="Ixtiyoriy qo'shimcha sahna tavsifi (inglizcha yoki o'zbekcha)"
                      className="w-full bg-surface-container-lowest border border-white/10 rounded-lg p-2.5 text-text-primary text-xs sm:text-sm"
                      value={aiHint}
                      onChange={(e) => setAiHint(e.target.value)}
                    />
                    <button
                      type="button"
                      disabled={mediaBusy}
                      onClick={handleGenerateAiImage}
                      className="w-full py-2.5 px-4 rounded-lg bg-[#E50914] hover:bg-[#c80812] disabled:opacity-50 text-white text-xs sm:text-sm font-bold flex items-center justify-center gap-2 transition-colors"
                    >
                      <span className="material-symbols-outlined text-base">auto_awesome</span>
                      {mediaBusy ? "AI rasm yaratilmoqda..." : "Postga mos AI rasm yaratish (16:9)"}
                    </button>
                  </div>
                )}
              </div>
            )}

            {form.media_type === "video" && (
              <div>
                <label className="block text-xs sm:text-sm font-medium text-text-secondary mb-1">
                  Video havolasi (URL yoki Telegram file_id)
                </label>
                <input
                  type="text"
                  required
                  placeholder="https://kinochi.uz/trailers/promo.mp4"
                  className="w-full bg-surface-container-lowest border border-white/10 rounded-xl p-3 text-text-primary focus:ring-2 focus:ring-primary-container text-sm"
                  value={form.media_url}
                  onChange={e => setForm(f => ({ ...f, media_url: e.target.value }))}
                />
              </div>
            )}

            {/* Message Text / Caption */}
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <label className="text-xs sm:text-sm font-medium text-text-secondary">
                  {form.media_type === "text" ? "Xabar matni" : "Tavsif matni (Caption)"}
                </label>
                <span className="text-[11px] text-text-secondary">
                  {form.message_text.length} / {form.media_type === "text" ? "4096" : "1024"}
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <select
                  aria-label="Matn stili"
                  value={aiStyle}
                  onChange={(e) => setAiStyle(e.target.value as "formal" | "friendly" | "short" | "promo")}
                  className="bg-surface-container-lowest border border-white/15 rounded-lg px-2 py-1.5 text-[11px] text-text-primary"
                >
                  <option value="formal">Stil: Formal</option>
                  <option value="friendly">Stil: Samimiy</option>
                  <option value="short">Stil: Qisqa</option>
                  <option value="promo">Stil: Promo</option>
                </select>
                <button
                  type="button"
                  disabled={textBusy}
                  onClick={() => handleEnhanceText("enhance")}
                  className="px-2.5 py-1.5 rounded-lg bg-[#E50914] hover:bg-[#c80812] disabled:opacity-50 text-white text-[11px] font-semibold transition-colors"
                >
                  {textBusy ? "..." : "AI Yaxshilash"}
                </button>
                <button
                  type="button"
                  disabled={textBusy}
                  onClick={() => handleEnhanceText("emojify")}
                  className="px-2.5 py-1.5 rounded-lg bg-white/5 border border-white/15 hover:border-[#E50914] disabled:opacity-50 text-white text-[11px] font-medium transition-colors"
                >
                  Emojify
                </button>
                <button
                  type="button"
                  disabled={textBusy}
                  onClick={() => handleEnhanceText("fix_grammar")}
                  className="px-2.5 py-1.5 rounded-lg bg-white/5 border border-white/15 hover:border-[#E50914] disabled:opacity-50 text-white text-[11px] font-medium transition-colors"
                >
                  Xatolarni tuzatish
                </button>
                <button
                  type="button"
                  disabled={textBusy}
                  onClick={() => handleEnhanceText("style")}
                  className="px-2.5 py-1.5 rounded-lg bg-white/5 border border-white/15 hover:border-[#E50914] disabled:opacity-50 text-white text-[11px] font-medium transition-colors"
                >
                  Stil
                </button>
                {prevText !== null && (
                  <button
                    type="button"
                    onClick={() => {
                      setForm((f) => ({ ...f, message_text: prevText }));
                      setPrevText(null);
                    }}
                    className="px-2 py-1.5 rounded-lg text-[11px] text-text-secondary hover:text-white underline"
                  >
                    Bekor qilish
                  </button>
                )}
              </div>
              <textarea 
                required 
                rows={4}
                maxLength={form.media_type === "text" ? 4096 : 1024}
                className="w-full bg-surface-container-lowest border border-white/10 rounded-xl p-3 text-text-primary focus:ring-2 focus:ring-primary-container focus:border-primary-container text-sm font-sans" 
                value={form.message_text} 
                onChange={e => setForm(f => ({ ...f, message_text: e.target.value }))} 
                placeholder="Assalomu alaykum! MediaPlus botida yangi premyera premyera qilindi..."
              />
            </div>

            {/* Audience Targeting */}
            <div className="p-3.5 bg-surface-container-lowest/60 border border-white/5 rounded-xl space-y-3">
              <span className="text-xs font-semibold text-text-primary flex items-center gap-1.5">
                <span className="material-symbols-outlined text-sm text-[#E50914]">campaign</span>
                Qayerga yuborish
              </span>
              <div className="flex flex-wrap gap-4 text-xs sm:text-sm text-text-primary">
                <label className="inline-flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    className="accent-[#E50914]"
                    checked={form.send_to_users}
                    onChange={(e) => setForm((f) => ({ ...f, send_to_users: e.target.checked }))}
                  />
                  Bot foydalanuvchilariga
                </label>
                <label className="inline-flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    className="accent-[#E50914]"
                    checked={form.post_to_channel}
                    onChange={(e) => setForm((f) => ({ ...f, post_to_channel: e.target.checked }))}
                  />
                  Telegram kanalga
                </label>
              </div>
              {form.post_to_channel && (
                <input
                  type="text"
                  placeholder="@MediaPlusOfficial yoki -100..."
                  className="w-full bg-surface-container-lowest border border-white/10 rounded-lg p-2.5 text-xs sm:text-sm text-text-primary"
                  value={form.target_channel_id}
                  onChange={(e) => setForm((f) => ({ ...f, target_channel_id: e.target.value }))}
                />
              )}
            </div>

            {/* Multi-Row Inline Buttons (Optional) */}
            <div className="p-3.5 bg-surface-container-lowest/60 border border-white/5 rounded-xl space-y-3">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-text-primary flex items-center gap-1.5">
                  <span className="material-symbols-outlined text-sm text-[#E50914]">smart_button</span>
                  Inline tugmalar ({form.buttons.length}/12)
                </span>
                <button
                  type="button"
                  disabled={form.buttons.length >= 12}
                  onClick={() =>
                    setForm((f) => ({
                      ...f,
                      buttons: [...f.buttons, { text: "", url: "", row: f.buttons.length }],
                    }))
                  }
                  className="text-xs px-2.5 py-1 rounded-lg bg-[#E50914]/15 border border-[#E50914]/40 text-white hover:bg-[#E50914] transition-colors disabled:opacity-40"
                >
                  + Tugma qo&apos;shish
                </button>
              </div>
              {form.buttons.map((btn, idx) => (
                <div key={idx} className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-center">
                  <input
                    type="text"
                    placeholder="Tugma matni"
                    className="sm:col-span-4 bg-surface-container-lowest border border-white/10 rounded-lg p-2 text-xs text-text-primary"
                    value={btn.text}
                    onChange={(e) =>
                      setForm((f) => ({
                        ...f,
                        buttons: f.buttons.map((item, i) => (i === idx ? { ...item, text: e.target.value } : item)),
                      }))
                    }
                  />
                  <input
                    type="url"
                    placeholder="https://... yoki tg://..."
                    className="sm:col-span-5 bg-surface-container-lowest border border-white/10 rounded-lg p-2 text-xs text-text-primary"
                    value={btn.url}
                    onChange={(e) =>
                      setForm((f) => ({
                        ...f,
                        buttons: f.buttons.map((item, i) => (i === idx ? { ...item, url: e.target.value } : item)),
                      }))
                    }
                  />
                  <input
                    type="number"
                    min={0}
                    max={10}
                    title="Qator raqami (bir xil qator = yonma-yon)"
                    className="sm:col-span-2 bg-surface-container-lowest border border-white/10 rounded-lg p-2 text-xs text-text-primary"
                    value={btn.row}
                    onChange={(e) =>
                      setForm((f) => ({
                        ...f,
                        buttons: f.buttons.map((item, i) =>
                          i === idx ? { ...item, row: Math.max(0, Number(e.target.value) || 0) } : item
                        ),
                      }))
                    }
                  />
                  <button
                    type="button"
                    onClick={() => setForm((f) => ({ ...f, buttons: f.buttons.filter((_, i) => i !== idx) }))}
                    className="sm:col-span-1 text-red-400 hover:text-red-300 text-xs p-2 inline-flex justify-center"
                    title="Tugmani o'chirish"
                  >
                    <span className="material-symbols-outlined text-[16px]">close</span>
                  </button>
                </div>
              ))}
            </div>

            <button 
              type="submit" 
              className="bg-primary-container text-white px-6 py-3 rounded-xl hover:scale-[1.01] active:scale-95 transition-all font-semibold text-sm w-full text-center min-h-[44px] flex items-center justify-center gap-2 shadow-lg shadow-primary-container/20"
            >
              <span className="material-symbols-outlined text-lg">save</span>
              Qoralama sifatida saqlash
            </button>
          </form>
        </div>

        {/* Live Preview Column */}
        <div className="lg:col-span-5 metric-card p-4 sm:p-6 rounded-2xl flex flex-col justify-between">
          <div>
            <h2 className="text-base sm:text-lg font-semibold mb-3 text-text-primary flex items-center gap-2">
              <span className="material-symbols-outlined text-sky-400">visibility</span>
              Telegramda qanday ko'rinadi (Jonli ko'rinish)
            </h2>
            <p className="text-xs text-text-secondary mb-4">
              Xabar foydalanuvchi Telegram chatiga aynan quyidagi formatda tushadi:
            </p>

            {/* Telegram message mock */}
            <div className="bg-[#182533] text-white rounded-2xl p-3 sm:p-4 max-w-sm mx-auto shadow-2xl border border-white/5 space-y-3 font-sans">
              {/* Media preview */}
              {form.media_type === "photo" && (
                <div className="w-full aspect-video rounded-xl bg-black/40 overflow-hidden flex items-center justify-center border border-white/5 relative">
                  {previewUrl || (form.media_url && (form.media_url.startsWith("http://") || form.media_url.startsWith("https://"))) ? (
                    <img
                      src={previewUrl || form.media_url}
                      alt="Broadcast Media"
                      className="w-full h-full object-cover"
                      onError={(e) => {
                        (e.target as HTMLElement).style.display = 'none';
                      }}
                    />
                  ) : (
                    <div className="text-center p-4 text-text-secondary">
                      <span className="material-symbols-outlined text-3xl text-white/40 block mb-1">image</span>
                      <span className="text-xs">Rasm namunasi</span>
                    </div>
                  )}
                </div>
              )}

              {form.media_type === "video" && (
                <div className="w-full aspect-video rounded-xl bg-black/50 overflow-hidden flex items-center justify-center border border-white/5 relative">
                  <div className="text-center p-4 text-text-secondary">
                    <span className="material-symbols-outlined text-4xl text-white/70 block mb-1">play_circle</span>
                    <span className="text-xs">Video premyera</span>
                  </div>
                </div>
              )}

              {/* Message caption or body */}
              <div className="text-xs sm:text-sm leading-relaxed whitespace-pre-wrap break-words text-slate-100">
                {form.message_text || (
                  <span className="text-slate-400 italic">Xabar matni bu yerda ko'rinadi...</span>
                )}
              </div>

              {/* Message time marker */}
              <div className="text-[10px] text-slate-400 text-right">
                {new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
              </div>

              {/* Telegram multi-row inline button mockup */}
              {groupButtonsByRow(form.buttons).length > 0 && (
                <div className="pt-1 space-y-1.5">
                  {groupButtonsByRow(form.buttons).map((row, rowIdx) => (
                    <div key={rowIdx} className="grid gap-1.5" style={{ gridTemplateColumns: `repeat(${row.length}, minmax(0, 1fr))` }}>
                      {row.map((btn, idx) => (
                        <div
                          key={idx}
                          className="w-full bg-[#2b5278] text-white py-2 px-2 rounded-lg text-center text-xs font-medium shadow-sm flex items-center justify-center gap-1 truncate"
                        >
                          <span className="truncate">{btn.text}</span>
                          <span className="material-symbols-outlined text-xs shrink-0">arrow_outward</span>
                        </div>
                      ))}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          <div className="mt-4 pt-4 border-t border-white/5 text-[11px] text-text-secondary flex items-center justify-center gap-1.5">
            <span className="material-symbols-outlined text-sm text-green-400">verified</span>
            Telegram Bot API 7.0+ talablariga to'liq mos keladi
          </div>
        </div>
      </div>

      {/* Test ID Helper Card */}
      <div className="metric-card p-4 sm:p-6 rounded-2xl">
         <h2 className="text-base sm:text-lg font-semibold mb-2 text-text-primary flex items-center gap-2">
           <span className="material-symbols-outlined text-rating-gold">security</span>
           Xavfsizlik: Test uchun Telegram ID
         </h2>
         <p className="text-xs sm:text-sm text-text-secondary mb-4">
           Haqiqiy foydalanuvchilarga yuborishdan oldin o'zingizning Telegram ID raqamingizga test yuborib ko'ring.
         </p>
         <div className="flex flex-col sm:flex-row gap-3 sm:items-center">
            <input 
              type="text" 
              placeholder="Masalan: 123456789" 
              className="w-full sm:w-72 bg-surface-container-lowest border border-white/10 rounded-xl p-3 text-text-primary focus:ring-2 focus:ring-primary-container focus:border-primary-container text-sm"
              value={testTelegramId}
              onChange={(e) => setTestTelegramId(e.target.value)}
            />
            <span className="text-xs text-text-secondary">
              Telegram'da @userinfobot orqali ID raqamingizni olishingiz mumkin.
            </span>
         </div>
      </div>

      {/* Broadcasts List Table */}
      <div className="metric-card rounded-2xl overflow-hidden shadow-xl">
        <div className="p-4 sm:p-5 border-b border-white/5 bg-[#1a0908]/80 flex items-center justify-between">
          <h3 className="font-display font-bold text-base sm:text-lg text-text-primary">Xabarnomalar tarixi ({broadcasts.length})</h3>
        </div>

        <div className="overflow-x-auto custom-scrollbar">
          <table className="min-w-[750px] w-full text-left border-collapse">
            <thead className="bg-surface-container-lowest border-b border-white/10">
              <tr>
                <th className="px-4 sm:px-6 py-3.5 text-xs font-semibold text-text-secondary uppercase tracking-wider">ID / Sana</th>
                <th className="px-4 sm:px-6 py-3.5 text-xs font-semibold text-text-secondary uppercase tracking-wider w-2/5">Xabar & Media</th>
                <th className="px-4 sm:px-6 py-3.5 text-xs font-semibold text-text-secondary uppercase tracking-wider">Holat</th>
                <th className="px-4 sm:px-6 py-3.5 text-xs font-semibold text-text-secondary uppercase tracking-wider">Progress</th>
                <th className="px-4 sm:px-6 py-3.5 text-right text-xs font-semibold text-text-secondary uppercase tracking-wider">Amallar</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5 text-sm">
              {broadcasts.map(b => (
                <tr key={b.id} className={`data-table-row ${b.status === "sending" ? "bg-primary-container/5" : ""}`}>
                  <td className="px-4 sm:px-6 py-4 whitespace-nowrap text-text-primary">
                    <span className="text-white font-bold">#{b.id}</span> <br />
                    <span className="text-[11px] text-text-secondary">{new Date(b.created_at).toLocaleDateString('uz-UZ')}</span>
                  </td>
                  <td className="px-4 sm:px-6 py-4 text-xs sm:text-sm text-text-secondary">
                    <div className="flex items-center gap-2 mb-1.5">
                      <span className={`px-2 py-0.5 rounded text-[10px] font-semibold uppercase tracking-wider border ${
                        b.media_type === 'photo' ? 'bg-amber-500/10 text-amber-400 border-amber-500/30' :
                        b.media_type === 'video' ? 'bg-purple-500/10 text-purple-400 border-purple-500/30' :
                        'bg-blue-500/10 text-blue-400 border-blue-500/30'
                      }`}>
                        {b.media_type === 'photo' ? '🖼️ Rasm' : b.media_type === 'video' ? '🎥 Video' : '📝 Matn'}
                      </span>
                      {(b.buttons?.length || 0) > 0 ? (
                        <span className="px-2 py-0.5 rounded text-[10px] font-medium bg-white/5 border border-white/10 text-text-primary flex items-center gap-1">
                          <span className="material-symbols-outlined text-[11px]">link</span>
                          {b.buttons!.length} ta tugma
                        </span>
                      ) : b.button_text ? (
                        <span className="px-2 py-0.5 rounded text-[10px] font-medium bg-white/5 border border-white/10 text-text-primary flex items-center gap-1">
                          <span className="material-symbols-outlined text-[11px]">link</span>
                          {b.button_text}
                        </span>
                      ) : null}
                      {b.channel_post_status === "sent" && (
                        <span className="px-2 py-0.5 rounded text-[10px] font-medium bg-green-500/15 border border-green-500/30 text-green-400">
                          Kanal ✓
                        </span>
                      )}
                      {b.channel_post_status === "failed" && (
                        <span
                          className="px-2 py-0.5 rounded text-[10px] font-medium bg-red-500/15 border border-red-500/30 text-red-400"
                          title={b.channel_post_error || "Kanalga yuborish xatosi"}
                        >
                          Kanal xato
                        </span>
                      )}
                    </div>
                    <div className="truncate max-w-sm text-text-primary" title={b.message_text}>
                      {b.message_text.length > 80 ? b.message_text.substring(0, 80) + "..." : b.message_text}
                    </div>
                  </td>
                  <td className="px-4 sm:px-6 py-4 whitespace-nowrap">
                    <span className={`px-2.5 py-1 inline-flex text-xs font-bold rounded-full border 
                      ${b.status === 'draft' ? 'bg-surface-container-high text-text-secondary border-white/10' : 
                        b.status === 'sending' ? 'bg-primary-container/20 text-primary-container border-primary-container/30 animate-pulse' : 
                        b.status === 'completed' ? 'bg-green-500/20 text-green-400 border-green-500/30' : 
                        'bg-red-500/20 text-red-400 border-red-500/30'}`
                    }>
                      {b.status.toUpperCase()}
                    </span>
                  </td>
                  <td className="px-4 sm:px-6 py-4 whitespace-nowrap text-xs text-text-secondary">
                    <div className="flex items-center gap-1.5 font-mono">
                      <span className="font-bold text-text-primary">{b.sent_count} / {b.total_recipients}</span>
                      {b.failed_count > 0 && (
                        <span 
                          className="text-red-400 text-[11px] cursor-help underline decoration-dotted" 
                          title={`${b.failed_count} ta foydalanuvchiga yetkazilmadi (Botni to'xtatgan yoki test hisoblar)`}
                        >
                          ({b.failed_count} xato)
                        </span>
                      )}
                    </div>
                    {b.status === "sending" || b.status === "completed" ? (
                      <div className="w-full bg-surface-container-high rounded-full h-1.5 mt-2 overflow-hidden border border-white/5 flex">
                        <div 
                          className="bg-green-500 h-1.5 transition-all" 
                          style={{ width: `${b.total_recipients > 0 ? Math.min(100, Math.round(b.sent_count / b.total_recipients * 100)) : 0}%` }}
                          title={`Yetkazildi: ${b.sent_count}`}
                        ></div>
                        {b.failed_count > 0 && (
                          <div 
                            className="bg-red-500 h-1.5 transition-all" 
                            style={{ width: `${b.total_recipients > 0 ? Math.min(100, Math.round(b.failed_count / b.total_recipients * 100)) : 0}%` }}
                            title={`Yetkazilmadi: ${b.failed_count}`}
                          ></div>
                        )}
                      </div>
                    ) : null}
                  </td>
                  <td className="px-4 sm:px-6 py-4 whitespace-nowrap text-right">
                    <div className="flex items-center justify-end gap-2">
                      {b.status === "draft" && (
                        <>
                          <button 
                            onClick={() => handleTestSend(b.id)} 
                            className="bg-white/10 text-white border border-white/20 hover:bg-white/20 px-3 py-1.5 rounded-lg transition-all text-xs font-medium min-h-[32px]"
                            title="O'zimga test qilib yuborish"
                          >
                            Test
                          </button>
                          <button
                            onClick={() => handleRealSend(b)}
                            className="bg-primary-container text-white hover:bg-inverse-primary px-3 py-1.5 rounded-lg transition-all text-xs font-bold shadow-[0_0_10px_rgba(229,9,20,0.3)] min-h-[32px]"
                          >
                            YUBORISH!
                          </button>
                        </>
                      )}
                      {b.status !== "sending" && b.channel_post_status !== "sent" && (
                        <button
                          onClick={() => handlePostChannel(b)}
                          className="bg-white/10 text-white border border-white/20 hover:bg-[#E50914] hover:border-[#E50914] px-2.5 py-1.5 rounded-lg transition-all text-xs font-medium min-h-[32px]"
                          title="Telegram kanalga joylash"
                        >
                          Kanal
                        </button>
                      )}
                      {b.status === "sending" && (
                        <span className="text-primary-container font-bold text-xs animate-pulse">Yuborilmoqda...</span>
                      )}
                      {b.status === "completed" && (
                        <span className="text-green-400 font-bold text-xs">Yakunlangan</span>
                      )}
                      {b.status === "failed" && (
                        <span className="text-red-400 font-bold text-xs">Xatolik</span>
                      )}
                      {b.status !== "sending" && (
                        <button
                          onClick={() => handleDeleteBroadcast(b.id)}
                          className="text-xs bg-red-500/10 border border-red-500/20 hover:bg-red-500/20 text-red-400 px-2.5 py-1.5 rounded-lg transition-colors min-h-[32px] inline-flex items-center"
                          title="O'chirish"
                        >
                          <span className="material-symbols-outlined text-[16px]">delete</span>
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
              {broadcasts.length === 0 && (
                <tr>
                  <td colSpan={5} className="px-6 py-8 text-center text-text-secondary">Hech qanday ommaviy xabar topilmadi</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
