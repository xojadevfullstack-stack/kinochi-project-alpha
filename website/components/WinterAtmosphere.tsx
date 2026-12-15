import type { CSSProperties } from "react";

interface SnowflakeSpec {
  left: string;
  size: number;
  duration: string;
  delay: string;
  drift: string;
  opacity: number;
}

const SNOWFLAKES: SnowflakeSpec[] = [
  { left: "4%", size: 4, duration: "13s", delay: "-4s", drift: "16px", opacity: 0.55 },
  { left: "10%", size: 3, duration: "16s", delay: "-11s", drift: "-12px", opacity: 0.4 },
  { left: "16%", size: 5, duration: "11.5s", delay: "-2s", drift: "20px", opacity: 0.65 },
  { left: "22%", size: 3.5, duration: "15s", delay: "-8s", drift: "-18px", opacity: 0.45 },
  { left: "29%", size: 4.5, duration: "12.5s", delay: "-6s", drift: "14px", opacity: 0.5 },
  { left: "35%", size: 3, duration: "17.5s", delay: "-13s", drift: "-10px", opacity: 0.38 },
  { left: "42%", size: 5.5, duration: "11s", delay: "-5s", drift: "22px", opacity: 0.6 },
  { left: "48%", size: 3.5, duration: "14.5s", delay: "-9s", drift: "-16px", opacity: 0.42 },
  { left: "54%", size: 4, duration: "13.5s", delay: "-1s", drift: "12px", opacity: 0.52 },
  { left: "61%", size: 5, duration: "12s", delay: "-7s", drift: "-20px", opacity: 0.58 },
  { left: "67%", size: 3, duration: "16.5s", delay: "-10s", drift: "15px", opacity: 0.4 },
  { left: "73%", size: 4.5, duration: "14s", delay: "-3s", drift: "-14px", opacity: 0.5 },
  { left: "79%", size: 5.5, duration: "11.2s", delay: "-12s", drift: "18px", opacity: 0.62 },
  { left: "85%", size: 3.5, duration: "15.5s", delay: "-6.5s", drift: "-15px", opacity: 0.44 },
  { left: "91%", size: 4, duration: "13s", delay: "-8.5s", drift: "11px", opacity: 0.5 },
  { left: "96%", size: 5, duration: "12.2s", delay: "-4.5s", drift: "-18px", opacity: 0.56 },
];

const HERO_FLAKES: SnowflakeSpec[] = [
  { left: "12%", size: 3.5, duration: "9.5s", delay: "-2s", drift: "12px", opacity: 0.55 },
  { left: "28%", size: 4.5, duration: "11s", delay: "-5s", drift: "-10px", opacity: 0.6 },
  { left: "46%", size: 3, duration: "10.2s", delay: "-3.5s", drift: "14px", opacity: 0.48 },
  { left: "64%", size: 4, duration: "8.8s", delay: "-6.5s", drift: "-14px", opacity: 0.58 },
  { left: "79%", size: 3.5, duration: "10.6s", delay: "-1.5s", drift: "10px", opacity: 0.5 },
  { left: "91%", size: 4.5, duration: "9.2s", delay: "-4.2s", drift: "-12px", opacity: 0.62 },
];

