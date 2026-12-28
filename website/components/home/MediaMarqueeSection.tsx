"use client";

import React, { useMemo } from "react";
import Link from "next/link";
import AdultPoster from "@/components/AdultPoster";
import { isAdultContent } from "@/lib/adult";

interface MediaMarqueeItem {
  id: number;
  title: string;
  poster_url: string | null;
  code?: string;
  is_series?: boolean;
  imdb_rating?: number | null;
  tmdb_rating?: number | null;
  release_year?: number | null;
  is_18_plus?: boolean;
}

interface MediaMarqueeSectionProps {
  items: MediaMarqueeItem[];
}

type BentoGroup =
  | { kind: "top-large"; items: [MediaMarqueeItem, MediaMarqueeItem, MediaMarqueeItem] }
  | { kind: "bottom-large"; items: [MediaMarqueeItem, MediaMarqueeItem, MediaMarqueeItem] }
  | { kind: "col"; items: [MediaMarqueeItem, MediaMarqueeItem, MediaMarqueeItem] };

function buildBentoGroups(source: MediaMarqueeItem[]): BentoGroup[] {
  if (!source.length) return [];
  const pool: MediaMarqueeItem[] = [];
  while (pool.length < 36) {
    pool.push(...source);
  }
  const at = (i: number) => pool[i % pool.length];
  const groups: BentoGroup[] = [];
  let idx = 0;
  let cycle = 0;
  while (idx + 9 <= pool.length && groups.length < 18) {
    groups.push({
      kind: cycle % 2 === 0 ? "top-large" : "bottom-large",
      items: [at(idx), at(idx + 1), at(idx + 2)],
    });
    groups.push({ kind: "col", items: [at(idx + 3), at(idx + 4), at(idx + 5)] });
    groups.push({ kind: "col", items: [at(idx + 6), at(idx + 7), at(idx + 8)] });
    idx += 9;
    cycle += 1;
  }
  return groups;
}

