"use client";

import { useState, useEffect, useRef, useCallback } from "react";
import AdultHeroBackground from "@/components/AdultHeroBackground";
import { WinterHeroFrost } from "@/components/WinterAtmosphere";
import { isLowEndDevice } from "@/lib/lowEnd";

interface HeroTrailerBackdropProps {
  posterUrl?: string | null;
  trailerUrl?: string | null;
  title: string;
  is18Plus?: boolean;
  children?: React.ReactNode;
}

export default function HeroTrailerBackdrop({
  posterUrl,
  trailerUrl,
  title,
  is18Plus = false,
  children,
}: HeroTrailerBackdropProps) {
  const [isMounted, setIsMounted] = useState(false);
  const [allowAmbientVideo, setAllowAmbientVideo] = useState(false);
  const [videoReady, setVideoReady] = useState(false);
  const [isDimmed, setIsDimmed] = useState(false);

  const iframeRef = useRef<HTMLIFrameElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const timerRef = useRef<NodeJS.Timeout | null>(null);
  const isHoveredRef = useRef(false);

  // Helper function to extract YouTube ID
  const getYoutubeId = (url: string) => {
    const regExp = /^.*(youtu.be\/|v\/|u\/\w\/|embed\/|watch\?v=|&v=)([^#&?]*).*/;
    const match = url.match(regExp);
    return match && match[2].length === 11 ? match[2] : null;
  };

  const cleanUrl = (trailerUrl || "").trim();
  const isYoutube = cleanUrl.includes("youtube.com") || cleanUrl.includes("youtu.be");
  const youtubeId = isYoutube ? getYoutubeId(cleanUrl) : null;
  const isDirectMp4 = cleanUrl.endsWith(".mp4") || cleanUrl.includes(".mp4?");
  const hasVideo = allowAmbientVideo && Boolean(youtubeId || isDirectMp4);
  const TOP_SCROLL_THRESHOLD = 50;

  // Timer to dim metadata after a few seconds of initial reading
  const startDimTimer = useCallback(() => {
    if (timerRef.current) {
      clearTimeout(timerRef.current);
    }
    if (!hasVideo) return;

    timerRef.current = setTimeout(() => {
      const currentScrollY = typeof window !== "undefined" ? window.scrollY : 0;
      if (!isHoveredRef.current && currentScrollY <= TOP_SCROLL_THRESHOLD) {
        setIsDimmed(true);
      }
    }, 3500);
  }, [hasVideo]);

  // Restore metadata when user scrolls or interacts
  const restoreDetails = useCallback(() => {
    setIsDimmed(false);
    const currentScrollY = typeof window !== "undefined" ? window.scrollY : 0;
    if (currentScrollY <= TOP_SCROLL_THRESHOLD) {
      startDimTimer();
    } else {
      if (timerRef.current) {
        clearTimeout(timerRef.current);
      }
    }
  }, [startDimTimer]);

  useEffect(() => {
    setIsMounted(true);
    setAllowAmbientVideo(!isLowEndDevice());
  }, []);

  useEffect(() => {
    if (!hasVideo) return;

    // Start timer on page enter
    startDimTimer();

    // Scroll & touch listeners: restores details when user scrolls, and restarts dim timer when back at the top
    const handleScrollOrTouch = () => {
      const currentScrollY = typeof window !== "undefined" ? window.scrollY : 0;
      setIsDimmed(false);

      if (currentScrollY <= TOP_SCROLL_THRESHOLD) {
        // User is at or scrolled back to top default position: start 3.5s dim timer again
        startDimTimer();
      } else {
        // User is scrolled down browsing content: keep details 100% visible
        if (timerRef.current) {
          clearTimeout(timerRef.current);
        }
      }
    };

    window.addEventListener("scroll", handleScrollOrTouch, { passive: true });
    window.addEventListener("touchmove", handleScrollOrTouch, { passive: true });

    return () => {
      if (timerRef.current) {
        clearTimeout(timerRef.current);
      }
      window.removeEventListener("scroll", handleScrollOrTouch);
      window.removeEventListener("touchmove", handleScrollOrTouch);
    };
  }, [hasVideo, restoreDetails, startDimTimer]);

  return (
    <div className="hero-stage preserve-white relative isolate mx-3 sm:mx-6 xl:mx-auto max-w-7xl my-2 sm:my-3 rounded-2xl sm:rounded-3xl border border-slate-900/15 dark:border-white/[0.12] shadow-2xl dark:shadow-[0_22px_54px_rgba(0,0,0,0.72)] min-h-0 md:min-h-[480px] lg:min-h-[520px] flex flex-col justify-start md:justify-center items-center pt-3.5 sm:pt-6 md:pt-8 pb-5 sm:pb-8 overflow-hidden bg-[#0E0F13] text-white [&_h1]:!text-white [&_p]:!text-slate-200">
      {/* Background Media Layer: Full-bleed Ambient Trailer inside Cinema Island (both Light & Dark Mode) */}
      <div className="block absolute inset-0 top-0 z-0 overflow-hidden pointer-events-none">
        {/* Layer 2: Softly blurred static poster behind metadata; fades out cleanly when Layer 3 trailer is ready */}
        {posterUrl ? (
          <AdultHeroBackground
            src={posterUrl}
            alt={title}
            is18Plus={is18Plus}
            isDetailPage={true}
            hidden={Boolean(hasVideo && videoReady && !is18Plus)}
          />
        ) : (
          <div className="absolute inset-0 bg-gradient-to-b from-[#121317] to-[#0E0F13]" />
        )}

        {/* Ambient / Clear Video Layer: True object-cover fill for YouTube */}
        {isMounted && hasVideo && (
          <div
            className={`absolute inset-0 w-full h-full overflow-hidden transition-all duration-1000 ${
              !videoReady
                ? "opacity-0"
                : isDimmed
                ? "opacity-100 scale-100"
                : "opacity-60 md:opacity-75"
            }`}
          >
            {youtubeId ? (
              <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 pointer-events-none flex items-center justify-center">
                <iframe
                  ref={iframeRef}
                  src={`https://www.youtube-nocookie.com/embed/${youtubeId}?autoplay=1&mute=1&controls=0&playsinline=1&rel=0&showinfo=0&modestbranding=1&enablejsapi=1&iv_load_policy=3&disablekb=1&fs=0`}
                  style={{
                    width: "1920px",
                    height: "1080px",
                    maxWidth: "none",
                    pointerEvents: "none",
                  }}
                  className="scale-[1.15] sm:scale-[1.2] md:scale-[1.25] lg:scale-[1.3] pointer-events-none select-none border-0"
                  allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                  onLoad={() => {
                    setTimeout(() => setVideoReady(true), 2400);
                  }}
                  tabIndex={-1}
                />
              </div>
            ) : isDirectMp4 ? (
              <video
                ref={videoRef}
                autoPlay
                muted
                loop
                playsInline
                onCanPlay={() => setVideoReady(true)}
                className="w-full h-full object-cover pointer-events-none"
                src={cleanUrl}
              />
            ) : null}
          </div>
        )}

        {/* Vignette Gradients: crisp HeroCarousel scrims matching #0E0F13, softening when trailer plays */}
        <div
          className={`absolute inset-0 bg-gradient-to-t from-[#0E0F13]/75 via-transparent to-transparent pointer-events-none transition-opacity duration-1000 ${
            isDimmed ? "opacity-25" : "opacity-100"
          }`}
        />
        <div
          className={`absolute inset-0 bg-gradient-to-r from-[#0E0F13]/85 via-[#0E0F13]/45 to-transparent pointer-events-none transition-opacity duration-1000 ${
            isDimmed ? "opacity-20" : "opacity-100"
          }`}
        />
      </div>

      <WinterHeroFrost className="winter-hero-frost" snowClassName="winter-snow-layer" />

      {/* Foreground Content: stays present in 2nd priority when dimmed, instantly restores on hover, tap or scroll */}
      <div
        onClick={() => {
          if (isDimmed) {
            setIsDimmed(false);
            startDimTimer();
          }
        }}
        onMouseEnter={() => {
          isHoveredRef.current = true;
          setIsDimmed(false);
          if (timerRef.current) {
            clearTimeout(timerRef.current);
          }
        }}
        onMouseLeave={() => {
          isHoveredRef.current = false;
          if (window.scrollY <= TOP_SCROLL_THRESHOLD) {
            startDimTimer();
          }
        }}
        className={`relative z-10 w-full transition-all duration-1000 ease-in-out ${
          isDimmed
            ? "opacity-25 hover:opacity-100 cursor-pointer"
            : "opacity-100"
        }`}
      >
        {children}
      </div>
    </div>
  );
}
