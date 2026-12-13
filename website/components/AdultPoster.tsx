"use client";

import { useEffect, useRef, useState } from "react";
import Image from "next/image";

import { useAgeVerification } from "@/hooks/useAgeVerification";
import { useAuth } from "@/lib/auth/AuthProvider";

interface AdultPosterProps {
  src: string;
  alt: string;
  is18Plus?: boolean;
  isDetailPage?: boolean;
  fill?: boolean;
  priority?: boolean;
  sizes?: string;
  className?: string;
  imageClassName?: string;
  showWarningBadge?: boolean;
}

export default function AdultPoster({
  src,
  alt,
  is18Plus = false,
  isDetailPage = false,
  fill = true,
  priority = false,
  sizes,
  className = "",
  imageClassName = "",
  showWarningBadge = true,
}: AdultPosterProps) {
  const { isMounted, isVerified } = useAgeVerification();
  const { showAdultContent } = useAuth();
  const [hasError, setHasError] = useState(false);
  const [retryCount, setRetryCount] = useState(0);
  const retryTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (retryTimerRef.current) {
      clearTimeout(retryTimerRef.current);
      retryTimerRef.current = null;
    }
    setHasError(false);
    setRetryCount(0);
    return () => {
      if (retryTimerRef.current) {
        clearTimeout(retryTimerRef.current);
      }
    };
  }, [src]);

  const handleImageError = () => {
    if (retryCount >= 2) {
      setHasError(true);
      return;
    }
    if (retryTimerRef.current) {
      clearTimeout(retryTimerRef.current);
    }
    const delayMs = retryCount === 0 ? 800 : 2000;
    retryTimerRef.current = setTimeout(() => {
      setRetryCount((prev) => prev + 1);
    }, delayMs);
  };

  const normalizedSrc = src?.replace(/^(?:https?:)+(?=\/\/)/i, "https:") || "";
  const effectiveSrc =
    retryCount > 0 && normalizedSrc
      ? `${normalizedSrc}${normalizedSrc.includes("?") ? "&" : "?"}_r=${retryCount}`
      : normalizedSrc;

  if (hasError || !effectiveSrc) {
    return (
      <div className={`w-full h-full flex flex-col items-center justify-center bg-surface-container-high text-gray-500 ${className}`}>
        <span className="material-symbols-outlined text-4xl mb-2 opacity-30">movie</span>
      </div>
    );
  }

  // If not 18+, render standard image
  if (!is18Plus) {
    return (
      <Image
        src={effectiveSrc}
        alt={alt}
        fill={fill}
        priority={priority}
        loading={priority ? undefined : "lazy"}
        decoding="async"
        sizes={sizes}
        unoptimized
        className={imageClassName || className}
        onError={handleImageError}
      />
    );
  }

  // Adult content:
  // If user enabled 18+ in profile/cookie, render clearly everywhere.
  // Otherwise cards stay blurred and detail pages wait for explicit confirmation.
  const shouldBlur = showAdultContent ? false : !isDetailPage ? true : (!isMounted || !isVerified);

  return (
    <>
      <Image
        src={effectiveSrc}
        alt={alt}
        fill={fill}
        priority={priority}
        loading={priority ? undefined : "lazy"}
        decoding="async"
        sizes={sizes}
        unoptimized
        className={`${imageClassName || className} transition-all duration-700 ease-out ${
          shouldBlur
            ? "blur-xl scale-110 brightness-75 select-none"
            : "blur-0 scale-100 brightness-100"
        }`}
        onError={handleImageError}
      />

      {shouldBlur && showWarningBadge && (
        <div
          className="absolute inset-0 z-20 flex flex-col items-center justify-center p-3 bg-black/60 backdrop-blur-xs select-none pointer-events-none"
        >
          <div className="flex flex-col items-center gap-1.5 text-center animate-in fade-in zoom-in-95 duration-300">
            <div className="w-10 h-10 sm:w-12 sm:h-12 rounded-full bg-red-600/30 border-2 border-red-500/60 flex items-center justify-center shadow-lg shadow-red-950/60">
              <span className="text-xl sm:text-2xl">🔞</span>
            </div>
            <span className="px-2 py-0.5 rounded-full bg-red-600/85 text-white text-[10px] sm:text-[11px] font-black uppercase tracking-wider shadow-sm">
              18+ Kattalar uchun
            </span>
          </div>
        </div>
      )}
    </>
  );
}

