"use client";

import { ReactNode, useRef } from "react";
import Link from "next/link";

interface HomeCarouselRowProps {
  title: string;
  rightHref?: string;
  rightLabel?: string;
  rightLabelMobile?: string;
  rightIcon?: string;
  showArrows?: boolean;
  sectionClassName?: string;
  headerClassName?: string;
  titleClassName?: string;
  trackClassName?: string;
  scrollStep?: number;
  emptyState?: ReactNode;
  children?: ReactNode;
}

/** Shared horizontal carousel section with circular prev/next navigation buttons. */
export default function HomeCarouselRow({
  title,
  rightHref,
  rightLabel = "Barchasi",
  rightLabelMobile,
  rightIcon = "chevron_right",
  showArrows = true,
  sectionClassName = "max-w-container-max mx-auto px-gutter mb-14 sm:mb-16 cv-auto",
  headerClassName = "mb-stack-md flex items-center justify-between gap-2",
  titleClassName = "font-headline-md text-headline-md text-text-primary flex items-center gap-2",
  trackClassName = "flex gap-2 sm:gap-4 overflow-x-auto snap-x hide-scrollbar pb-6 pt-2",
  scrollStep = 480,
  emptyState,
  children,
}: HomeCarouselRowProps) {
  const rowRef = useRef<HTMLDivElement>(null);

  const scrollRow = (dir: -1 | 1) => {
    rowRef.current?.scrollBy({ left: dir * scrollStep, behavior: "smooth" });
  };

  return (
    <section className={sectionClassName}>
      <div className={headerClassName}>
        <h2 className={titleClassName}>
          <span className="w-1 h-5 sm:h-6 bg-primary rounded-full block shrink-0" />
          <span>{title}</span>
        </h2>

        {(showArrows || rightHref) && (
          <div className="flex items-center gap-2 shrink-0">
            {showArrows && (
              <div className="hidden sm:flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => scrollRow(-1)}
                  aria-label="Chapga"
                  className="w-7 h-7 rounded-full bg-white dark:bg-[#121317] hover:bg-[#E50914] text-slate-700 dark:text-gray-300 hover:text-white flex items-center justify-center transition border border-slate-200 dark:border-white/10 cursor-pointer"
                >
                  <span className="material-symbols-outlined text-[16px]">chevron_left</span>
                </button>
                <button
                  type="button"
                  onClick={() => scrollRow(1)}
                  aria-label="O'ngga"
                  className="w-7 h-7 rounded-full bg-white dark:bg-[#121317] hover:bg-[#E50914] text-slate-700 dark:text-gray-300 hover:text-white flex items-center justify-center transition border border-slate-200 dark:border-white/10 cursor-pointer"
                >
                  <span className="material-symbols-outlined text-[16px]">chevron_right</span>
                </button>
              </div>
            )}
            {rightHref && (
              <Link
                href={rightHref}
                className="text-text-secondary hover:text-text-primary text-xs sm:text-sm font-semibold transition-all duration-200 hover:scale-105 active:scale-95 flex items-center gap-1 group ml-1"
              >
                {rightLabelMobile ? (
                  <>
                    <span className="hidden sm:inline">{rightLabel}</span>
                    <span className="sm:hidden">{rightLabelMobile}</span>
                  </>
                ) : (
                  <span>{rightLabel}</span>
                )}
                <span className="material-symbols-outlined text-[16px] group-hover:translate-x-0.5 transition-transform">
                  {rightIcon}
                </span>
              </Link>
            )}
          </div>
        )}
      </div>

      {emptyState ?? (
        <div ref={rowRef} className={trackClassName}>
          {children}
        </div>
      )}
    </section>
  );
}
