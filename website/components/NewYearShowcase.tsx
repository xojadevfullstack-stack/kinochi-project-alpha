"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { SnowflakeGlyph } from "./WinterAtmosphere";

interface TimeLeft {
  days: number;
  hours: number;
  minutes: number;
  seconds: number;
  celebrating: boolean;
  targetYear: number;
}

function computeTimeLeft(now: Date): TimeLeft {
  const year = now.getFullYear();
  if (now.getMonth() === 0 && now.getDate() <= 3) {
    return { days: 0, hours: 0, minutes: 0, seconds: 0, celebrating: true, targetYear: year };
  }
  const targetYear = year + 1;
  const diff = Math.max(0, new Date(targetYear, 0, 1, 0, 0, 0).getTime() - now.getTime());
  return {
    days: Math.floor(diff / (1000 * 60 * 60 * 24)),
    hours: Math.floor((diff / (1000 * 60 * 60)) % 24),
    minutes: Math.floor((diff / (1000 * 60)) % 60),
    seconds: Math.floor((diff / 1000) % 60),
    celebrating: diff === 0,
    targetYear,
  };
}

const pad2 = (n: number) => String(n).padStart(2, "0");

export function ChristmasTreeSvg({ className = "w-14 h-16" }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 76" fill="none" aria-hidden="true" className={className}>
      {/* Trunk */}
      <rect x="27" y="61" width="10" height="11" rx="2" fill="#475569" />
      {/* Pine layers */}
      <path d="M32 10L16 32H48L32 10Z" fill="#10B981" />
      <path d="M32 22L12 47H52L32 22Z" fill="#059669" />
      <path d="M32 34L8 62H56L32 34Z" fill="#047857" />
      {/* Snow dusting on branches */}
      <path d="M32 10L26 18.5C29 20 35 20 38 18.5L32 10Z" fill="#F8FAFC" opacity="0.92" />
      <path d="M20 43C23 41 26 42.5 29 41.5L25 36L20 43Z" fill="#E0F2FE" opacity="0.7" />
      <path d="M44 58C40 56 37 58 34 56.5L40 49L44 58Z" fill="#E0F2FE" opacity="0.7" />
      {/* Top Cinematic Red Star */}
      <path
        d="M32 2L34.3 6.8L39.5 7.5L35.7 11.2L36.6 16.4L32 13.9L27.4 16.4L28.3 11.2L24.5 7.5L29.7 6.8L32 2Z"
        fill="#E50914"
        stroke="#FFFFFF"
        strokeWidth="1"
      />
      {/* Twinkling ornaments */}
      <circle cx="27" cy="28" r="2.6" fill="#E50914" />
      <circle cx="37" cy="33" r="2.4" fill="#38BDF8" />
      <circle cx="22" cy="43" r="2.8" fill="#E0F2FE" />
      <circle cx="34" cy="45" r="2.7" fill="#E50914" />
      <circle cx="43" cy="54" r="2.8" fill="#38BDF8" />
      <circle cx="20" cy="56" r="2.6" fill="#E50914" />
    </svg>
  );
}

