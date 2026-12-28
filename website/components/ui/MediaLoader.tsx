import React from "react";
import Image from "next/image";

interface MediaLoaderProps {
  variant?: "spinner" | "cardGrid" | "detail" | "collectionDetail" | "inline";
  label?: string;
  count?: number;
  className?: string;
}

/**
 * Unified MediaPlus loading indicator & skeleton system.
 * Matches current 2-col mobile grids and compact horizontal detail heroes.
 * Uses Primary Red (#E50914) accents only.
 */
export default function MediaLoader({
  variant = "spinner",
  label = "Yuklanmoqda...",
  count = 12,
  className = "",
}: MediaLoaderProps) {
  if (variant === "inline") {
    return (
      <span className={`inline-flex items-center gap-2 ${className}`}>
        <span
          className="w-4 h-4 rounded-full border-2 border-[#E50914] border-t-transparent animate-spin shrink-0"
          aria-hidden="true"
        />
        {label ? <span className="text-xs font-medium">{label}</span> : null}
      </span>
    );
  }

  if (variant === "cardGrid") {
    return (
      <div
        className={`max-w-container-max mx-auto px-gutter py-5 sm:py-7 ${className}`}
        aria-busy="true"
        aria-label={label}
      >
        <div className="flex items-center justify-between mb-4 sm:mb-5">
          <div className="flex items-center gap-2">
            <span className="w-1 h-5 rounded-full bg-[#E50914]/80" />
            <div className="h-5 w-36 sm:w-44 rounded-lg bg-slate-200 dark:bg-white/10 animate-pulse" />
          </div>
          <div className="h-7 w-20 rounded-xl bg-slate-200/80 dark:bg-white/[0.06] animate-pulse" />
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-2.5 sm:gap-4 md:gap-6">
          {Array.from({ length: count }).map((_, idx) => (
            <div key={idx} className="flex flex-col gap-2">
              <div className="aspect-[2/3] w-full rounded-2xl bg-slate-200/80 dark:bg-white/[0.06] border border-slate-200/70 dark:border-white/5 animate-pulse" />
              <div className="h-3.5 w-3/4 rounded bg-slate-200/80 dark:bg-white/[0.06] animate-pulse" />
            </div>
          ))}
        </div>
      </div>
    );
  }

  if (variant === "collectionDetail") {
    return (
      <div
        className={`max-w-container-max mx-auto px-gutter pt-3 sm:pt-4 pb-16 space-y-3 sm:space-y-4 ${className}`}
        aria-busy="true"
        aria-label={label}
      >
        {/* Compact Horizontal Collection Hero Skeleton */}
        <div className="rounded-2xl border border-slate-200 dark:border-white/10 bg-white dark:bg-[#0E0F13] px-3.5 py-3 sm:px-6 sm:py-5 flex flex-row items-center gap-3.5 sm:gap-6">
          <div className="w-20 sm:w-28 md:w-32 aspect-[2/3] rounded-xl bg-slate-200 dark:bg-white/[0.08] animate-pulse shrink-0" />
          <div className="flex-1 min-w-0 space-y-2">
            <div className="h-4 w-20 rounded-lg bg-[#E50914]/20 animate-pulse" />
            <div className="h-6 sm:h-8 w-3/4 rounded-lg bg-slate-200 dark:bg-white/[0.09] animate-pulse" />
            <div className="h-3.5 w-full max-w-md rounded bg-slate-200/70 dark:bg-white/[0.05] animate-pulse" />
          </div>
        </div>

        {/* Compact Single-Row Toolbar Skeleton */}
        <div className="rounded-xl border border-slate-200 dark:border-white/10 bg-white dark:bg-[#0E1117]/90 p-2.5 sm:p-3 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <div className="h-8 w-28 rounded-lg bg-[#E50914]/25 animate-pulse" />
            <div className="h-7 w-16 rounded-lg bg-slate-200 dark:bg-white/[0.07] animate-pulse" />
          </div>
          <span className="text-[11px] font-medium text-slate-500 dark:text-zinc-400">
            {label}
          </span>
        </div>

        {/* 2-Col Mobile Card Grid Skeleton */}
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-2.5 sm:gap-4">
          {Array.from({ length: 8 }).map((_, idx) => (
            <div
              key={idx}
              className="rounded-xl border border-slate-200/70 dark:border-white/5 bg-white dark:bg-[#121317] overflow-hidden"
            >
              <div className="aspect-[2/3] w-full bg-slate-200/80 dark:bg-white/[0.06] animate-pulse" />
              <div className="p-2 sm:p-2.5">
                <div className="h-3.5 w-4/5 rounded bg-slate-200/80 dark:bg-white/[0.06] animate-pulse" />
              </div>
            </div>
          ))}
        </div>
      </div>
    );
  }

  if (variant === "detail") {
    return (
      <div
        className={`max-w-container-max mx-auto px-gutter py-4 sm:py-6 space-y-5 sm:space-y-6 ${className}`}
        aria-busy="true"
        aria-label={label}
      >
        {/* Real Movie/Series Hero Skeleton (centered flex-col on mobile, flex-row on md+) */}
        <div className="rounded-2xl sm:rounded-3xl border border-slate-200 dark:border-white/10 bg-white dark:bg-[#0E1117]/80 px-4 py-5 sm:p-8 flex flex-col md:flex-row items-center gap-3.5 sm:gap-5 md:gap-8">
          <div className="w-28 sm:w-44 md:w-[250px] aspect-[2/3] rounded-xl bg-slate-200 dark:bg-white/[0.08] animate-pulse shrink-0" />
          <div className="flex-1 w-full min-w-0 flex flex-col items-center md:items-start space-y-2.5 sm:space-y-3">
            <div className="h-6 sm:h-9 w-3/4 max-w-md rounded-lg bg-slate-200 dark:bg-white/[0.09] animate-pulse" />
            <div className="flex flex-wrap justify-center md:justify-start gap-1.5 sm:gap-2">
              <div className="h-7 w-16 rounded-lg bg-slate-200/80 dark:bg-white/[0.06] animate-pulse" />
              <div className="h-7 w-14 rounded-lg bg-slate-200/80 dark:bg-white/[0.06] animate-pulse" />
              <div className="h-7 w-14 rounded-lg bg-slate-200/80 dark:bg-white/[0.06] animate-pulse" />
              <div className="h-7 w-16 rounded-lg bg-slate-200/80 dark:bg-white/[0.06] animate-pulse" />
            </div>
            <div className="flex flex-wrap justify-center md:justify-start gap-2 pt-1">
              <div className="h-10 sm:h-11 w-36 sm:w-44 rounded-xl bg-[#E50914]/25 animate-pulse" />
              <div className="h-10 sm:h-11 w-24 sm:w-28 rounded-xl bg-slate-200 dark:bg-white/[0.07] animate-pulse" />
            </div>
            <div className="hidden sm:block h-14 w-full max-w-xl rounded-xl bg-slate-200/60 dark:bg-white/[0.04] animate-pulse" />
          </div>
        </div>

        {/* 16:9 Player Frame Skeleton (matches WebPlayerComingSoonNotice) */}
        <div className="max-w-6xl mx-auto rounded-2xl border border-slate-200 dark:border-white/10 bg-white dark:bg-[#0E1117]/90 p-3 sm:p-5 space-y-2.5 sm:space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <span className="w-1 h-4 sm:h-5 rounded-full bg-[#E50914]/80" />
              <div className="h-4 sm:h-5 w-24 rounded bg-slate-200 dark:bg-white/[0.08] animate-pulse" />
            </div>
            <div className="h-5 w-20 rounded-full bg-[#E50914]/15 animate-pulse" />
          </div>
          <div className="aspect-video w-full rounded-xl bg-slate-200/80 dark:bg-white/[0.05] animate-pulse" />
        </div>

        {/* Horizontal 2.5-Card Row Skeleton (Franchise / Similar) */}
        <div className="space-y-3">
          <div className="flex items-center gap-2">
            <span className="w-1 h-5 rounded-full bg-[#E50914]/80" />
            <div className="h-5 w-40 rounded-lg bg-slate-200 dark:bg-white/[0.08] animate-pulse" />
          </div>
          <div className="flex gap-2.5 sm:gap-4 overflow-hidden">
            {Array.from({ length: 5 }).map((_, idx) => (
              <div
                key={idx}
                className="w-[calc((100%-12px)/2.5)] sm:w-[170px] md:w-[200px] shrink-0 space-y-2"
              >
                <div className="aspect-[2/3] w-full rounded-2xl bg-slate-200/80 dark:bg-white/[0.06] animate-pulse" />
                <div className="h-3.5 w-3/4 rounded bg-slate-200/80 dark:bg-white/[0.06] animate-pulse" />
              </div>
            ))}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div
      className={`flex flex-col items-center justify-center gap-3 py-12 px-4 text-center ${className}`}
      role="status"
      aria-live="polite"
    >
      <div className="relative flex items-center justify-center w-14 h-14">
        <span className="absolute inset-0 rounded-full border-[3px] border-slate-200 dark:border-white/10" />
        <span className="absolute inset-0 rounded-full border-[3px] border-[#E50914] border-t-transparent animate-spin" />
        <Image
          src="/logo-mediaplus-icon.png"
          alt="MediaPlus"
          width={28}
          height={28}
          unoptimized
          className="w-7 h-7 rounded-lg object-cover"
        />
      </div>
      {label ? (
        <p className="text-xs sm:text-sm font-medium text-text-secondary">{label}</p>
      ) : null}
    </div>
  );
}
