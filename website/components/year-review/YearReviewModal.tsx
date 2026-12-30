"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { buildYearReviewShareText } from "./yearReviewHelpers.mjs";

export interface YearReviewCategory {
  key: string;
  label: string;
  icon: string;
  count: number;
}

export interface YearReviewGenre {
  name: string;
  pct: number;
}

export interface YearReviewMonth {
  m: string;
  v: number;
}

export interface YearReviewTopMovie {
  title: string;
  year: number | null;
  imdb: string;
}

export interface YearReviewPersonal {
  user_name: string | null;
  total_items: number;
  movies_count: number;
  episodes_count: number;
  min_hours: number;
  categories: YearReviewCategory[];
  persona: string;
  genres: YearReviewGenre[];
  months: YearReviewMonth[];
  peak_month_label: string;
  active_window: string;
  active_window_sub: string;
  marathon_day: string;
  marathon_sub: string;
  top_movie: YearReviewTopMovie | null;
  reviews_count: number;
  achievements_count: number;
  requests_done: number;
  joined_date: string;
  achievements: string[];
}

export interface YearReviewPlatformTop {
  pos: number;
  title: string;
  meta: string;
  rating: string | null;
}

export interface YearReviewPlatform {
  added_total: number;
  added_breakdown: string;
  top3: YearReviewPlatformTop[];
}

export interface YearReviewPayload {
  year: number;
  unlocked: boolean;
  auto_open: boolean;
  mode: "locked" | "guest" | "personal";
  unlock_at: string;
  window_end: string;
  platform: YearReviewPlatform | null;
  personal: YearReviewPersonal | null;
}

interface SlideDef {
  id: string;
  fireworks: "big" | "soft";
}

function easeOutExpo(t: number): number {
  return t === 1 ? 1 : 1 - Math.pow(2, -10 * t);
}