export function SnowmanSvg({ className = "w-12 h-14" }: { className?: string }) {
  return (
    <svg viewBox="0 0 56 68" fill="none" aria-hidden="true" className={className}>
      {/* Hat */}
      <path d="M18 17C18 11 22 7 28 7C34 7 38 11 38 17H18Z" fill="#E50914" />
      <rect x="15" y="16" width="26" height="4" rx="2" fill="#FFFFFF" />
      <circle cx="28" cy="6" r="3" fill="#FFFFFF" />
      {/* Head & Body */}
      <circle cx="28" cy="26" r="9.5" fill="#F8FAFC" stroke="#CBD5E1" strokeWidth="1.2" />
      <circle cx="28" cy="47" r="14" fill="#F8FAFC" stroke="#CBD5E1" strokeWidth="1.2" />
      {/* Eyes & Carrot-Red Nose */}
      <circle cx="24.5" cy="24.5" r="1.4" fill="#0F172A" />
      <circle cx="31.5" cy="24.5" r="1.4" fill="#0F172A" />
      <path d="M28 26.5L35 28L28 29.5V26.5Z" fill="#EF4444" />
      {/* Red Scarf */}
      <rect x="19" y="33.5" width="18" height="4.5" rx="2.2" fill="#E50914" />
      <path d="M31 36L35 46L30 47L27 37Z" fill="#B80710" />
      {/* Coal Buttons */}
      <circle cx="28" cy="44" r="1.6" fill="#0F172A" />
      <circle cx="28" cy="50" r="1.6" fill="#0F172A" />
      {/* Twig Arms */}
      <path d="M15 44L6 38M10 40L8 35" stroke="#64748B" strokeWidth="2" strokeLinecap="round" />
      <path d="M41 44L50 37M46 40L49 34" stroke="#64748B" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}

export function GiftBoxesSvg({ className = "w-12 h-11" }: { className?: string }) {
  return (
    <svg viewBox="0 0 60 52" fill="none" aria-hidden="true" className={className}>
      {/* Back Ice-Blue Gift */}
      <rect x="28" y="18" width="24" height="24" rx="3" fill="#0284C7" />
      <rect x="26" y="14" width="28" height="6" rx="2" fill="#38BDF8" />
      <rect x="38" y="14" width="4" height="28" fill="#E50914" />
      <path d="M40 14C36 8 31 10 34 14M40 14C44 8 49 10 46 14" stroke="#E50914" strokeWidth="2.2" strokeLinecap="round" />
      {/* Front Crimson Red Gift */}
      <rect x="7" y="25" width="26" height="22" rx="3" fill="#E50914" />
      <rect x="5" y="21" width="30" height="6" rx="2" fill="#EF4444" />
      <rect x="18" y="21" width="4" height="26" fill="#F8FAFC" />
      <path d="M20 21C16 15 11 17 14 21M20 21C24 15 29 17 26 21" stroke="#F8FAFC" strokeWidth="2.2" strokeLinecap="round" />
    </svg>
  );
}

export function HangingOrnaments() {
  const baubles = [
    { left: "5%", cordH: "h-2.5 sm:h-4", color: "bg-[#E50914]", ring: "border-white/70", delay: "0s", mobileHide: false },
    { left: "26%", cordH: "h-6", color: "bg-sky-400", ring: "border-white/80", delay: "0.6s", mobileHide: true },
    { left: "74%", cordH: "h-5", color: "bg-emerald-500", ring: "border-white/70", delay: "1.1s", mobileHide: true },
    { left: "94%", cordH: "h-2.5 sm:h-3.5", color: "bg-[#E50914]", ring: "border-sky-200", delay: "0.3s", mobileHide: false },
  ];

  return (
    <div aria-hidden="true" className="pointer-events-none absolute inset-x-0 top-0 z-10 overflow-hidden">
      {baubles.map((b, idx) => (
        <div
          key={idx}
          style={{ left: b.left, animationDelay: b.delay }}
          className={`winter-sway origin-top absolute top-0 flex-col items-center ${b.mobileHide ? "hidden sm:flex" : "flex"}`}
        >
          <span className={`w-px ${b.cordH} bg-slate-400/55 dark:bg-sky-100/45`} />
          <span className={`w-2.5 h-2.5 sm:w-3.5 sm:h-3.5 rounded-full ${b.color} border ${b.ring} shadow-[0_2px_8px_rgba(229,9,20,0.45)] flex items-center justify-center`}>
            <span className="w-0.5 h-0.5 sm:w-1 sm:h-1 rounded-full bg-white/80 -translate-x-0.5 -translate-y-0.5" />
          </span>
        </div>
      ))}
    </div>
  );
}

export default function NewYearShowcase({
  compact = false,
  className = "",
}: {
  compact?: boolean;
  className?: string;
}) {
  const [timeLeft, setTimeLeft] = useState<TimeLeft | null>(null);
  const [festiveBurst, setFestiveBurst] = useState(false);

  useEffect(() => {
    setTimeLeft(computeTimeLeft(new Date()));
    const timer = setInterval(() => {
      setTimeLeft(computeTimeLeft(new Date()));
    }, 1000);
    return () => clearInterval(timer);
  }, []);

  const triggerBurst = () => {
    setFestiveBurst(true);
    setTimeout(() => setFestiveBurst(false), 1800);
  };

  if (compact) {
    return (
      <div className={`${className || "winter-sidebar-frost"} relative overflow-hidden rounded-xl p-2.5 border border-sky-400/35 dark:border-sky-200/20 bg-gradient-to-br from-emerald-500/10 via-sky-500/10 to-[#E50914]/10 dark:from-emerald-950/40 dark:via-[#111521] dark:to-[#E50914]/15`}>
        <div className="flex items-center justify-between gap-2 mb-1.5">
          <div className="flex items-center gap-1.5 min-w-0">
            <ChristmasTreeSvg className="w-6 h-7 shrink-0" />
            <div className="min-w-0">
              <div className="text-[11px] font-extrabold text-slate-900 dark:text-white truncate">
                Yangi yil {timeLeft ? timeLeft.targetYear : 2027}
              </div>
              <div className="text-[9.5px] font-medium text-sky-700 dark:text-sky-200 truncate">
                {timeLeft?.celebrating ? "Bayram muborak!" : "Yangi yilgacha:"}
              </div>
            </div>
          </div>
          <SnowmanSvg className="w-6 h-7 shrink-0" />
        </div>

        <div className="grid grid-cols-4 gap-1 text-center mb-2">
          {[
            { v: timeLeft ? pad2(timeLeft.days) : "--", l: "kun" },
            { v: timeLeft ? pad2(timeLeft.hours) : "--", l: "soat" },
            { v: timeLeft ? pad2(timeLeft.minutes) : "--", l: "daq" },
            { v: timeLeft ? pad2(timeLeft.seconds) : "--", l: "son" },
          ].map((unit) => (
            <div
              key={unit.l}
              className="rounded-lg py-0.5 bg-white/80 dark:bg-black/40 border border-slate-200/80 dark:border-white/10"
            >
              <div className="font-mono text-[11px] font-black text-slate-900 dark:text-white tabular-nums leading-none">
                {unit.v}
              </div>
              <div className="text-[8.5px] text-slate-500 dark:text-slate-400 mt-0.5">{unit.l}</div>
            </div>
          ))}
        </div>

        <Link
          href="/collections"
          className="w-full flex items-center justify-center gap-1.5 py-1.5 px-2 rounded-lg bg-[#E50914] hover:bg-[#B80710] text-white text-[11px] font-bold transition shadow-sm"
        >
          <span className="material-symbols-outlined text-[14px]">featured_seasonal_and_gifts</span>
          <span>Bayram to&apos;plamlari</span>
        </Link>
      </div>
    );
  }

  const renderGiftAction = (isMobileCompact: boolean) => (
    <div className={`items-center shrink-0 ${isMobileCompact ? "flex md:hidden gap-1.5" : "hidden md:flex gap-2.5"}`}>
      <button
        type="button"
        onClick={triggerBurst}
        title="Bayram kayfiyati!"
        className={`relative p-0.5 sm:p-1 rounded-xl transition-transform cursor-pointer hover:scale-110 active:scale-95 ${
          festiveBurst ? "scale-110" : ""
        }`}
        aria-label="Sovg'alar animatsiyasi"
      >
        <GiftBoxesSvg className={`${isMobileCompact ? "w-8 h-7" : "w-12 h-11"} drop-shadow-[0_4px_10px_rgba(229,9,20,0.28)]`} />
        {festiveBurst && (
          <span className="pointer-events-none absolute -top-2 left-1/2 -translate-x-1/2 px-2 py-0.5 rounded-full bg-[#E50914] text-white text-[9px] sm:text-[10px] font-bold whitespace-nowrap shadow">
            Bayram muborak!
          </span>
        )}
      </button>
      <Link
        href="/collections"
        className={`inline-flex items-center gap-1 rounded-xl bg-[#E50914] hover:bg-[#B80710] text-white font-bold transition shadow-md shadow-[#E50914]/25 active:scale-95 ${
          isMobileCompact ? "px-2.5 py-1.5 text-[11px]" : "px-3.5 py-2 text-xs gap-1.5"
        }`}
      >
        {!isMobileCompact && (
          <span className="material-symbols-outlined text-[16px]">featured_seasonal_and_gifts</span>
        )}
        <span>To&apos;plamlar</span>
      </Link>
    </div>
  );

  return (
    <section
      aria-label="Yangi yil bayram kayfiyati"
      className="max-w-container-max mx-auto px-gutter mt-1 sm:mt-2 mb-2.5 sm:mb-4"
    >
      <div className="relative overflow-hidden rounded-2xl border border-sky-400/35 dark:border-sky-200/20 bg-gradient-to-r from-slate-100/95 via-sky-50/95 to-red-50/90 dark:from-[#0C121D] dark:via-[#12131B] dark:to-[#1B0D12] px-3 py-2 sm:px-6 sm:py-4 shadow-lg shadow-sky-950/5 dark:shadow-[0_12px_36px_rgba(0,0,0,0.45)]">
        <HangingOrnaments />

        {/* Subtle icy + red glow backdrop */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 opacity-80"
          style={{
            background:
              "radial-gradient(50% 100% at 15% 50%, rgba(16, 185, 129, 0.12) 0%, transparent 70%), radial-gradient(45% 100% at 88% 50%, rgba(229, 9, 20, 0.14) 0%, transparent 70%)",
          }}
        />

        <div className="relative z-10 flex flex-col md:flex-row items-center justify-between gap-2 sm:gap-5 pt-0.5 sm:pt-1">
          {/* Top / Left: Archa + Qorbola + Title (+ compact mobile Gift/CTA) */}
          <div className="flex items-center justify-between gap-2 w-full md:w-auto min-w-0">
            <div className="flex items-center gap-2 sm:gap-4 min-w-0">
              <div className="flex items-end -space-x-2 shrink-0">
                <ChristmasTreeSvg className="w-8 h-9 sm:w-14 sm:h-16 drop-shadow-[0_4px_10px_rgba(16,185,129,0.28)]" />
                <SnowmanSvg className="w-7 h-8 sm:w-12 sm:h-14 drop-shadow-[0_4px_8px_rgba(56,189,248,0.25)]" />
              </div>
              <div className="min-w-0 text-left">
                <div className="hidden sm:inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-[#E50914]/15 dark:bg-[#E50914]/20 border border-[#E50914]/30 text-[#D20A13] dark:text-red-300 text-[10px] font-bold uppercase tracking-wider mb-1">
                  <SnowflakeGlyph className="w-3 h-3" />
                  <span>Yangi yil kayfiyati</span>
                </div>
                <h2 className="font-heading text-xs sm:text-lg font-extrabold text-slate-900 dark:text-white leading-tight truncate">
                  {timeLeft?.celebrating ? (
                    `Yangi ${timeLeft.targetYear}-yil muborak!`
                  ) : (
                    <>
                      <span className="sm:hidden">Yangi yil {timeLeft ? timeLeft.targetYear : 2027}</span>
                      <span className="hidden sm:inline">Yangi {timeLeft ? timeLeft.targetYear : 2027}-yilgacha</span>
                    </>
                  )}
                </h2>
                <p className="hidden sm:block text-xs text-slate-600 dark:text-slate-300 line-clamp-1">
                  Bayramona filmlar va qishki marafon uchun saralangan to&apos;plamlar
                </p>
              </div>
            </div>
            {renderGiftAction(true)}
          </div>

          {/* Center: Live Countdown */}
          <div className="flex items-center justify-center gap-1 sm:gap-2 shrink-0 w-full md:w-auto">
            {[
              { value: timeLeft ? pad2(timeLeft.days) : "--", label: "Kun" },
              { value: timeLeft ? pad2(timeLeft.hours) : "--", label: "Soat" },
              { value: timeLeft ? pad2(timeLeft.minutes) : "--", label: "Daqiqa" },
              { value: timeLeft ? pad2(timeLeft.seconds) : "--", label: "Soniya" },
            ].map((block, idx) => (
              <div key={block.label} className="flex items-center gap-1 sm:gap-2">
                <div className="min-w-[38px] sm:min-w-[54px] px-1.5 py-1 sm:px-2 sm:py-1.5 rounded-lg sm:rounded-xl bg-white/90 dark:bg-black/45 border border-sky-300/60 dark:border-white/15 text-center shadow-sm">
                  <div className="font-mono text-xs sm:text-xl font-black text-slate-900 dark:text-white tabular-nums leading-none">
                    {block.value}
                  </div>
                  <div className="text-[8px] sm:text-[10px] font-semibold uppercase tracking-wider text-slate-500 dark:text-sky-200/80 mt-0.5">
                    {block.label}
                  </div>
                </div>
                {idx < 3 && (
                  <span className="font-bold text-xs sm:text-sm text-[#E50914] select-none">:</span>
                )}
              </div>
            ))}
          </div>

          {/* Desktop Right: Gifts + Collections CTA */}
          {renderGiftAction(false)}
        </div>
      </div>
    </section>
  );
}
