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
      <div className="rounded-2xl border border-black/10 dark:border-white/10 bg-white/70 dark:bg-surface-container-low/80 backdrop-blur-md p-3.5 sm:p-5 shadow-lg">
        <div className="flex items-center justify-between gap-2 mb-3">
          <h2 className="flex items-center gap-2 text-sm sm:text-base font-bold text-slate-900 dark:text-white tracking-tight">
            <span className="inline-block w-1 h-4 sm:h-5 rounded-full bg-[#E50914]" aria-hidden="true" />
            <span>Saytda tomosha qilish</span>
          </h2>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-[#E50914]/30 bg-[#E50914]/10 px-2.5 py-0.5 text-[10px] sm:text-xs font-bold uppercase tracking-wider text-[#E50914]">
            <span className="w-1.5 h-1.5 rounded-full bg-[#E50914]" aria-hidden="true" />
            Ishlab chiqish jarayonida
          </span>
        </div>

        <div className="relative aspect-video w-full overflow-hidden rounded-xl border border-white/10 bg-[#0b0b0e] shadow-2xl">
          {posterUrl ? (
            <img
              src={posterUrl}
              alt={title}
              className="absolute inset-0 h-full w-full object-cover blur-md scale-105 opacity-30"
              loading="lazy"
            />
          ) : null}
          <div
            className="absolute inset-0 bg-gradient-to-t from-black/90 via-black/55 to-black/70"
            aria-hidden="true"
          />

          <div
            role="status"
            className="relative z-10 flex h-full w-full flex-col items-center justify-center px-4 sm:px-8 text-center"
          >
            <div className="mb-3 sm:mb-4 flex h-12 w-12 sm:h-16 sm:w-16 items-center justify-center rounded-full border border-[#E50914]/40 bg-[#E50914]/15 text-[#E50914] shadow-lg shadow-[#E50914]/20">
              <span
                className="material-symbols-outlined text-[28px] sm:text-[36px]"
                style={{ fontVariationSettings: "'FILL' 1" }}
                aria-hidden="true"
              >
                play_arrow
              </span>
            </div>

            <h3 className="text-sm sm:text-lg md:text-xl font-extrabold text-white tracking-tight">
              Sayt playeri ishlab chiqish jarayonida
            </h3>
            <p className="mt-1.5 sm:mt-2 max-w-md text-[11px] sm:text-sm leading-relaxed text-slate-300">
              Tez kunda saytning o&apos;zida tomosha qilish imkoniyati ishga tushadi. Hozircha Telegram bot orqali ko&apos;rishingiz mumkin.
            </p>

            {telegramUrl ? (
              <a
                href={telegramUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="mt-3.5 sm:mt-5 inline-flex items-center gap-2 rounded-xl bg-[#E50914] hover:bg-[#B80710] px-4 sm:px-6 py-2 sm:py-2.5 text-[11px] sm:text-xs font-bold uppercase tracking-wider text-white shadow-lg shadow-[#E50914]/30 transition-all hover:scale-[1.02] active:scale-95"
              >
                <span className="material-symbols-outlined text-[16px] sm:text-[18px]" aria-hidden="true">
                  send
                </span>
                <span>Telegram botda ko&apos;rish</span>
              </a>
            ) : null}
          </div>

          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-x-0 bottom-0 z-10 px-3 sm:px-4 pb-2.5 sm:pb-3 pt-6 bg-gradient-to-t from-black/90 to-transparent opacity-60"
          >
            <div className="mb-2 h-1 w-full overflow-hidden rounded-full bg-white/20">
              <div className="h-full w-0 rounded-full bg-[#E50914]" />
            </div>
            <div className="flex items-center justify-between text-white/70">
              <div className="flex items-center gap-2.5">
                <span className="material-symbols-outlined text-[18px] sm:text-[20px]">play_arrow</span>
                <span className="material-symbols-outlined text-[16px] sm:text-[18px]">volume_up</span>
              </div>
              <div className="flex items-center gap-2.5">
                <span className="material-symbols-outlined text-[16px] sm:text-[18px]">settings</span>
                <span className="material-symbols-outlined text-[16px] sm:text-[18px]">fullscreen</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