/** Crisp reusable snowflake crystal icon for brand marks and hero corners. */
export function SnowflakeGlyph({ className = "w-3.5 h-3.5" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" aria-hidden="true" className={className}>
      <path
        d="M12 2v20M4.93 7l14.14 10M19.07 7L4.93 17M10 4l2 2 2-2M10 20l2-2 2 2"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

/** Alternating Cinematic Red & Frost Ice micro-garland lights. */
export function WinterMicroGarland({
  dots = 14,
  className = "winter-garland-bar pointer-events-none absolute inset-x-0 top-[2px] flex items-center justify-around px-4 sm:px-12",
  dotClassName = "winter-garland-dot",
}: {
  dots?: number;
  className?: string;
  dotClassName?: string;
}) {
  return (
    <div aria-hidden="true" className={className}>
      {Array.from({ length: dots }, (_, idx) => {
        const isRed = idx % 2 === 0;
        return (
          <span
            key={idx}
            style={{ animationDelay: `${(idx % 5) * 0.45}s` }}
            className={`${dotClassName} block w-1 h-1 rounded-full ${
              isRed
                ? "bg-[#E50914] shadow-[0_0_6px_rgba(229,9,20,0.9)]"
                : "bg-sky-400 dark:bg-sky-100 shadow-[0_0_6px_rgba(56,189,248,0.85)]"
            }`}
          />
        );
      })}
    </div>
  );
}

/** Frosted cinema-stage rim, corner snowflakes, and gentle hero snow particles. */
export function WinterHeroFrost({
  className = "winter-hero-frost",
  snowClassName = "winter-snow-layer",
  withSnow = true,
}: {
  className?: string;
  snowClassName?: string;
  withSnow?: boolean;
}) {
  return (
    <div
      aria-hidden="true"
      className={`${className} pointer-events-none absolute inset-0 z-[2] overflow-hidden select-none`}
    >
      <div className="absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-sky-200/60 to-transparent" />
      <div
        className="absolute inset-0 opacity-75"
        style={{
          background:
            "radial-gradient(45% 40% at 100% 0%, rgba(56, 189, 248, 0.14) 0%, transparent 70%), radial-gradient(45% 40% at 0% 0%, rgba(229, 9, 20, 0.10) 0%, transparent 70%)",
        }}
      />
      <SnowflakeGlyph className="absolute top-2.5 right-2.5 sm:top-4 sm:right-4 w-4 h-4 sm:w-5 sm:h-5 text-sky-200/35 drop-shadow-[0_0_8px_rgba(56,189,248,0.45)]" />
      <SnowflakeGlyph className="hidden sm:block absolute bottom-3 left-3 w-4 h-4 text-sky-200/20" />
      {/* Hanging New Year ornaments in hero corner */}
      <div className="winter-sway origin-top absolute top-0 left-3 sm:left-8 flex flex-col items-center opacity-75">
        <span className="w-px h-2.5 sm:h-4 bg-sky-100/50" />
        <span className="w-2.5 h-2.5 sm:w-3 sm:h-3 rounded-full bg-[#E50914] border border-white/75 shadow-[0_2px_8px_rgba(229,9,20,0.65)]" />
      </div>
      <div
        style={{ animationDelay: "0.9s" }}
        className="winter-sway origin-top hidden sm:flex absolute top-0 left-14 flex-col items-center opacity-75"
      >
        <span className="w-px h-6 bg-sky-100/45" />
        <span className="w-2.5 h-2.5 rounded-full bg-emerald-500 border border-white/75 shadow-[0_2px_8px_rgba(16,185,129,0.55)]" />
      </div>
      {withSnow && (
        <div className={`${snowClassName} absolute inset-0`}>
          {HERO_FLAKES.map((flake, idx) => (
            <span
              key={idx}
              style={
                {
                  left: flake.left,
                  width: `${flake.size}px`,
                  height: `${flake.size}px`,
                  "--winter-dur": flake.duration,
                  "--winter-delay": flake.delay,
                  "--winter-drift": flake.drift,
                  "--winter-opacity": flake.opacity,
                } as CSSProperties
              }
              className={`winter-snowflake absolute -top-2 rounded-full bg-sky-100/80 shadow-[0_0_6px_rgba(224,242,254,0.75)] ${
                idx % 2 === 1 ? "hidden sm:block" : ""
              }`}
            />
          ))}
        </div>
      )}
    </div>
  );
}

/**
 * Minimalist seasonal winter atmosphere: subtle frost aura and lightweight pure-CSS snowfall.
 * Automatically disabled on low-end devices and prefers-reduced-motion via globals.css.
 */
export default function WinterAtmosphere() {
  return (
    <div
      className="fixed inset-0 pointer-events-none z-[45] overflow-hidden select-none"
      aria-hidden="true"
    >
      {/* Subtle frost & cinematic red ambient header aura */}
      <div
        className="absolute inset-x-0 top-0 h-28 opacity-75 dark:opacity-90"
        style={{
          background:
            "radial-gradient(60% 100% at 50% 0%, rgba(56, 189, 248, 0.10) 0%, rgba(229, 9, 20, 0.04) 52%, transparent 100%)",
        }}
      />

      {/* Lightweight deterministic snowfall */}
      <div className="winter-snow-layer absolute inset-0">
        {SNOWFLAKES.map((flake, idx) => {
          const style = {
            left: flake.left,
            width: `${flake.size}px`,
            height: `${flake.size}px`,
            "--winter-dur": flake.duration,
            "--winter-delay": flake.delay,
            "--winter-drift": flake.drift,
            "--winter-opacity": flake.opacity,
          } as CSSProperties;

          return (
            <span
              key={idx}
              style={style}
              className={`winter-snowflake absolute -top-3 rounded-full bg-sky-500/55 dark:bg-sky-100/85 shadow-[0_0_6px_rgba(56,189,248,0.45)] dark:shadow-[0_0_8px_rgba(224,242,254,0.65)] ${
                idx % 2 === 1 ? "hidden sm:block" : ""
              }`}
            />
          );
        })}
      </div>
    </div>
  );
}