export default function MediaMarqueeSection({ items }: MediaMarqueeSectionProps) {
  const groups = useMemo(() => buildBentoGroups(items || []), [items]);

  if (!items || items.length === 0 || groups.length === 0) return null;

  const renderTile = (item: MediaMarqueeItem, key: string, large: boolean) => {
    const isSeries = !!item.is_series || (!item.code && !!item.id);
    const href = isSeries ? `/series/${item.id}` : `/movie/${item.code || item.id}`;
    const is18 = isAdultContent(item);

    return (
      <Link
        key={key}
        href={href}
        className={`group relative rounded-2xl overflow-hidden cursor-pointer bg-white/[0.04] border border-white/10 hover:border-[#E50914] transition-all duration-300 shadow-sm hover:shadow-xl hover:shadow-black/70 ${
          large
            ? "col-span-2 row-span-2 w-full h-full"
            : "w-28 h-28 sm:w-32 sm:h-32 md:w-36 md:h-36 shrink-0"
        }`}
      >
        {item.poster_url ? (
          <AdultPoster
            src={item.poster_url}
            alt={item.title}
            is18Plus={is18}
            fill
            sizes={large ? "(max-width: 640px) 240px, 300px" : "(max-width: 640px) 120px, 160px"}
            imageClassName="object-cover group-hover:scale-105 transition-transform duration-700 ease-out"
          />
        ) : (
          <div className="w-full h-full flex flex-col items-center justify-center bg-surface-container-high text-gray-500">
            <span className="material-symbols-outlined text-2xl opacity-30">movie</span>
          </div>
        )}

        <div className="absolute inset-0 bg-gradient-to-t from-black/90 via-black/25 to-black/15 opacity-75 group-hover:opacity-45 transition-opacity pointer-events-none" />

        {is18 ? (
          <div className="absolute top-1.5 left-1.5 z-10 flex items-center gap-1 pointer-events-none">
            <span className="px-1.5 py-0.5 rounded-md bg-red-600/95 text-white font-bold text-[8px] sm:text-[9px] leading-none shadow-sm">
              18+
            </span>
          </div>
        ) : null}

        <div className="preserve-white absolute bottom-0 left-0 right-0 pt-7 px-2 pb-1.5 sm:px-2.5 sm:pb-2 z-10 pointer-events-none bg-gradient-to-t from-black/90 via-black/55 to-transparent">
          <h4 className="preserve-white text-white text-xs sm:text-[13px] font-medium truncate leading-tight drop-shadow group-hover:text-primary transition-colors">
            {item.title}
          </h4>
        </div>
      </Link>
    );
  };

  const renderHalfTrack = (halfId: string) => (
    <div key={halfId} className="flex items-stretch gap-2.5 sm:gap-3 pr-2.5 sm:pr-3 shrink-0">
      {groups.map((grp, gIdx) => {
        if (grp.kind === "col") {
          return (
            <div key={`${halfId}-col-${gIdx}`} className="flex flex-col gap-2.5 sm:gap-3 shrink-0">
              {grp.items.map((it, i) => renderTile(it, `${halfId}-c-${gIdx}-${i}-${it.id}`, false))}
            </div>
          );
        }
        const isTopLarge = grp.kind === "top-large";
        return (
          <div
            key={`${halfId}-bento-${gIdx}`}
            className="grid grid-cols-2 grid-rows-3 [grid-template-rows:repeat(3,7rem)] sm:[grid-template-rows:repeat(3,8rem)] md:[grid-template-rows:repeat(3,9rem)] gap-2.5 sm:gap-3 shrink-0"
          >
            {isTopLarge ? (
              <>
                {renderTile(grp.items[0], `${halfId}-tl-${gIdx}-0-${grp.items[0].id}`, true)}
                {renderTile(grp.items[1], `${halfId}-tl-${gIdx}-1-${grp.items[1].id}`, false)}
                {renderTile(grp.items[2], `${halfId}-tl-${gIdx}-2-${grp.items[2].id}`, false)}
              </>
            ) : (
              <>
                {renderTile(grp.items[0], `${halfId}-bl-${gIdx}-0-${grp.items[0].id}`, false)}
                {renderTile(grp.items[1], `${halfId}-bl-${gIdx}-1-${grp.items[1].id}`, false)}
                {renderTile(grp.items[2], `${halfId}-bl-${gIdx}-2-${grp.items[2].id}`, true)}
              </>
            )}
          </div>
        );
      })}
    </div>
  );

  return (
    <section className="max-w-container-max mx-auto px-gutter my-12 sm:my-16 overflow-hidden relative z-20 cv-auto">
      <div className="mb-4 flex items-center justify-between">
        <h2 className="font-headline-md text-lg sm:text-xl md:text-2xl text-text-primary flex items-center gap-2 font-bold">
          <span className="w-1 h-6 bg-primary rounded-full block" />
          <span>Kinolar va seriallar</span>
        </h2>
        <Link
          href="/catalog"
          className="text-text-secondary hover:text-primary text-xs sm:text-sm font-semibold transition-colors flex items-center gap-1 group"
        >
          <span>Katalogni ochish</span>
          <span className="material-symbols-outlined text-[16px] group-hover:translate-x-0.5 transition-transform">
            arrow_forward
          </span>
        </Link>
      </div>

      <div className="relative w-full overflow-hidden marquee-pause py-2 rounded-2xl">
        <div className="absolute left-0 top-0 bottom-0 w-12 sm:w-24 md:w-36 bg-gradient-to-r from-background-obsidian to-transparent z-10 pointer-events-none" />
        <div className="absolute right-0 top-0 bottom-0 w-12 sm:w-24 md:w-36 bg-gradient-to-l from-background-obsidian to-transparent z-10 pointer-events-none" />

        <div className="animate-marquee-left">
          {renderHalfTrack("h1")}
          {renderHalfTrack("h2")}
        </div>
      </div>
    </section>
  );
}
