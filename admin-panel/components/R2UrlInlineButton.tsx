"use client";

import React, { useState } from "react";
import { fetchApi } from "@/lib/api";

interface R2UrlInlineButtonProps {
  mediaType: "movie" | "episode";
  translationId: number;
  label: string;
  currentUrl?: string | null;
  onSaved: () => void;
}

export default function R2UrlInlineButton({
  mediaType,
  translationId,
  label,
  currentUrl,
  onSaved,
}: R2UrlInlineButtonProps) {
  const [open, setOpen] = useState(false);
  const [url, setUrl] = useState(currentUrl || "");
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const hasUrl = Boolean(currentUrl && currentUrl.trim().startsWith("https://"));

  const handleOpen = () => {
    setUrl(currentUrl || "");
    setErr(null);
    setOpen(true);
  };

  const handleSave = async (nextUrl: string) => {
    const trimmed = nextUrl.trim();
    if (trimmed && !trimmed.startsWith("https://")) {
      setErr("Faqat https:// bilan boshlanuvchi Cloudflare R2 URL kiriting.");
      return;
    }
    setSaving(true);
    setErr(null);
    try {
      await fetchApi(`/stream/translations/${mediaType}/${translationId}`, {
        method: "PATCH",
        body: JSON.stringify({ external_stream_url: trimmed || null }),
      });
      setOpen(false);
      onSaved();
    } catch (e: any) {
      setErr(e?.message || "Saqlashda xatolik yuz berdi.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <button
        type="button"
        onClick={handleOpen}
        title={hasUrl ? "Cloudflare R2 havola ulangan (tahrirlash)" : "Cloudflare R2 video URL ulash"}
        className={
          hasUrl
            ? "ml-2 px-1.5 py-0.5 rounded text-[10px] font-bold bg-[#E50914] text-white hover:bg-[#B80710] transition-colors"
            : "ml-2 px-1.5 py-0.5 rounded text-[10px] font-bold bg-white/5 border border-white/15 text-text-secondary hover:border-[#E50914] hover:text-white transition-colors"
        }
      >
        R2
      </button>

      {open && (
        <div
          className="fixed inset-0 z-[120] flex items-center justify-center bg-black/75 p-4"
          onClick={() => !saving && setOpen(false)}
        >
          <div
            className="w-full max-w-md rounded-2xl border border-white/10 bg-surface-container-high p-5 shadow-2xl text-left"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-sm font-bold text-white">Cloudflare R2 Video URL</h3>
              <button
                type="button"
                onClick={() => !saving && setOpen(false)}
                className="text-text-secondary hover:text-white px-1"
              >
                ✕
              </button>
            </div>
            <p className="text-xs text-text-secondary mb-3">{label}</p>
            <input
              type="url"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://pub-xxxx.r2.dev/movies/kino.mp4"
              className="w-full rounded-xl border border-white/15 bg-black/40 px-3 py-2 text-xs text-white focus:border-[#E50914] focus:outline-none"
            />
            <p className="text-[11px] text-text-secondary mt-1.5">
              Brauzerda silliq ochilishi uchun MP4 (H.264/AAC) havola kiriting. Bo&apos;sh saqlasangiz o&apos;chiriladi.
            </p>
            {err && <p className="text-xs text-red-400 mt-2">{err}</p>}
            <div className="flex items-center justify-end gap-2 mt-4">
              {hasUrl && (
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => handleSave("")}
                  className="px-3 py-1.5 rounded-lg text-xs font-semibold border border-white/15 text-text-secondary hover:text-white hover:border-[#E50914] transition-colors"
                >
                  O&apos;chirish
                </button>
              )}
              <button
                type="button"
                disabled={saving}
                onClick={() => setOpen(false)}
                className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-white/10 text-white hover:bg-white/20 transition-colors"
              >
                Bekor
              </button>
              <button
                type="button"
                disabled={saving}
                onClick={() => handleSave(url)}
                className="px-3.5 py-1.5 rounded-lg text-xs font-bold bg-[#E50914] text-white hover:bg-[#B80710] disabled:opacity-50 transition-colors"
              >
                {saving ? "Saqlanmoqda..." : "Saqlash"}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