function AnimatedCounter({ target, active }: { target: number; active: boolean }) {
  const [val, setVal] = useState(0);

  useEffect(() => {
    if (!active) {
      setVal(0);
      return;
    }
    const reduced =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduced) {
      setVal(target);
      return;
    }
    const duration = 900;
    const start = performance.now();
    let raf = 0;
    const tick = (now: number) => {
      const p = Math.min((now - start) / duration, 1);
      setVal(Math.round(target * easeOutExpo(p)));
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [target, active]);

  return <>{val}</>;
}

const FW_COLORS = ["#E50914", "#FF3B47", "#FF6B72", "#FFFFFF", "#E4E4E7", "#FDA4AF"];

export default function YearReviewModal({
  data,
  onComplete,
}: {
  data: YearReviewPayload;
  onComplete: () => void;
}) {
  const isPersonal = data.mode === "personal" && Boolean(data.personal);
  const personal = data.personal;
  const platform = data.platform ?? { added_total: 0, added_breakdown: "", top3: [] };
  const year = data.year || 2026;
  const nextYear = year + 1;

  const slides: SlideDef[] = useMemo(() => {
    if (!isPersonal) {
      return [
        { id: "intro", fireworks: "big" },
        { id: "platform", fireworks: "soft" },
        { id: "summary", fireworks: "big" },
      ];
    }
    return [
      { id: "intro", fireworks: "big" },
      { id: "total", fireworks: "soft" },
      { id: "categories", fireworks: "soft" },
      { id: "genres", fireworks: "soft" },
      { id: "habits", fireworks: "soft" },
      { id: "highlights", fireworks: "soft" },
      { id: "platform", fireworks: "soft" },
      { id: "summary", fireworks: "big" },
    ];
  }, [isPersonal]);

  const [currentIndex, setCurrentIndex] = useState(0);
  const [closing, setClosing] = useState(false);
  const [nudging, setNudging] = useState(false);
  const [rolling, setRolling] = useState(false);
  const [popped, setPopped] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [dragOffsetPx, setDragOffsetPx] = useState(0);
  const [dragging, setDragging] = useState(false);

  const dragStartRef = useRef<number | null>(null);
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const fwModeRef = useRef<"big" | "soft">("big");
  const launchSalvoRef = useRef<(n?: number) => void>(() => {});
  const toastTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    toastTimerRef.current = setTimeout(() => setToast(null), 2200);
  }, []);

  const nudgeLock = useCallback(() => {
    setNudging(false);
    requestAnimationFrame(() => {
      setNudging(true);
      setTimeout(() => setNudging(false), 450);
    });
    showToast("Avval sarhisobni oxirigacha ko‘rib chiqing");
  }, [showToast]);

  const completeReview = useCallback(() => {
    if (closing) return;
    setClosing(true);
    setTimeout(() => onComplete(), 420);
  }, [closing, onComplete]);

  const nextSlide = useCallback(() => {
    if (currentIndex >= slides.length - 1) {
      completeReview();
      return;
    }
    setCurrentIndex((i) => Math.min(i + 1, slides.length - 1));
  }, [currentIndex, slides.length, completeReview]);

  const prevSlide = useCallback(() => {
    setCurrentIndex((i) => Math.max(i - 1, 0));
  }, []);

  // Lock page scroll underneath while modal is open
  useEffect(() => {
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = prevOverflow;
      if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    };
  }, []);

  // Keyboard navigation + Escape lock
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        nudgeLock();
      } else if (e.key === "ArrowRight" || e.key === " ") {
        e.preventDefault();
        nextSlide();
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        prevSlide();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [nudgeLock, nextSlide, prevSlide]);

  // 2026 -> 2027 odometer roll on first slide
  useEffect(() => {
    if (slides[currentIndex]?.id !== "intro") return;
    setRolling(false);
    setPopped(false);
    const t1 = setTimeout(() => setRolling(true), 320);
    const t2 = setTimeout(() => {
      setPopped(true);
      launchSalvoRef.current(4);
    }, 1900);
    return () => {
      clearTimeout(t1);
      clearTimeout(t2);
    };
  }, [currentIndex, slides]);

  // Update fireworks intensity per slide
  useEffect(() => {
    const active = slides[currentIndex];
    if (!active) return;
    fwModeRef.current = active.fireworks;
    if (active.fireworks === "big") {
      launchSalvoRef.current(currentIndex === slides.length - 1 ? 5 : 4);
    }
  }, [currentIndex, slides]);

  // Canvas 2D fireworks (respects prefers-reduced-motion)
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduced) return;

    type Rocket = { x: number; y: number; vx: number; vy: number; targetY: number; color: string; trail: { x: number; y: number }[] };
    type Spark = { x: number; y: number; vx: number; vy: number; alpha: number; decay: number; size: number; color: string };
    type Ember = { x: number; y: number; r: number; vy: number; vx: number; a: number; red: boolean };

    let cw = 0;
    let ch = 0;
    const rockets: Rocket[] = [];
    const sparks: Spark[] = [];
    let embers: Ember[] = [];
    let rafId = 0;
    let lastAuto = 0;
    const timers: ReturnType<typeof setTimeout>[] = [];

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      cw = window.innerWidth;
      ch = window.innerHeight;
      canvas.width = Math.floor(cw * dpr);
      canvas.height = Math.floor(ch * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      embers = Array.from({ length: 34 }, () => ({
        x: Math.random() * cw,
        y: Math.random() * ch,
        r: Math.random() * 1.8 + 0.5,
        vy: Math.random() * 0.45 + 0.15,
        vx: (Math.random() - 0.5) * 0.25,
        a: Math.random() * 0.45 + 0.12,
        red: Math.random() < 0.3,
      }));
    };

    const spawnRocket = (xRatio: number | null = null) => {
      rockets.push({
        x: xRatio !== null ? cw * xRatio : cw * (0.12 + Math.random() * 0.76),
        y: ch + 12,
        vx: (Math.random() - 0.5) * 1.4,
        vy: -(8.5 + Math.random() * 3.8),
        targetY: ch * (0.14 + Math.random() * 0.30),
        color: FW_COLORS[Math.floor(Math.random() * FW_COLORS.length)],
        trail: [],
      });
    };

    const explode = (x: number, y: number, baseColor: string) => {
      const count = 42 + Math.floor(Math.random() * 24);
      const secondary = Math.random() < 0.45 ? "#FFFFFF" : "#E50914";
      for (let i = 0; i < count; i++) {
        const angle = (Math.PI * 2 * i) / count + (Math.random() - 0.5) * 0.14;
        const speed = 1.8 + Math.random() * 4.4;
        sparks.push({
          x,
          y,
          vx: Math.cos(angle) * speed,
          vy: Math.sin(angle) * speed,
          alpha: 1,
          decay: 0.011 + Math.random() * 0.012,
          size: 1.5 + Math.random() * 1.9,
          color: Math.random() < 0.72 ? baseColor : secondary,
        });
      }
    };

    launchSalvoRef.current = (n = 3) => {
      for (let i = 0; i < n; i++) {
        const t = setTimeout(() => {
          const side = i % 2 === 0 ? 0.12 + Math.random() * 0.22 : 0.66 + Math.random() * 0.22;
          spawnRocket(cw < 520 ? null : side);
        }, i * 240);
        timers.push(t);
      }
    };

    const tick = (now: number) => {
      ctx.clearRect(0, 0, cw, ch);
      for (const em of embers) {
        em.y += em.vy;
        em.x += em.vx;
        if (em.y > ch + 4) { em.y = -4; em.x = Math.random() * cw; }
        if (em.x < -4) em.x = cw + 4;
        if (em.x > cw + 4) em.x = -4;
        ctx.beginPath();
        ctx.arc(em.x, em.y, em.r, 0, Math.PI * 2);
        ctx.fillStyle = em.red ? `rgba(229,9,20,${em.a})` : `rgba(255,255,255,${em.a})`;
        ctx.fill();
      }

      const interval = fwModeRef.current === "big" ? 1350 : 4200;
      if (now - lastAuto > interval && rockets.length < 4 && sparks.length < 260) {
        lastAuto = now;
        const xBias = cw < 520 ? null : (Math.random() < 0.5 ? 0.10 + Math.random() * 0.18 : 0.72 + Math.random() * 0.18);
        spawnRocket(xBias);
      }

      for (let i = rockets.length - 1; i >= 0; i--) {
        const r = rockets[i];
        r.trail.push({ x: r.x, y: r.y });
        if (r.trail.length > 8) r.trail.shift();
        r.x += r.vx;
        r.y += r.vy;
        r.vy += 0.085;
        for (let t = 0; t < r.trail.length; t++) {
          const p = r.trail[t];
          ctx.beginPath();
          ctx.arc(p.x, p.y, 1.5 * (t / r.trail.length), 0, Math.PI * 2);
          ctx.fillStyle = `rgba(255,255,255,${(t / r.trail.length) * 0.55})`;
          ctx.fill();
        }
        ctx.beginPath();
        ctx.arc(r.x, r.y, 2.4, 0, Math.PI * 2);
        ctx.fillStyle = "#FFFFFF";
        ctx.fill();
        if (r.y <= r.targetY || r.vy >= -0.8) {
          explode(r.x, r.y, r.color);
          rockets.splice(i, 1);
        }
      }

      for (let i = sparks.length - 1; i >= 0; i--) {
        const s = sparks[i];
        s.x += s.vx;
        s.y += s.vy;
        s.vx *= 0.982;
        s.vy = s.vy * 0.982 + 0.055;
        s.alpha -= s.decay;
        if (s.alpha <= 0) {
          sparks.splice(i, 1);
          continue;
        }
        ctx.globalAlpha = s.alpha;
        ctx.beginPath();
        ctx.arc(s.x, s.y, s.size, 0, Math.PI * 2);
        ctx.fillStyle = s.color;
        ctx.fill();
      }
      ctx.globalAlpha = 1;
      rafId = requestAnimationFrame(tick);
    };

    resize();
    launchSalvoRef.current(4);
    rafId = requestAnimationFrame(tick);
    window.addEventListener("resize", resize);
    return () => {
      cancelAnimationFrame(rafId);
      timers.forEach(clearTimeout);
      window.removeEventListener("resize", resize);
    };
  }, []);

  // Touch/Mouse Swipe
  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.pointerType === "mouse" && e.button !== 0) return;
    if ((e.target as HTMLElement).closest("button")) return;
    dragStartRef.current = e.clientX;
    setDragging(true);
    setDragOffsetPx(0);
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!dragging || dragStartRef.current === null) return;
    const dx = e.clientX - dragStartRef.current;
    const resistance =
      (currentIndex === 0 && dx > 0) || (currentIndex === slides.length - 1 && dx < 0) ? 0.25 : 1;
    setDragOffsetPx(dx * resistance);
  };

  const handlePointerEnd = () => {
    if (!dragging) return;
    const dx = dragOffsetPx;
    setDragging(false);
    setDragOffsetPx(0);
    dragStartRef.current = null;
    if (dx < -55) nextSlide();
    else if (dx > 55) prevSlide();
  };

  const handleShare = () => {
    const text = buildYearReviewShareText(data);
    if (navigator.share) {
      navigator.share({ title: `MediaPlus — ${year}-yil sarhisobi`, text }).catch(() => {});
    } else if (navigator.clipboard) {
      navigator.clipboard.writeText(text).then(() => showToast("Matn nusxalandi!"));
    } else {
      showToast("Ulashish tayyor!");
    }
  };

  const handleDownloadPng = () => {
    const c = document.createElement("canvas");
    c.width = 1080;
    c.height = 1920;
    const ctx = c.getContext("2d");
    if (!ctx) return;

    const bg = ctx.createLinearGradient(0, 0, 1080, 1920);
    bg.addColorStop(0, "#190709");
    bg.addColorStop(0.45, "#09090B");
    bg.addColorStop(1, "#140A0C");
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, 1080, 1920);

    const glow = ctx.createRadialGradient(540, 420, 40, 540, 420, 620);
    glow.addColorStop(0, "rgba(229,9,20,0.42)");
    glow.addColorStop(1, "rgba(229,9,20,0)");
    ctx.fillStyle = glow;
    ctx.fillRect(0, 0, 1080, 1100);

    ctx.strokeStyle = "rgba(229,9,20,0.45)";
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.roundRect(72, 110, 936, 1700, 48);
    ctx.stroke();

    ctx.fillStyle = "#FFFFFF";
    ctx.font = "900 54px Outfit, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("MediaPlus", 540, 260);
    ctx.fillStyle = "#FF6B72";
    ctx.font = "800 32px Inter, sans-serif";
    ctx.fillText(`${year}-YIL SARHISOBI`, 540, 340);
    ctx.fillStyle = "#FFFFFF";
    ctx.font = "900 132px Outfit, sans-serif";
    ctx.fillText(`${year} → ${nextYear}`, 540, 530);

    if (isPersonal && personal) {
      ctx.fillStyle = "#E50914";
      ctx.font = "900 190px Outfit, sans-serif";
      ctx.fillText(String(personal.total_items), 540, 810);
      ctx.fillStyle = "#E4E4E7";
      ctx.font = "700 40px Inter, sans-serif";
      ctx.fillText("ta kino va qism tomosha qilindi", 540, 885);

      const rows = [
        ...personal.categories.map((cat, idx) => [
          idx === 0 ? `${cat.label} (TOP #1)` : cat.label,
          `${cat.count} ta`,
        ]),
        ["Taxminiy vaqt", `≈ ${personal.min_hours} soat`],
      ];
      rows.forEach((r, i) => {
        const y = 1040 + i * 96;
        ctx.fillStyle = "rgba(255,255,255,0.06)";
        ctx.beginPath();
        ctx.roundRect(140, y - 56, 800, 74, 20);
        ctx.fill();
        ctx.textAlign = "left";
        ctx.fillStyle = "#D4D4D8";
        ctx.font = "700 34px Inter, sans-serif";
        ctx.fillText(r[0], 180, y - 8);
        ctx.textAlign = "right";
        ctx.fillStyle = i === 0 ? "#E50914" : "#FFFFFF";
        ctx.font = "900 36px Outfit, sans-serif";
        ctx.fillText(r[1], 900, y - 8);
      });
    } else {
      ctx.fillStyle = "#E50914";
      ctx.font = "900 180px Outfit, sans-serif";
      ctx.fillText(`+${platform.added_total}`, 540, 860);
      ctx.fillStyle = "#E4E4E7";
      ctx.font = "700 38px Inter, sans-serif";
      ctx.fillText("yangi asar qo‘shildi", 540, 935);
    }

    ctx.textAlign = "center";
    ctx.fillStyle = "#FFFFFF";
    ctx.font = "800 48px Outfit, sans-serif";
    ctx.fillText(`Yangi ${nextYear}-yil muborak!`, 540, 1710);

    const link = document.createElement("a");
    link.download = `mediaplus-${year}-sarhisobi.png`;
    link.href = c.toDataURL("image/png");
    link.click();
    showToast("Rasm yuklab olindi!");
  };

  const viewportW = viewportRef.current?.clientWidth || 1;
  const trackTransform = `translate3d(${-currentIndex * 100 + (dragOffsetPx / viewportW) * 100}%, 0, 0)`;
  const maxCat = personal ? Math.max(...personal.categories.map((c) => c.count), 1) : 1;
  const maxMonth = personal ? Math.max(...personal.months.map((m) => m.v), 1) : 1;
  const topCat = personal?.categories?.[0];
  const isLast = currentIndex === slides.length - 1;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`${year}-yil sarhisobi`}
      onClick={(e) => {
        if (e.target === e.currentTarget) nudgeLock();
      }}
      className={`preserve-white fixed inset-0 z-[9999] flex flex-col items-center justify-center p-2 sm:p-4 bg-[#060608]/72 backdrop-blur-[22px] transition-opacity duration-500 ${
        closing ? "opacity-0 pointer-events-none" : "opacity-100"
      }`}
    >
      <style>{`
        @keyframes yrOrbFloat {
          from { transform: translate(-55%, 0) scale(1); }
          to { transform: translate(-45%, 24px) scale(1.12); }
        }
        @keyframes yrOdometerRoll {
          0%   { transform: translateY(0%); filter: blur(0px); }
          18%  { transform: translateY(-10%); filter: blur(0px); }
          55%  { filter: blur(2.4px); }
          82%  { filter: blur(0.6px); }
          94%  { transform: translateY(-92.2%); filter: blur(0px); }
          100% { transform: translateY(-91.666%); filter: blur(0px); }
        }
        @keyframes yrRingBurst {
          0% { opacity: 0.9; transform: scale(0.92); }
          100% { opacity: 0; transform: scale(1.22); }
        }
        @keyframes yrNudge {
          0%, 100% { transform: translateX(0); }
          22% { transform: translateX(-7px); }
          44% { transform: translateX(7px); }
          68% { transform: translateX(-4px); }
          86% { transform: translateX(4px); }
        }
        .yr-odometer-reel.is-rolling {
          animation: yrOdometerRoll 1.65s cubic-bezier(0.22, 1, 0.36, 1) forwards;
        }
        .yr-ring-pop { animation: yrRingBurst 0.95s cubic-bezier(0.16, 1, 0.3, 1) forwards; }
        .yr-lock-nudge { animation: yrNudge 0.42s ease; }
      `}</style>

      {/* Ambient Cinematic Red orbs */}
      <div
        aria-hidden="true"
        className="pointer-events-none fixed w-[420px] h-[420px] rounded-full blur-[90px] opacity-30 bg-[#E50914] -top-28 left-1/2"
        style={{ animation: "yrOrbFloat 10s ease-in-out infinite alternate" }}
      />
      <div
        aria-hidden="true"
        className="pointer-events-none fixed w-[340px] h-[340px] rounded-full blur-[90px] opacity-30 bg-[#991B1B] -bottom-24 right-[10%]"
        style={{ animation: "yrOrbFloat 10s -4s ease-in-out infinite alternate" }}
      />
      <canvas ref={canvasRef} className="pointer-events-none fixed inset-0 w-full h-full z-[1]" />

      {/* Modal Story Frame */}
      <div
        className={`relative z-10 w-full max-w-[430px] h-[min(760px,calc(100dvh-28px))] rounded-[28px] border border-white/10 shadow-[0_32px_80px_rgba(0,0,0,0.75)] overflow-hidden flex flex-col select-none text-white ${
          nudging ? "yr-lock-nudge" : ""
        }`}
        style={{
          background:
            "radial-gradient(120% 70% at 50% -10%, rgba(229,9,20,0.24) 0%, transparent 55%), radial-gradient(80% 50% at 90% 105%, rgba(229,9,20,0.14) 0%, transparent 60%), rgba(13,14,18,0.94)",
          touchAction: "pan-y",
        }}
      >
        {/* Top Progress & Meta */}
        <div className="px-4 pt-3.5 pb-2.5 shrink-0 z-20">
          <div className="flex gap-1.5 mb-3">
            {slides.map((s, idx) => (
              <button
                key={s.id}
                type="button"
                aria-label={`${idx + 1}-slayd`}
                onClick={() => setCurrentIndex(idx)}
                className="flex-1 h-[3px] rounded-full bg-white/15 overflow-hidden cursor-pointer border-0 p-0"
              >
                <span
                  className={`block h-full rounded-full bg-[#E50914] transition-all duration-300 ${
                    idx <= currentIndex ? "w-full shadow-[0_0_10px_rgba(229,9,20,0.7)]" : "w-0"
                  }`}
                />
              </button>
            ))}
          </div>
          <div className="flex items-center justify-between">
            <div className="inline-flex items-center gap-2 font-display font-extrabold text-[13px] text-white">
              <span className="w-[22px] h-[22px] rounded-[7px] bg-[#E50914] grid place-items-center text-[10px] shadow-[0_2px_10px_rgba(229,9,20,0.45)]">
                ▶
              </span>
              <span>{year}-yil sarhisobi</span>
            </div>
            <div className="inline-flex items-center gap-2 text-[11px] font-bold text-zinc-400">
              <span
                className={`px-2 py-1 rounded-full text-[10.5px] border ${
                  isLast
                    ? "bg-[#E50914]/15 border-[#E50914]/45 text-white"
                    : "bg-white/5 border-white/10 text-zinc-300"
                }`}
              >
                {isLast ? "✓ Tayyor" : "🔒 Oxirigacha"}
              </span>
              <span className="tabular-nums min-w-[28px] text-right">
                {currentIndex + 1}/{slides.length}
              </span>
            </div>
          </div>
        </div>

        {/* Swipe Viewport */}
        <div
          ref={viewportRef}
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerEnd}
          onPointerCancel={handlePointerEnd}
          className="relative flex-1 overflow-hidden"
        >
          <div
            className="flex h-full w-full"
            style={{
              transform: trackTransform,
              transition: dragging ? "none" : "transform 0.56s cubic-bezier(0.16, 1, 0.3, 1)",
            }}
          >
            {slides.map((s, idx) => {
              const active = idx === currentIndex;
              if (s.id === "intro") {
                return (
                  <div key={s.id} className="w-full shrink-0 h-full px-6 py-3 flex flex-col justify-center items-center text-center">
                    <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#E50914]/15 border border-[#E50914]/35 text-[#ff6b72] text-[10.5px] font-extrabold uppercase tracking-widest mb-4">
                      MediaPlus • Yangi yil
                    </span>
                    <div className="relative inline-flex items-center justify-center my-3 px-6 py-3.5 rounded-3xl bg-white/[0.03] border border-white/10 shadow-[0_0_60px_rgba(229,9,20,0.22)]">
                      {popped && (
                        <div className="pointer-events-none absolute -inset-3 rounded-[32px] border-2 border-[#E50914]/55 yr-ring-pop" />
                      )}
                      <div className="inline-flex items-center font-display text-[64px] sm:text-[74px] font-black leading-none tracking-[-0.04em] tabular-nums text-white">
                        <span>2</span><span>0</span><span>2</span>
                        <span className="inline-block h-[1em] overflow-hidden text-[#E50914] drop-shadow-[0_0_24px_rgba(229,9,20,0.65)]">
                          <span className={`yr-odometer-reel flex flex-col ${rolling ? "is-rolling" : ""}`}>
                            {["6","7","8","9","0","1","2","3","4","5","6","7"].map((digit, i) => (
                              <span key={i} className="h-[1em] flex items-center justify-center">{digit}</span>
                            ))}
                          </span>
                        </span>
                      </div>
                    </div>
                    <h1 className="font-display text-[28px] sm:text-[30px] font-black leading-[1.12] tracking-tight mt-2 mb-2.5 text-white">
                      {isPersonal && personal?.user_name ? `${personal.user_name}, ` : ""}
                      {year}-yil <span className="text-[#E50914]">sarhisobingiz</span> tayyor
                    </h1>
                    <p className="text-[13.5px] text-zinc-400 leading-relaxed">
                      {isPersonal
                        ? "Bir yil davomida ko‘rgan kinolaringiz, seriallaringiz, animelaringiz va yorqin odatlaringizni birga eslaymiz."
                        : `Yil davomida MediaPlus platformasida qo‘shilgan va eng ko‘p ko‘rilgan sara asarlarni ko‘rib chiqing.`}
                    </p>
                    <div className="flex flex-wrap justify-center gap-2 mt-5">
                      {["🎬 Kino", "📺 Serial", "⚡ Anime", "🎭 Dorama", "🎨 Multfilm"].map((chip) => (
                        <span key={chip} className="px-3 py-1.5 rounded-full bg-white/5 border border-white/10 text-[11.5px] font-semibold text-zinc-200">
                          {chip}
                        </span>
                      ))}
                    </div>
                  </div>
                );
              }

              if (s.id === "total" && personal) {
                return (
                  <div key={s.id} className="w-full shrink-0 h-full px-6 py-3 flex flex-col justify-center">
                    <span className="self-start px-3 py-1 rounded-full bg-[#E50914]/15 border border-[#E50914]/35 text-[#ff6b72] text-[10.5px] font-extrabold uppercase tracking-widest mb-3">
                      Umumiy natija
                    </span>
                    <h2 className="font-display text-[26px] font-black leading-tight mb-1.5 text-white">
                      {year}-yilda siz bilan <span className="text-[#E50914]">ajoyib</span> marafon o‘tdi
                    </h2>
                    <p className="text-[13px] text-zinc-400">Barcha ko‘rilgan media yozuvlaringiz bo‘yicha.</p>
                    <div className="my-4 p-6 rounded-[22px] border border-[#E50914]/35 text-center" style={{ background: "linear-gradient(155deg, rgba(229,9,20,0.2), rgba(18,19,23,0.92) 60%)" }}>
                      <div className="font-display text-[68px] font-black leading-none tabular-nums text-white">
                        <AnimatedCounter target={personal.total_items} active={active} />
                      </div>
                      <div className="text-[12.5px] font-bold text-rose-300 mt-2 tracking-wide">
                        TA KINO VA QISM TOMOSHA QILINDI
                      </div>
                    </div>
                    <div className="grid grid-cols-2 gap-2.5">
                      <div className="p-3.5 rounded-2xl bg-white/[0.04] border border-white/10">
                        <div className="font-display text-[28px] font-black tabular-nums text-white">
                          <AnimatedCounter target={personal.movies_count} active={active} />
                        </div>
                        <div className="text-[11.5px] text-zinc-400 mt-1">To‘liq kino</div>
                      </div>
                      <div className="p-3.5 rounded-2xl bg-white/[0.04] border border-white/10">
                        <div className="font-display text-[28px] font-black tabular-nums text-white">
                          <AnimatedCounter target={personal.episodes_count} active={active} />
                        </div>
                        <div className="text-[11.5px] text-zinc-400 mt-1">Serial & anime qismi</div>
                      </div>
                      <div className="col-span-2 p-3.5 rounded-2xl bg-white/[0.04] border border-white/10 flex items-center justify-between">
                        <div>
                          <div className="font-display text-[26px] font-black tabular-nums text-white">
                            ≈ <AnimatedCounter target={personal.min_hours} active={active} /> soat
                          </div>
                          <div className="text-[11.5px] text-zinc-400">Ekran qarshisida o‘tgan vaqt</div>
                        </div>
                        <span className="text-2xl">⏱</span>
                      </div>
                    </div>
                    <p className="text-[11px] text-zinc-500 mt-3">* Faqat bazada davomiyligi mavjud asarlardan hisoblanadi.</p>
                  </div>
                );
              }

              if (s.id === "categories" && personal) {
                return (
                  <div key={s.id} className="w-full shrink-0 h-full px-6 py-3 flex flex-col justify-center">
                    <span className="self-start px-3 py-1 rounded-full bg-[#E50914]/15 border border-[#E50914]/35 text-[#ff6b72] text-[10.5px] font-extrabold uppercase tracking-widest mb-3">
                      5 ta yo‘nalish
                    </span>
                    <h2 className="font-display text-[26px] font-black leading-tight mb-1.5 text-white">
                      Eng ko‘p <span className="text-[#E50914]">{topCat?.label || "Kinolar"}</span> ko‘rgansiz
                    </h2>
                    <p className="text-[13px] text-zinc-400 mb-4">Har bir yo‘nalish bo‘yicha {year}-yildagi ulushingiz.</p>
                    <div className="flex flex-col gap-2.5">
                      {personal.categories.map((c, cIdx) => {
                        const pct = personal.total_items > 0 ? Math.round((c.count / personal.total_items) * 100) : 0;
                        const w = active ? `${Math.round((c.count / maxCat) * 100)}%` : "0%";
                        const isTop = cIdx === 0;
                        return (
                          <div
                            key={c.key}
                            className={`px-3.5 py-2.5 rounded-[15px] border ${
                              isTop
                                ? "border-[#E50914]/45 shadow-[0_10px_28px_rgba(229,9,20,0.16)]"
                                : "border-white/10 bg-white/[0.035]"
                            }`}
                            style={isTop ? { background: "linear-gradient(90deg, rgba(229,9,20,0.18), rgba(255,255,255,0.04))" } : undefined}
                          >
                            <div className="flex items-center justify-between text-[13.5px] font-bold mb-1.5 text-white">
                              <span className="inline-flex items-center gap-2">
                                {c.icon} {c.label}
                                {isTop && (
                                  <span className="px-1.5 py-0.5 rounded-full bg-[#E50914] text-white text-[9.5px] font-extrabold uppercase">
                                    TOP #1
                                  </span>
                                )}
                              </span>
                              <span className="font-display text-[16px] font-black tabular-nums">
                                <AnimatedCounter target={c.count} active={active} />
                                <small className="font-sans text-[11px] font-semibold text-zinc-400 ml-1.5">{pct}%</small>
                              </span>
                            </div>
                            <div className="h-[7px] rounded-full bg-white/10 overflow-hidden">
                              <div
                                className="h-full rounded-full transition-all duration-1000"
                                style={{
                                  width: w,
                                  background: isTop ? "linear-gradient(90deg,#B80710,#E50914,#FF4D58)" : "rgba(255,255,255,0.65)",
                                }}
                              />
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                );
              }

              if (s.id === "genres" && personal) {
                const maxG = Math.max(...personal.genres.map((g) => g.pct), 1);
                return (
                  <div key={s.id} className="w-full shrink-0 h-full px-6 py-3 flex flex-col justify-center">
                    <span className="self-start px-3 py-1 rounded-full bg-[#E50914]/15 border border-[#E50914]/35 text-[#ff6b72] text-[10.5px] font-extrabold uppercase tracking-widest mb-3">
                      Sevimli janrlar
                    </span>
                    <h2 className="font-display text-[26px] font-black leading-tight mb-3 text-white">
                      Sizning kino <span className="text-[#E50914]">didingiz</span>
                    </h2>
                    <div className="p-4 rounded-[18px] border border-[#E50914]/35 mb-4" style={{ background: "linear-gradient(135deg, rgba(229,9,20,0.22), rgba(18,19,23,0.94))" }}>
                      <div className="text-[10.5px] font-extrabold uppercase tracking-widest text-[#ff858b] mb-1">
                        {year}-yil qiyofangiz
                      </div>
                      <div className="font-display text-[21px] font-black text-white">{personal.persona}</div>
                    </div>
                    <div className="flex flex-col gap-2.5">
                      {personal.genres.length > 0 ? (
                        personal.genres.map((g, gi) => (
                          <div key={g.name} className="grid grid-cols-[28px_1fr_38px] items-center gap-2.5">
                            <div
                              className={`w-7 h-7 rounded-[9px] grid place-items-center font-display text-[13px] font-black ${
                                gi === 0 ? "bg-[#E50914] text-white shadow-[0_4px_14px_rgba(229,9,20,0.45)]" : "bg-white/5 border border-white/10 text-zinc-200"
                              }`}
                            >
                              {gi + 1}
                            </div>
                            <div>
                              <div className="text-[13px] font-bold text-white mb-1">{g.name}</div>
                              <div className="h-[7px] rounded-full bg-white/10 overflow-hidden">
                                <div
                                  className="h-full rounded-full transition-all duration-1000"
                                  style={{
                                    width: active ? `${Math.round((g.pct / maxG) * 100)}%` : "0%",
                                    background: gi === 0 ? "#E50914" : "rgba(255,255,255,0.65)",
                                  }}
                                />
                              </div>
                            </div>
                            <div className={`font-display text-[14px] font-extrabold text-right tabular-nums ${gi === 0 ? "text-white" : "text-zinc-400"}`}>
                              {g.pct}%
                            </div>
                          </div>
                        ))
                      ) : (
                        <p className="text-[13px] text-zinc-400">Janr statistikasi hali shakllanmoqda.</p>
                      )}
                    </div>
                  </div>
                );
              }

              if (s.id === "habits" && personal) {
                return (
                  <div key={s.id} className="w-full shrink-0 h-full px-6 py-3 flex flex-col justify-center">
                    <span className="self-start px-3 py-1 rounded-full bg-[#E50914]/15 border border-[#E50914]/35 text-[#ff6b72] text-[10.5px] font-extrabold uppercase tracking-widest mb-3">
                      Tomosha odatlari
                    </span>
                    <h2 className="font-display text-[26px] font-black leading-tight mb-3 text-white">
                      Qachon <span className="text-[#E50914]">faolroq</span> bo‘ldingiz?
                    </h2>
                    <div className="p-4 rounded-[18px] bg-white/[0.035] border border-white/10 mb-3">
                      <div className="flex justify-between items-center text-[12px] text-zinc-400 font-semibold mb-3">
                        <span>12 oylik faollik</span>
                        <strong className="text-white">{personal.peak_month_label}</strong>
                      </div>
                      <div className="h-[112px] grid grid-cols-12 gap-1 items-end">
                        {personal.months.map((m, mi) => {
                          const isPeak = m.v === maxMonth && m.v > 0;
                          const h = active ? `${Math.max(4, Math.round((m.v / maxMonth) * 100))}%` : "4%";
                          return (
                            <div key={mi} className="h-full flex flex-col items-center justify-end gap-1.5">
                              <div
                                className="w-full rounded-t-md rounded-b-sm transition-all duration-700"
                                style={{
                                  height: h,
                                  background: isPeak ? "linear-gradient(180deg,#FF4D58,#E50914)" : "rgba(255,255,255,0.2)",
                                  boxShadow: isPeak ? "0 0 14px rgba(229,9,20,0.6)" : "none",
                                }}
                              />
                              <span className={`text-[9.5px] font-bold ${isPeak ? "text-white" : "text-zinc-500"}`}>{m.m}</span>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                    <div className="p-3.5 rounded-2xl bg-white/[0.04] border border-white/10 flex items-center gap-3 mb-2.5">
                      <div className="w-10 h-10 rounded-xl bg-[#E50914]/15 border border-[#E50914]/30 grid place-items-center text-lg shrink-0">🌙</div>
                      <div>
                        <h4 className="text-[13.5px] font-extrabold text-white">{personal.active_window}</h4>
                        <p className="text-[12px] text-zinc-400">{personal.active_window_sub}</p>
                      </div>
                    </div>
                    <div className="p-3.5 rounded-2xl bg-white/[0.04] border border-white/10 flex items-center gap-3">
                      <div className="w-10 h-10 rounded-xl bg-[#E50914]/15 border border-[#E50914]/30 grid place-items-center text-lg shrink-0">🔥</div>
                      <div>
                        <h4 className="text-[13.5px] font-extrabold text-white">Marafon kuni: {personal.marathon_day}</h4>
                        <p className="text-[12px] text-zinc-400">{personal.marathon_sub}</p>
                      </div>
                    </div>
                  </div>
                );
              }

              if (s.id === "highlights" && personal) {
                return (
                  <div key={s.id} className="w-full shrink-0 h-full px-6 py-3 flex flex-col justify-center">
                    <span className="self-start px-3 py-1 rounded-full bg-[#E50914]/15 border border-[#E50914]/35 text-[#ff6b72] text-[10.5px] font-extrabold uppercase tracking-widest mb-3">
                      Yorqin lahzalar
                    </span>
                    <h2 className="font-display text-[26px] font-black leading-tight mb-3 text-white">
                      {year}-yildagi <span className="text-[#E50914]">yutuqlaringiz</span>
                    </h2>
                    {personal.top_movie && (
                      <div className="p-4 rounded-[18px] border border-[#E50914]/35 flex items-center gap-3.5 mb-3" style={{ background: "linear-gradient(135deg, rgba(229,9,20,0.2), rgba(14,15,20,0.96) 65%)" }}>
                        <div className="w-16 h-24 rounded-xl bg-gradient-to-br from-zinc-800 to-[#3F0A0E] border border-white/15 grid place-items-center text-2xl shrink-0">
                          🎬
                        </div>
                        <div className="min-w-0">
                          <div className="text-[10.5px] text-[#ff858b] font-extrabold uppercase tracking-wider">Eng yuqori reytingli asar</div>
                          <div className="font-display text-[20px] font-black text-white truncate my-1">{personal.top_movie.title}</div>
                          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-lg bg-rating-gold/15 border border-rating-gold/35 text-rating-gold text-[12px] font-extrabold">
                            ★ IMDb {personal.top_movie.imdb}
                          </span>
                        </div>
                      </div>
                    )}
                    <div className="grid grid-cols-2 gap-2.5">
                      <div className="p-3.5 rounded-[15px] bg-white/[0.04] border border-white/10">
                        <div className="font-display text-[24px] font-black tabular-nums text-white">{personal.reviews_count}</div>
                        <div className="text-[11px] text-zinc-400">Bergan baholaringiz</div>
                      </div>
                      <div className="p-3.5 rounded-[15px] bg-white/[0.04] border border-white/10">
                        <div className="font-display text-[24px] font-black tabular-nums text-white">{personal.achievements_count}</div>
                        <div className="text-[11px] text-zinc-400">Olingan yutuqlar</div>
                      </div>
                      <div className="p-3.5 rounded-[15px] bg-white/[0.04] border border-white/10">
                        <div className="font-display text-[24px] font-black tabular-nums text-white">{personal.requests_done}</div>
                        <div className="text-[11px] text-zinc-400">Bajarilgan buyurtmalar</div>
                      </div>
                      <div className="p-3.5 rounded-[15px] bg-white/[0.04] border border-white/10">
                        <div className="font-display text-[18px] font-black text-white pt-1">{personal.joined_date}</div>
                        <div className="text-[11px] text-zinc-400">A’zo bo‘lgan sana</div>
                      </div>
                    </div>
                    {personal.achievements.length > 0 && (
                      <div className="flex flex-wrap gap-1.5 mt-3">
                        {personal.achievements.map((a) => (
                          <span key={a} className="px-2.5 py-1 rounded-full bg-white/5 border border-white/10 text-[11px] font-semibold text-zinc-200">
                            🏆 {a}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                );
              }

              if (s.id === "platform") {
                return (
                  <div key={s.id} className="w-full shrink-0 h-full px-6 py-3 flex flex-col justify-center">
                    <span className="self-start px-3 py-1 rounded-full bg-[#E50914]/15 border border-[#E50914]/35 text-[#ff6b72] text-[10.5px] font-extrabold uppercase tracking-widest mb-3">
                      MediaPlus • {year}
                    </span>
                    <h2 className="font-display text-[26px] font-black leading-tight mb-3 text-white">
                      Platforma <span className="text-[#E50914]">sarhisobi</span>
                    </h2>
                    <div className="p-4 rounded-[18px] bg-white/[0.04] border border-white/10 flex items-center justify-between gap-3 mb-3">
                      <div>
                        <div className="font-display text-[40px] font-black text-[#E50914] leading-none tabular-nums">
                          +<AnimatedCounter target={platform.added_total} active={active} />
                        </div>
                        <div className="text-[11px] text-zinc-400 mt-1">yangi asar qo‘shildi</div>
                      </div>
                      <div className="text-[12px] text-zinc-300 text-right leading-relaxed">{platform.added_breakdown}</div>
                    </div>
                    <div className="text-[11.5px] font-extrabold text-zinc-400 uppercase tracking-widest mb-2">
                      Yilning TOP-3 asari
                    </div>
                    <div className="flex flex-col gap-2">
                      {platform.top3.map((t, ti) => (
                        <div
                          key={`${t.pos}-${t.title}`}
                          className={`flex items-center gap-3 px-3.5 py-2.5 rounded-[15px] border ${
                            ti === 0 ? "border-[#E50914]/45" : "border-white/10 bg-white/[0.04]"
                          }`}
                          style={ti === 0 ? { background: "linear-gradient(90deg, rgba(229,9,20,0.16), rgba(255,255,255,0.03))" } : undefined}
                        >
                          <div className={`font-display text-[24px] font-black w-7 text-center ${ti === 0 ? "text-[#E50914]" : "text-zinc-400"}`}>
                            {t.pos}
                          </div>
                          <div className="flex-1 min-w-0">
                            <strong className="block text-[13.5px] text-white truncate">{t.title}</strong>
                            <span className="text-[11px] text-zinc-400">{t.meta}</span>
                          </div>
                          {t.rating && (
                            <span className="text-[11.5px] font-extrabold text-rating-gold whitespace-nowrap">★ {t.rating}</span>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                );
              }

              // Summary slide
              return (
                <div key={s.id} className="w-full shrink-0 h-full px-6 py-3 flex flex-col justify-center">
                  <span className="self-center px-3 py-1 rounded-full bg-[#E50914]/15 border border-[#E50914]/35 text-[#ff6b72] text-[10.5px] font-extrabold uppercase tracking-widest mb-3">
                    Sarhisob yakuni
                  </span>
                  <div
                    className="p-4 rounded-[22px] border border-[#E50914]/40 shadow-[0_18px_44px_rgba(0,0,0,0.55)] mb-3.5"
                    style={{
                      background:
                        "radial-gradient(100% 70% at 100% 0%, rgba(229,9,20,0.32), transparent 60%), linear-gradient(160deg, #16171F 0%, #09090B 100%)",
                    }}
                  >
                    <div className="flex justify-between items-center mb-3">
                      <div className="font-display text-[28px] font-black text-white">
                        {year} <span className="text-[#E50914]">→ {nextYear}</span>
                      </div>
                      <div className="font-display font-black text-[13px] text-white">
                        Media<span className="text-[#E50914]">Plus</span>
                      </div>
                    </div>
                    {isPersonal && personal ? (
                      <>
                        <div className="grid grid-cols-3 gap-2 mb-3">
                          <div className="p-2.5 rounded-xl bg-white/5 border border-white/10 text-center">
                            <b className="block font-display text-[20px] font-black text-white">{personal.total_items}</b>
                            <small className="text-[10px] text-zinc-400">Jami</small>
                          </div>
                          <div className="p-2.5 rounded-xl bg-white/5 border border-white/10 text-center">
                            <b className="block font-display text-[20px] font-black text-white">{personal.min_hours}</b>
                            <small className="text-[10px] text-zinc-400">Soat (≈)</small>
                          </div>
                          <div className="p-2.5 rounded-xl bg-white/5 border border-white/10 text-center">
                            <b className="block font-display text-[17px] font-black text-white truncate">{topCat?.label || "Kino"}</b>
                            <small className="text-[10px] text-zinc-400">TOP #1</small>
                          </div>
                        </div>
                        <div className="flex flex-wrap gap-1.5 text-[10.5px] font-semibold text-zinc-200">
                          <span className="px-2 py-1 rounded-full bg-white/5">🎬 {personal.movies_count} kino</span>
                          <span className="px-2 py-1 rounded-full bg-white/5">📺 {personal.episodes_count} qism</span>
                          <span className="px-2 py-1 rounded-full bg-white/5">🌙 {personal.active_window}</span>
                        </div>
                      </>
                    ) : (
                      <>
                        <div className="grid grid-cols-3 gap-2 mb-3">
                          <div className="p-2.5 rounded-xl bg-white/5 border border-white/10 text-center">
                            <b className="block font-display text-[20px] font-black text-white">+{platform.added_total}</b>
                            <small className="text-[10px] text-zinc-400">Yangi asar</small>
                          </div>
                          <div className="p-2.5 rounded-xl bg-white/5 border border-white/10 text-center">
                            <b className="block font-display text-[19px] font-black text-white">TOP-3</b>
                            <small className="text-[10px] text-zinc-400">Reyting</small>
                          </div>
                          <div className="p-2.5 rounded-xl bg-white/5 border border-white/10 text-center">
                            <b className="block font-display text-[19px] font-black text-white">5 ta</b>
                            <small className="text-[10px] text-zinc-400">Yo‘nalish</small>
                          </div>
                        </div>
                        <div className="flex flex-wrap gap-1.5 text-[10.5px] font-semibold text-zinc-200">
                          {platform.top3.map((t) => (
                            <span key={t.title} className="px-2 py-1 rounded-full bg-white/5">{t.title}</span>
                          ))}
                        </div>
                      </>
                    )}
                  </div>
                  <div className="text-center font-display text-[18px] font-extrabold text-white mb-3">
                    Yangi <span className="text-[#E50914]">{nextYear}</span>-yilingiz muborak bo‘lsin!
                  </div>
                  <div className="flex flex-col gap-2">
                    <button
                      type="button"
                      onClick={completeReview}
                      className="w-full py-3 px-4 rounded-[14px] bg-[#E50914] hover:bg-[#B80710] text-white text-[14px] font-extrabold cursor-pointer transition shadow-[0_10px_28px_rgba(229,9,20,0.42)]"
                    >
                      Saytga o‘tish va davom etish →
                    </button>
                    <div className="grid grid-cols-2 gap-2">
                      <button
                        type="button"
                        onClick={handleDownloadPng}
                        className="py-2.5 px-3 rounded-xl border border-white/15 bg-white/5 hover:bg-white/10 text-white text-[12.5px] font-bold cursor-pointer transition"
                      >
                        ⬇ Rasm saqlash
                      </button>
                      <button
                        type="button"
                        onClick={handleShare}
                        className="py-2.5 px-3 rounded-xl border border-white/15 bg-white/5 hover:bg-white/10 text-white text-[12.5px] font-bold cursor-pointer transition"
                      >
                        ↗ Ulashish
                      </button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Bottom Nav Footer */}
        <div className="px-4 pt-2.5 pb-4 flex items-center justify-between gap-2 shrink-0 border-t border-white/5 bg-[#09090B]/35 z-20">
          <button
            type="button"
            onClick={prevSlide}
            disabled={currentIndex === 0}
            className="h-10 px-3.5 rounded-xl border border-white/15 bg-white/5 hover:bg-white/10 disabled:opacity-30 disabled:cursor-not-allowed text-white text-[12.5px] font-bold cursor-pointer transition"
          >
            ← Oldingi
          </button>
          <span className="text-[11px] text-zinc-500 font-semibold hidden sm:inline">⇄ Surib ko‘ring</span>
          <button
            type="button"
            onClick={nextSlide}
            className="h-10 px-4 rounded-xl bg-[#E50914] hover:bg-[#B80710] text-white text-[12.5px] font-bold cursor-pointer transition shadow-[0_6px_18px_rgba(229,9,20,0.36)]"
          >
            {isLast ? "Saytga o‘tish ✓" : currentIndex === 0 ? "Boshlash →" : "Keyingi →"}
          </button>
        </div>
      </div>

      {toast && (
        <div className="fixed top-4 left-1/2 -translate-x-1/2 z-[10000] px-4 py-2.5 rounded-xl bg-[#121317]/95 border border-[#E50914]/45 text-white text-[12.5px] font-bold shadow-xl whitespace-nowrap">
          {toast}
        </div>
      )}
    </div>
  );
}
