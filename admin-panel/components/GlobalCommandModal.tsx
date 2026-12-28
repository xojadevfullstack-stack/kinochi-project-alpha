"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import DraggableModal from "@/components/DraggableModal";
import { fetchApi } from "@/lib/api";

interface GlobalCommandModalProps {
  isOpen: boolean;
  onClose: () => void;
}

interface QuickMediaItem {
  kind: "movie" | "series";
  id: number;
  title: string;
  code: string;
  year?: number | null;
  poster_url?: string | null;
}

export default function GlobalCommandModal({ isOpen, onClose }: GlobalCommandModalProps) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<QuickMediaItem[]>([]);
  const [searching, setSearching] = useState(false);
  const [fixingKey, setFixingKey] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) {
      setQuery("");
      setResults([]);
      setNotice(null);
      return;
    }
  }, [isOpen]);

  useEffect(() => {
    const q = query.trim();
    if (!isOpen || q.length < 2) {
      setResults([]);
      return;
    }
    const timer = setTimeout(async () => {
      setSearching(true);
      try {
        const [mRes, sRes] = await Promise.all([
          fetchApi(`/movies?search=${encodeURIComponent(q)}&limit=6&publish_status=all`).catch(() => ({ items: [] })),
          fetchApi(`/series?search=${encodeURIComponent(q)}&limit=6&publish_status=all`).catch(() => ({ items: [] })),
        ]);
        const movies: QuickMediaItem[] = (mRes?.items || []).map((m: any) => ({
          kind: "movie",
          id: m.id,
          title: m.title,
          code: m.code,
          year: m.release_year,
          poster_url: m.poster_url,
        }));
        const series: QuickMediaItem[] = (sRes?.items || []).map((s: any) => ({
          kind: "series",
          id: s.id,
          title: s.title,
          code: `s_${s.id}`,
          year: s.release_year,
          poster_url: s.poster_url,
        }));
        setResults([...movies, ...series]);
      } finally {
        setSearching(false);
      }
    }, 250);
    return () => clearTimeout(timer);
  }, [query, isOpen]);

  const navigateAndClose = (href: string) => {
    onClose();
    router.push(href);
  };

  const handleQuickAutofix = async (item: QuickMediaItem) => {
    const key = `${item.kind}_${item.id}`;
    setFixingKey(key);
    setNotice(null);
    try {
      const res = await fetchApi(`/audit/autofix/${item.kind}/${item.id}`, { method: "POST" });
      const fields = Array.isArray(res?.fixed_fields) ? res.fixed_fields.join(", ") : "";
      setNotice(
        fields
          ? `✅ "${item.title}" yangilandi: ${fields}`
          : `✅ "${item.title}" ma'lumotlari tekshirildi`
      );
    } catch (e: any) {
      setNotice(`❌ ${e.message || "Avto-Info xatosi"}`);
    } finally {
      setFixingKey(null);
    }
  };

  const handleFlushCache = async () => {
    setFixingKey("cache_flush");
    setNotice(null);
    try {
      await fetchApi("/admin/cache/flush", { method: "POST" });
      setNotice("✅ In-memory va Redis keshlari tozalandi.");
    } catch (e: any) {
      setNotice(`❌ ${e.message || "Kesh tozalashda xato"}`);
    } finally {
      setFixingKey(null);
    }
  };

  return (
    <DraggableModal
      isOpen={isOpen}
      onClose={onClose}
      title="Tezkor Boshqaruv (Ctrl+K)"
      subtitle="Istalgan kino yoki serialni topib tahrirlash, video ulash yoki tizim buyruqlarini bajarish"
      maxWidthClass="max-w-2xl"
    >
      <div className="space-y-4">
        <div className="relative">
          <span className="material-symbols-outlined absolute left-3 top-3 text-text-secondary text-lg">
            search
          </span>
          <input
            type="text"
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Kino/serial nomi, kodi (masalan: DUNE01) yoki ID yozing..."
            className="w-full bg-surface-container border border-white/15 rounded-xl pl-10 pr-10 py-2.5 text-sm text-white focus:border-primary-container focus:outline-none"
          />
          {searching && (
            <span className="absolute right-3 top-3 w-4 h-4 border-2 border-primary-container border-t-transparent rounded-full animate-spin" />
          )}
        </div>

        {notice && (
          <div className="p-3 rounded-xl bg-white/5 border border-white/10 text-xs text-white">
            {notice}
          </div>
        )}

        {/* Quick Shortcuts */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
          <button
            type="button"
            onClick={() => navigateAndClose("/movies?new=1")}
            className="p-2.5 rounded-xl bg-primary-container/15 hover:bg-primary-container/30 border border-primary-container/30 text-white text-xs font-semibold flex items-center justify-center gap-1.5"
          >
            <span className="material-symbols-outlined text-base">add_circle</span>
            Yangi Kino
          </button>
          <button
            type="button"
            onClick={() => navigateAndClose("/series?new=1")}
            className="p-2.5 rounded-xl bg-white/5 hover:bg-white/10 border border-white/10 text-white text-xs font-semibold flex items-center justify-center gap-1.5"
          >
            <span className="material-symbols-outlined text-base">live_tv</span>
            Yangi Serial
          </button>
          <button
            type="button"
            onClick={() => navigateAndClose("/featured")}
            className="p-2.5 rounded-xl bg-white/5 hover:bg-[#E50914] border border-white/10 hover:border-[#E50914] text-white text-xs font-semibold flex items-center justify-center gap-1.5 transition"
          >
            <span className="material-symbols-outlined text-base">view_carousel</span>
            Vitrina &amp; TOP 10
          </button>
          <button
            type="button"
            onClick={handleFlushCache}
            disabled={fixingKey === "cache_flush"}
            className="p-2.5 rounded-xl bg-white/5 hover:bg-white/10 border border-white/10 text-white text-xs font-semibold flex items-center justify-center gap-1.5 disabled:opacity-50"
          >
            <span className="material-symbols-outlined text-base">cleaning_services</span>
            {fixingKey === "cache_flush" ? "..." : "Keshni tozalash"}
          </button>
          <button
            type="button"
            onClick={() => navigateAndClose("/broadcasts")}
            className="p-2.5 rounded-xl bg-white/5 hover:bg-white/10 border border-white/10 text-white text-xs font-semibold flex items-center justify-center gap-1.5"
          >
            <span className="material-symbols-outlined text-base">podcasts</span>
            Broadcast
          </button>
          <button
            type="button"
            onClick={() => navigateAndClose("/donor-channels")}
            className="p-2.5 rounded-xl bg-white/5 hover:bg-white/10 border border-white/10 text-white text-xs font-semibold flex items-center justify-center gap-1.5"
          >
            <span className="material-symbols-outlined text-base">hub</span>
            Donor Kanallar
          </button>
          <button
            type="button"
            onClick={() => navigateAndClose("/reports")}
            className="p-2.5 rounded-xl bg-white/5 hover:bg-white/10 border border-white/10 text-white text-xs font-semibold flex items-center justify-center gap-1.5"
          >
            <span className="material-symbols-outlined text-base">report_problem</span>
            Shikoyatlar
          </button>
          <button
            type="button"
            onClick={() => navigateAndClose("/audit")}
            className="p-2.5 rounded-xl bg-white/5 hover:bg-white/10 border border-white/10 text-white text-xs font-semibold flex items-center justify-center gap-1.5"
          >
            <span className="material-symbols-outlined text-base">fact_check</span>
            Audit
          </button>
        </div>

        {/* Search Results */}
        {results.length > 0 && (
          <div className="divide-y divide-white/5 border border-white/10 rounded-xl bg-surface-container-lowest max-h-80 overflow-y-auto">
            {results.map((item) => {
              const key = `${item.kind}_${item.id}`;
              return (
                <div
                  key={key}
                  className="p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 hover:bg-white/[0.03]"
                >
                  <div className="flex items-center gap-3 min-w-0">
                    {item.poster_url ? (
                      <img src={item.poster_url} alt="" className="w-9 h-12 object-cover rounded shrink-0" />
                    ) : (
                      <div className="w-9 h-12 bg-surface-container-high rounded shrink-0" />
                    )}
                    <div className="min-w-0">
                      <div className="text-xs sm:text-sm font-bold text-white truncate">
                        {item.title}
                      </div>
                      <div className="text-[11px] text-text-secondary">
                        {item.kind === "movie" ? "🎬 Kino" : "📺 Serial"} • #{item.code} • {item.year || "?"}
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => handleQuickAutofix(item)}
                      disabled={fixingKey === key}
                      className="px-2.5 py-1.5 rounded-lg bg-white/5 hover:bg-white/15 border border-white/10 text-xs text-white"
                    >
                      {fixingKey === key ? "..." : "✨ Avto"}
                    </button>
                    {item.kind === "movie" ? (
                      <button
                        type="button"
                        onClick={() => navigateAndClose(`/movies?video=${item.id}`)}
                        className="px-2.5 py-1.5 rounded-lg bg-primary-container/20 hover:bg-primary-container border border-primary-container/40 text-xs text-white font-semibold"
                      >
                        Video
                      </button>
                    ) : (
                      <button
                        type="button"
                        onClick={() => navigateAndClose(`/series/${item.id}`)}
                        className="px-2.5 py-1.5 rounded-lg bg-primary-container/20 hover:bg-primary-container border border-primary-container/40 text-xs text-white font-semibold"
                      >
                        Fasllar
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() =>
                        navigateAndClose(
                          item.kind === "movie" ? `/movies?edit=${item.id}` : `/series?edit=${item.id}`
                        )
                      }
                      className="px-2.5 py-1.5 rounded-lg bg-white/5 hover:bg-white/15 border border-white/10 text-xs text-text-primary"
                    >
                      Tahrir
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </DraggableModal>
  );
}
