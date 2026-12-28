import React from "react";

interface WebPlayerComingSoonNoticeProps {
  title: string;
  posterUrl?: string | null;
  telegramUrl?: string;
}

export default function WebPlayerComingSoonNotice({
  title,
  posterUrl,
  telegramUrl,
}: WebPlayerComingSoonNoticeProps) {
  return (
    <section
      id="web-player"
      aria-label="Sayt playeri"
      className="max-w-6xl mx-auto px-3.5 sm:px-6 lg:px-8 mt-5 sm:mt-8"
    >
      <div className="rounded-2xl border border-slate-200 dark:border-white/10 bg-white dark:bg-[#0E1117]/90 p-3 sm:p-5 shadow-md">
        <div className="flex items-center justify-between gap-2 mb-2.5 sm:mb-3">
          <h2 className="flex items-center gap-2 text-sm sm:text-base font-bold text-slate-900 dark:text-white tracking-tight whitespace-nowrap">
            <span className="inline-block w-1 h-4 sm:h-5 rounded-full bg-[#E50914] shrink-0" aria-hidden="true" />
            <span>Sayt playeri</span>
          </h2>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-[#E50914]/30 bg-[#E50914]/10 px-2.5 py-0.5 text-[10px] sm:text-xs font-bold uppercase tracking-wider text-[#E50914] whitespace-nowrap shrink-0">
            <span className="w-1.5 h-1.5 rounded-full bg-[#E50914]" aria-hidden="true" />
            Tez kunda
          </span>
        </div>

        <div className="preserve-white relative aspect-video w-full overflow-hidden rounded-xl border border-white/10 bg-[#0b0b0e] shadow-xl">
          {posterUrl ? (
            <img
              src={posterUrl}
              alt={title}
              className="absolute inset-0 h-full w-full object-cover blur-md scale-105 opacity-25"
              loading="lazy"
            />
          ) : null}
          <div
            className="absolute inset-0 bg-gradient-to-t from-black/90 via-black/60 to-black/70"
            aria-hidden="true"
          />

          <div
            role="status"
            className="relative z-10 flex h-full w-full flex-col items-center justify-center px-4 sm:px-8 text-center"
          >
            <div className="mb-2.5 sm:mb-3.5 flex h-10 w-10 sm:h-14 sm:w-14 items-center justify-center rounded-full border border-[#E50914]/45 bg-[#E50914]/20 text-[#E50914] shadow-lg shadow-[#E50914]/20 shrink-0">
              <span
                className="material-symbols-outlined text-[22px] sm:text-[32px]"
                style={{ fontVariationSettings: "'FILL' 1" }}
                aria-hidden="true"
              >
                play_arrow
              </span>
            </div>

            <h3 className="text-xs sm:text-base md:text-lg font-extrabold text-white tracking-tight leading-snug">
              Sayt playeri ishlab chiqish jarayonida
            </h3>
            <p className="mt-1 sm:mt-1.5 max-w-md text-[11px] sm:text-sm leading-snug text-slate-300">
              Hozircha Telegram bot orqali bepul ko&apos;rishingiz mumkin.
            </p>

            {telegramUrl ? (
              <a
                href={telegramUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="mt-3 sm:mt-4 inline-flex items-center gap-1.5 sm:gap-2 rounded-xl bg-[#E50914] hover:bg-[#B80710] px-4 sm:px-5 py-2 sm:py-2.5 text-[11px] sm:text-xs font-bold uppercase tracking-wider text-white shadow-lg shadow-[#E50914]/30 transition-all hover:scale-[1.02] active:scale-95 whitespace-nowrap"
              >
                <span className="material-symbols-outlined text-[15px] sm:text-[17px]" aria-hidden="true">
                  send
                </span>
                <span>Telegram botda ko&apos;rish</span>
              </a>
            ) : null}
          </div>
        </div>
      </div>
    </section>
  );
}
