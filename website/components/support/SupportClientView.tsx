"use client";

import { useState } from "react";
import { resolveActiveBotUsername } from "@/lib/api";
import { ChristmasTreeSvg, GiftBoxesSvg, SnowmanSvg } from "@/components/NewYearShowcase";
import { SnowflakeGlyph } from "@/components/WinterAtmosphere";

export interface SupportConfig {
  is_enabled: boolean;
  title: string;
  description: string;
  goal_amount: number;
  current_amount: number;
  currency: string;
  donors_count: number;
  progress_pct: number;
  card_number: string | null;
  card_holder: string | null;
  bank_name: string | null;
  telegram_stars_url: string | null;
  payme_url: string | null;
  click_url: string | null;
  taps_donate_url?: string | null;
}

const DEFAULT_TAPS_URL = "https://taps.so/mediaplusofficialbot";

function formatMoney(amount: number): string {
  return Math.max(0, Math.round(amount || 0))
    .toString()
    .replace(/\B(?=(\d{3})+(?!\d))/g, " ");
}

export default function SupportClientView({
  config,
  botUsername,
}: {
  config: SupportConfig;
  botUsername: string;
}) {
  const [copied, setCopied] = useState(false);

  const cleanBot = resolveActiveBotUsername(botUsername);
  const tapsHref = config.taps_donate_url || DEFAULT_TAPS_URL;
  const starsHref = config.telegram_stars_url || `https://t.me/${cleanBot}?start=stars`;
  const receiptHref = `https://t.me/${cleanBot}?start=donate`;
  const progressPct = Math.min(100, Math.max(0, Number(config.progress_pct || 0)));

  const handleCopyCard = async () => {
    if (!config.card_number) return;
    try {
      await navigator.clipboard.writeText(config.card_number);
      setCopied(true);
      setTimeout(() => setCopied(false), 2200);
    } catch {}
  };

  return (
    <div className="max-w-4xl mx-auto px-gutter py-3 sm:py-5 pb-20 sm:pb-8 space-y-3.5 sm:space-y-4">
      {/* Compact Header + Single Native Progress Bar */}
      <section className="relative overflow-hidden rounded-2xl border border-sky-400/35 dark:border-sky-200/20 bg-gradient-to-r from-slate-100 via-sky-50 to-red-50 dark:from-[#0C121D] dark:via-[#12131B] dark:to-[#1C0D12] p-4 sm:p-5 shadow-lg">
        <div className="flex items-center justify-between gap-3">
          <div className="min-w-0 flex-1">
            <h1 className="font-heading text-lg sm:text-2xl font-black text-slate-900 dark:text-white leading-tight truncate">
              {config.title}
            </h1>
            <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-300 mt-1 line-clamp-2">
              {config.description}
            </p>
          </div>
          <div className="hidden sm:flex items-end -space-x-2 shrink-0">
            <ChristmasTreeSvg className="w-11 h-12" />
            <SnowmanSvg className="w-9 h-11" />
            <GiftBoxesSvg className="w-10 h-9" />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 mt-3">
          {[
            { icon: "smart_display", label: "Saytda HD pleer" },
            { icon: "bolt", label: "Tezkor ishlash" },
            { icon: "block", label: "Reklamasiz" },
          ].map((b) => (
            <span
              key={b.label}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-white/80 dark:bg-white/5 border border-slate-200 dark:border-white/10 text-[11px] font-semibold text-slate-700 dark:text-slate-200"
            >
              <span className="material-symbols-outlined text-[14px] text-[#E50914]">{b.icon}</span>
              <span>{b.label}</span>
            </span>
          ))}
        </div>

        <div className="mt-3.5 pt-3 border-t border-slate-200/80 dark:border-white/10">
          <div className="flex items-center justify-between gap-2 text-xs mb-1.5">
            <div className="font-mono font-bold text-slate-900 dark:text-white tabular-nums">
              {formatMoney(config.current_amount)} {config.currency}
              <span className="font-sans font-normal text-slate-500 dark:text-slate-400">
                {" "}
                / {formatMoney(config.goal_amount)} {config.currency}
              </span>
            </div>
            <div className="flex items-center gap-1.5 shrink-0">
              <span className="text-[11px] text-slate-500 dark:text-slate-400">
                {config.donors_count} ta hissa
              </span>
              <span className="px-2 py-0.5 rounded-full bg-[#E50914] text-white text-[11px] font-black tabular-nums">
                {progressPct}%
              </span>
            </div>
          </div>
          <div
            role="progressbar"
            aria-valuenow={progressPct}
            aria-valuemin={0}
            aria-valuemax={100}
            className="w-full h-2.5 rounded-full bg-slate-200 dark:bg-white/10 overflow-hidden"
          >
            <div
              style={{ width: `${progressPct > 0 ? Math.max(1.5, progressPct) : 0}%` }}
              className="h-full rounded-full bg-gradient-to-r from-[#E50914] to-emerald-500 transition-all duration-700"
            />
          </div>
        </div>
      </section>

      {/* Clean Payment Card (Taps + Telegram Stars; optional Card section only when configured) */}
      <section className={config.card_number ? "grid grid-cols-1 md:grid-cols-2 gap-3.5 sm:gap-4" : ""}>
        <div className="rounded-2xl bg-white dark:bg-[#11131B] border border-slate-200 dark:border-white/10 p-4 sm:p-5 shadow-sm space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h2 className="font-heading text-sm sm:text-base font-extrabold text-slate-900 dark:text-white flex items-center gap-1.5">
              <span className="material-symbols-outlined text-[19px] text-[#E50914]">bolt</span>
              <span>Qo&apos;llab-quvvatlash usullari</span>
            </h2>
            <a
              href={receiptHref}
              target="_blank"
              rel="noopener noreferrer"
              className="text-[11px] font-semibold text-slate-500 hover:text-[#E50914] dark:text-slate-400 dark:hover:text-white transition"
            >
              @{cleanBot}
            </a>
          </div>

          <div className={config.card_number ? "space-y-2.5" : "grid grid-cols-1 sm:grid-cols-2 gap-2.5"}>
            <a
              href={tapsHref}
              target="_blank"
              rel="noopener noreferrer"
              className="w-full flex items-center justify-between gap-2.5 px-4 py-3.5 rounded-xl bg-[#E50914] hover:bg-[#B80710] text-white transition shadow-md shadow-[#E50914]/25"
            >
              <div className="flex items-center gap-2.5 min-w-0">
                <span className="material-symbols-outlined text-[20px] shrink-0">favorite</span>
                <div className="min-w-0">
                  <div className="text-sm font-extrabold leading-tight truncate">Taps orqali qo&apos;llash</div>
                  <div className="text-[11px] text-white/85 truncate">Payme • Click • Uzum • Karta</div>
                </div>
              </div>
              <span className="material-symbols-outlined text-[18px] shrink-0">open_in_new</span>
            </a>

            <a
              href={starsHref}
              target="_blank"
              rel="noopener noreferrer"
              className="w-full flex items-center justify-between gap-2.5 px-4 py-3.5 rounded-xl bg-slate-100 hover:bg-slate-200 dark:bg-white/5 dark:hover:bg-white/10 text-slate-900 dark:text-white border border-slate-200 dark:border-white/10 transition"
            >
              <div className="flex items-center gap-2.5 min-w-0">
                <span className="material-symbols-outlined text-[20px] text-[#E50914] shrink-0">star</span>
                <div className="min-w-0">
                  <div className="text-sm font-extrabold leading-tight truncate">Telegram Stars</div>
                  <div className="text-[11px] text-slate-500 dark:text-slate-400 truncate">Bot orqali 1 klikda</div>
                </div>
              </div>
              <span className="material-symbols-outlined text-[18px] shrink-0">arrow_forward</span>
            </a>
          </div>

          {(config.payme_url || config.click_url) && (
            <div className="grid grid-cols-2 gap-2 pt-0.5">
              {config.payme_url && (
                <a
                  href={config.payme_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex items-center justify-center gap-1.5 py-2.5 px-3 rounded-xl bg-slate-100 hover:bg-sky-500 hover:text-white dark:bg-white/5 dark:hover:bg-sky-600 text-slate-900 dark:text-white border border-slate-200 dark:border-white/10 text-xs font-bold transition"
                >
                  <span className="material-symbols-outlined text-[16px]">payments</span>
                  <span>Payme</span>
                </a>
              )}
              {config.click_url && (
                <a
                  href={config.click_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex items-center justify-center gap-1.5 py-2.5 px-3 rounded-xl bg-slate-100 hover:bg-sky-500 hover:text-white dark:bg-white/5 dark:hover:bg-sky-600 text-slate-900 dark:text-white border border-slate-200 dark:border-white/10 text-xs font-bold transition"
                >
                  <span className="material-symbols-outlined text-[16px]">account_balance_wallet</span>
                  <span>Click</span>
                </a>
              )}
            </div>
          )}
        </div>

        {config.card_number && (
          <div className="rounded-2xl bg-white dark:bg-[#11131B] border border-slate-200 dark:border-white/10 p-4 sm:p-5 shadow-sm flex flex-col justify-between gap-3">
            <div>
              <div className="flex items-center justify-between gap-2 mb-3">
                <h2 className="font-heading text-sm sm:text-base font-extrabold text-slate-900 dark:text-white flex items-center gap-1.5">
                  <span className="material-symbols-outlined text-[19px] text-[#E50914]">credit_card</span>
                  <span>Karta orqali</span>
                </h2>
                {config.bank_name && (
                  <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">
                    {config.bank_name}
                  </span>
                )}
              </div>

              <div className="rounded-xl p-3.5 bg-gradient-to-br from-slate-900 to-[#1E2230] text-white border border-white/10 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-base sm:text-lg font-bold tracking-wider">
                    {config.card_number}
                  </span>
                  <SnowflakeGlyph className="w-4 h-4 text-sky-300 shrink-0" />
                </div>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] uppercase tracking-wider text-slate-300 truncate">
                    {config.card_holder || "MediaPlus"}
                  </span>
                  <button
                    type="button"
                    onClick={handleCopyCard}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[#E50914] hover:bg-[#B80710] text-white text-xs font-bold transition cursor-pointer shrink-0"
                  >
                    <span className="material-symbols-outlined text-[14px]">
                      {copied ? "check" : "content_copy"}
                    </span>
                    <span>{copied ? "Nusxalandi!" : "Nusxalash"}</span>
                  </button>
                </div>
              </div>
            </div>

            <a
              href={receiptHref}
              target="_blank"
              rel="noopener noreferrer"
              className="w-full inline-flex items-center justify-center gap-1.5 py-2.5 px-3 rounded-xl bg-slate-100 hover:bg-[#E50914] dark:bg-white/5 dark:hover:bg-[#E50914] text-slate-800 hover:text-white dark:text-white border border-slate-200 dark:border-white/10 text-xs font-bold transition"
            >
              <span className="material-symbols-outlined text-[16px]">receipt_long</span>
              <span>Chekni botga yuborish</span>
            </a>
          </div>
        )}
      </section>
    </div>
  );
}
