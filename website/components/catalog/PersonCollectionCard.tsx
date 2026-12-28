"use client";

import { useState } from "react";
import Link from "next/link";
import Image from "next/image";

export interface PersonCollectionCardProps {
  title: string;
  count: number;
  href: string;
  portraitUrl?: string | null;
  roleLabel: string;
}

export default function PersonCollectionCard({
  title,
  count,
  href,
  portraitUrl,
  roleLabel,
}: PersonCollectionCardProps) {
  const [imgError, setImgError] = useState(false);
  const showImage = Boolean(portraitUrl) && !imgError;

  return (
    <Link
      href={href}
      className="group relative flex flex-col items-center text-center bg-white hover:bg-slate-50 dark:bg-[#121317] dark:hover:bg-[#171921] border border-slate-200 dark:border-white/10 hover:border-[#E50914] rounded-2xl p-3.5 sm:p-5 transition-all duration-300 hover:-translate-y-0.5 hover:shadow-xl dark:hover:shadow-black/60 shadow-sm cursor-pointer"
    >
      {/* TMDb Portrait Frame */}
      <div className="relative w-24 h-24 sm:w-32 sm:h-32 md:w-36 md:h-36 rounded-full overflow-hidden mb-3 border-2 border-slate-200 dark:border-white/15 group-hover:border-[#E50914] transition-colors bg-slate-100 dark:bg-[#1b1d25] shadow-md shrink-0 flex items-center justify-center">
        {showImage ? (
          <Image
            src={portraitUrl as string}
            alt={title}
            fill
            unoptimized
            onError={() => setImgError(true)}
            className="object-cover object-top group-hover:scale-105 transition-transform duration-300"
          />
        ) : (
          <span className="material-symbols-outlined text-4xl sm:text-5xl text-slate-400 dark:text-white/30">
            person
          </span>
        )}
      </div>

      {/* Role Pill */}
      <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider bg-red-50 dark:bg-[#E50914]/15 text-[#D20A13] dark:text-[#ff4d57] border border-red-200 dark:border-[#E50914]/30 mb-1.5">
        {roleLabel}
      </span>

      {/* Name */}
      <h3 className="font-bold text-sm sm:text-base text-slate-900 dark:text-white group-hover:text-[#D20A13] dark:group-hover:text-white transition-colors line-clamp-2 leading-snug">
        {title}
      </h3>

      {/* Media Count */}
      <span className="mt-1 text-xs font-medium text-slate-500 dark:text-zinc-400">
        {count} ta media
      </span>
    </Link>
  );
}
