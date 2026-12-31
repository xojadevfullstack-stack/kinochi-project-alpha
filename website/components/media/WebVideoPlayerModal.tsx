"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { API_URL } from "@/lib/api";
import { openTelegramUrl, triggerTelegramHaptic } from "@/lib/telegram";
import { useOverlayBackClose } from "@/lib/hooks/useOverlayBackClose";
import MediaLoader from "@/components/ui/MediaLoader";
import VideoPlayerControls from "@/components/media/VideoPlayerControls";
import {
  buildPlaybackKey,
  buildStreamSignEndpoint,
  clampSeekTime,
  clearPlaybackProgress,
  formatPlaybackTime,
  getPlaybackProgress,
  mapStreamErrorToUzbek,
  savePlaybackProgress,
} from "@/lib/streamHelpers.mjs";

export interface StreamTranslationItem {
  id: number;
  language: string;
  storage_channel_message_id?: number | null;
  external_stream_url?: string | null;
}

interface WebVideoPlayerModalProps {
  isOpen: boolean;
  onClose: () => void;
  mediaType: "movie" | "episode";
  title: string;
  posterUrl?: string;
  translations: StreamTranslationItem[];
  telegramUrl: string;
  nextEpisodeLabel?: string;
  onNextEpisode?: () => void;
}

export default function WebVideoPlayerModal({
  isOpen,
  onClose,
  mediaType,
  title,
  posterUrl,
  translations,
  telegramUrl,
  nextEpisodeLabel,
  onNextEpisode,
}: WebVideoPlayerModalProps) {
  const stageRef = useRef<HTMLDivElement | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const hideTimerRef = useRef<number | null>(null);
  const lastSaveRef = useRef<number>(0);
  const lastTapRef = useRef<{ time: number; side: "left" | "right" }>({ time: 0, side: "left" });
  const seekFlashTimerRef = useRef<number | null>(null);

  const [mounted, setMounted] = useState(false);
  const [selectedId, setSelectedId] = useState<number>(translations[0]?.id || 0);
  const [streamUrl, setStreamUrl] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [buffering, setBuffering] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [isEnded, setIsEnded] = useState(false);
  const [isMuted, setIsMuted] = useState(false);
  const [volume, setVolume] = useState(1);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [bufferedEnd, setBufferedEnd] = useState(0);
  const [playbackRate, setPlaybackRate] = useState(1);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [controlsVisible, setControlsVisible] = useState(true);
  const [resumedAt, setResumedAt] = useState<number | null>(null);
  const [seekFlash, setSeekFlash] = useState<"left" | "right" | null>(null);
  const [pipSupported, setPipSupported] = useState(false);

  const playbackKey = buildPlaybackKey(mediaType, selectedId);

  useEffect(() => {
    setMounted(true);
    setPipSupported(
      typeof document !== "undefined" && Boolean((document as Document).pictureInPictureEnabled)
    );
  }, []);

  useEffect(() => {
    if (translations.length > 0 && !translations.some((t) => t.id === selectedId)) {
      setSelectedId(translations[0].id);
    }
  }, [translations, selectedId]);

  useOverlayBackClose(isOpen, onClose);

  const clearHideTimer = useCallback(() => {
    if (hideTimerRef.current !== null) {
      window.clearTimeout(hideTimerRef.current);
      hideTimerRef.current = null;
    }
  }, []);

  const revealControls = useCallback(() => {
    setControlsVisible(true);
    clearHideTimer();
    hideTimerRef.current = window.setTimeout(() => {
      const v = videoRef.current;
      if (v && !v.paused && !v.ended) {
        setControlsVisible(false);
      }
    }, 3000);
  }, [clearHideTimer]);

  const flashSeek = useCallback((side: "left" | "right") => {
    setSeekFlash(side);
    if (seekFlashTimerRef.current !== null) window.clearTimeout(seekFlashTimerRef.current);
    seekFlashTimerRef.current = window.setTimeout(() => setSeekFlash(null), 550);
  }, []);

  const togglePlay = useCallback(() => {
    const v = videoRef.current;
    if (!v) return;
    setIsEnded(false);
    if (v.paused || v.ended) {
      v.play().catch(() => {});
    } else {
      v.pause();
    }
    revealControls();
  }, [revealControls]);

  const seekTo = useCallback(
    (time: number) => {
      const v = videoRef.current;
      if (!v) return;
      const target = clampSeekTime(time, v.duration);
      v.currentTime = target;
      setCurrentTime(target);
      setIsEnded(false);
      revealControls();
    },
    [revealControls]
  );

  const seekBy = useCallback(
    (delta: number) => {
      const v = videoRef.current;
      if (!v) return;
      seekTo(v.currentTime + delta);
      flashSeek(delta < 0 ? "left" : "right");
    },
    [seekTo, flashSeek]
  );

  const toggleMute = useCallback(() => {
    const v = videoRef.current;
    if (!v) return;
    v.muted = !v.muted;
    setIsMuted(v.muted);
    revealControls();
  }, [revealControls]);

  const handleVolumeChange = useCallback(
    (val: number) => {
      const v = videoRef.current;
      if (!v) return;
      const clamped = Math.max(0, Math.min(1, val));
      v.volume = clamped;
      v.muted = clamped === 0;
      setVolume(clamped);
      setIsMuted(v.muted);
      revealControls();
    },
    [revealControls]
  );

  const handleRateChange = useCallback(
    (rate: number) => {
      const v = videoRef.current;
      if (!v) return;
      v.playbackRate = rate;
      setPlaybackRate(rate);
      revealControls();
    },
    [revealControls]
  );

  const toggleFullscreen = useCallback(async () => {
    const stage = stageRef.current;
    const v = videoRef.current as (HTMLVideoElement & { webkitEnterFullscreen?: () => void }) | null;
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen();
      } else if (stage?.requestFullscreen) {
        await stage.requestFullscreen();
      } else if (v?.webkitEnterFullscreen) {
        v.webkitEnterFullscreen();
      }
    } catch {}
    revealControls();
  }, [revealControls]);

  const togglePiP = useCallback(async () => {
    const v = videoRef.current;
    if (!v || !document.pictureInPictureEnabled) return;
    try {
      if (document.pictureInPictureElement) {
        await document.exitPictureInPicture();
      } else {
        await v.requestPictureInPicture();
      }
    } catch {}
    revealControls();
  }, [revealControls]);

  useEffect(() => {
    const onFsChange = () => setIsFullscreen(Boolean(document.fullscreenElement));
    document.addEventListener("fullscreenchange", onFsChange);
    return () => document.removeEventListener("fullscreenchange", onFsChange);
  }, []);

  useEffect(() => {
    if (!isOpen) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (e.key === "Escape") {
        onClose();
        return;
      }
      if (!streamUrl || errorMsg) return;
      if (e.key === " " || e.key.toLowerCase() === "k") {
        e.preventDefault();
        togglePlay();
      } else if (e.key === "ArrowLeft" || e.key.toLowerCase() === "j") {
        e.preventDefault();
        seekBy(-10);
      } else if (e.key === "ArrowRight" || e.key.toLowerCase() === "l") {
        e.preventDefault();
        seekBy(10);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        handleVolumeChange(volume + 0.1);
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        handleVolumeChange(volume - 0.1);
      } else if (e.key.toLowerCase() === "m") {
        e.preventDefault();
        toggleMute();
      } else if (e.key.toLowerCase() === "f") {
        e.preventDefault();
        toggleFullscreen();
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKeyDown);
      clearHideTimer();
      if (seekFlashTimerRef.current !== null) window.clearTimeout(seekFlashTimerRef.current);
    };
  }, [
    isOpen,
    onClose,
    streamUrl,
    errorMsg,
    volume,
    togglePlay,
    seekBy,
    handleVolumeChange,
    toggleMute,
    toggleFullscreen,
    clearHideTimer,
  ]);

  useEffect(() => {
    if (!isOpen || !selectedId) return;
    let cancelled = false;
    setLoading(true);
    setBuffering(false);
    setErrorMsg(null);
    setStreamUrl(null);
    setIsEnded(false);
    setCurrentTime(0);
    setDuration(0);
    setBufferedEnd(0);
    setResumedAt(null);
    setControlsVisible(true);

    const endpoint = `${API_URL}${buildStreamSignEndpoint(mediaType, selectedId)}`;
    fetch(endpoint, { cache: "no-store" })
      .then(async (res) => {
        if (!res.ok) throw new Error(mapStreamErrorToUzbek(res.status));
        return res.json();
      })
      .then((data) => {
        if (!cancelled) {
          if (data?.stream_url) {
            setStreamUrl(data.stream_url);
          } else {
            setErrorMsg(mapStreamErrorToUzbek("unknown"));
          }
        }
      })
      .catch((err) => {
        if (!cancelled) setErrorMsg(err?.message || mapStreamErrorToUzbek("unknown"));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [isOpen, mediaType, selectedId]);

  const handleStageClick = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!streamUrl || loading || errorMsg) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const relX = (e.clientX - rect.left) / rect.width;
    const side: "left" | "right" = relX < 0.5 ? "left" : "right";
    const now = Date.now();
    if (now - lastTapRef.current.time < 280 && lastTapRef.current.side === side) {
      lastTapRef.current = { time: 0, side };
      seekBy(side === "left" ? -10 : 10);
      return;
    }
    lastTapRef.current = { time: now, side };
    togglePlay();
  };

  if (!isOpen || !mounted) return null;

  return createPortal(
    <div
      className="fixed inset-0 z-[110] flex items-center justify-center p-2 sm:p-6 overflow-y-auto overscroll-contain preserve-white"
      role="dialog"
      aria-modal="true"
      aria-label={`${title} video player`}
    >
      <div className="fixed inset-0 bg-black/90 backdrop-blur-xl cursor-pointer" onClick={onClose} />

      <div
        ref={stageRef}
        onMouseMove={() => isPlaying && revealControls()}
        className={`relative z-10 w-full bg-[#0E0F13] overflow-hidden ${
          isFullscreen
            ? "h-full max-w-none rounded-none flex flex-col justify-center"
            : "max-w-5xl rounded-2xl sm:rounded-3xl border border-white/15 shadow-[0_25px_70px_rgba(0,0,0,0.95)]"
        }`}
        onClick={(e) => e.stopPropagation()}
      >
        {/* Top Bar */}
        <div
          className={`flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b border-white/10 bg-black/75 transition-opacity duration-200 ${
            isFullscreen
              ? `absolute inset-x-0 top-0 z-20 ${controlsVisible ? "opacity-100" : "opacity-0 pointer-events-none"}`
              : ""
          }`}
        >
          <div className="flex items-center gap-2.5 min-w-0">
            <span className="w-2 h-2 rounded-full bg-[#E50914] shrink-0" />
            <h3 className="text-sm sm:text-base font-bold text-white truncate">{title}</h3>
          </div>

          <div className="flex items-center gap-2 ml-auto">
            {translations.length > 1 && (
              <div className="flex items-center gap-1.5 overflow-x-auto hide-scrollbar">
                {translations.map((tr) => {
                  const isActive = tr.id === selectedId;
                  return (
                    <button
                      key={tr.id}
                      type="button"
                      onClick={() => setSelectedId(tr.id)}
                      className={`px-2.5 py-1 rounded-full text-xs font-semibold whitespace-nowrap transition-all cursor-pointer border ${
                        isActive
                          ? "bg-[#E50914] text-white border-[#E50914] shadow-sm shadow-[#E50914]/30"
                          : "bg-white/10 text-slate-200 border-white/15 hover:bg-[#E50914]/80 hover:text-white"
                      }`}
                    >
                      {tr.language}
                    </button>
                  );
                })}
              </div>
            )}

            <button
              type="button"
              onClick={() => {
                triggerTelegramHaptic("light");
                openTelegramUrl(telegramUrl);
              }}
              className="px-2.5 py-1 rounded-full bg-white/10 hover:bg-[#E50914] text-white text-xs font-semibold transition-colors cursor-pointer shrink-0 flex items-center gap-1"
              title="Telegram botda ochish"
            >
              <span className="material-symbols-outlined text-[14px]">send</span>
              <span className="hidden sm:inline">Telegram</span>
            </button>

            <button
              type="button"
              onClick={onClose}
              className="w-8 h-8 rounded-full bg-white/10 hover:bg-[#E50914] text-white flex items-center justify-center transition-colors cursor-pointer shrink-0"
              aria-label="Playerni yopish"
            >
              <span className="material-symbols-outlined text-[18px]">close</span>
            </button>
          </div>
        </div>

        {/* Video Stage */}
        <div
          onClick={handleStageClick}
          className={`relative w-full bg-black flex items-center justify-center select-none ${
            isFullscreen ? "h-full" : "aspect-video"
          }`}
        >
          {loading && <MediaLoader variant="spinner" label="Video oqimi tayyorlanmoqda..." />}

          {!loading && errorMsg && (
            <div
              onClick={(e) => e.stopPropagation()}
              className="p-6 max-w-md text-center flex flex-col items-center gap-4"
            >
              <div className="w-12 h-12 rounded-2xl bg-[#E50914]/20 border border-[#E50914]/40 flex items-center justify-center text-[#E50914]">
                <span className="material-symbols-outlined text-2xl">error_outline</span>
              </div>
              <p className="text-xs sm:text-sm text-slate-200 leading-relaxed">{errorMsg}</p>
              <button
                type="button"
                onClick={() => {
                  triggerTelegramHaptic("medium");
                  openTelegramUrl(telegramUrl);
                }}
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-[#E50914] hover:bg-[#B80710] text-white text-xs sm:text-sm font-bold uppercase tracking-wider transition-all cursor-pointer shadow-lg shadow-[#E50914]/30"
              >
                <span className="material-symbols-outlined text-[18px]">send</span>
                <span>Telegram botda ko&apos;rish</span>
              </button>
            </div>
          )}

          {!loading && !errorMsg && streamUrl && (
            <>
              <video
                ref={videoRef}
                key={streamUrl}
                src={streamUrl}
                poster={posterUrl || undefined}
                autoPlay
                playsInline
                preload="metadata"
                onLoadedMetadata={(e) => {
                  const v = e.currentTarget;
                  setDuration(Number.isFinite(v.duration) ? v.duration : 0);
                  v.playbackRate = playbackRate;
                  const saved = getPlaybackProgress(playbackKey);
                  if (saved >= 5 && v.duration > 0 && saved < v.duration - 15) {
                    v.currentTime = saved;
                    setCurrentTime(saved);
                    setResumedAt(saved);
                  }
                }}
                onTimeUpdate={(e) => {
                  const v = e.currentTarget;
                  setCurrentTime(v.currentTime);
                  if (v.buffered.length > 0) {
                    setBufferedEnd(v.buffered.end(v.buffered.length - 1));
                  }
                  const now = Date.now();
                  if (now - lastSaveRef.current > 3000) {
                    lastSaveRef.current = now;
                    savePlaybackProgress(playbackKey, v.currentTime, v.duration);
                  }
                }}
                onPlay={() => {
                  setIsPlaying(true);
                  setIsEnded(false);
                  setBuffering(false);
                  revealControls();
                }}
                onPause={() => {
                  const v = videoRef.current;
                  if (v) savePlaybackProgress(playbackKey, v.currentTime, v.duration);
                  setIsPlaying(false);
                  clearHideTimer();
                  setControlsVisible(true);
                }}
                onWaiting={() => setBuffering(true)}
                onPlaying={() => setBuffering(false)}
                onCanPlay={() => setBuffering(false)}
                onEnded={() => {
                  clearPlaybackProgress(playbackKey);
                  setIsPlaying(false);
                  setIsEnded(true);
                  clearHideTimer();
                  setControlsVisible(true);
                }}
                onError={() => setErrorMsg(mapStreamErrorToUzbek("codec"))}
                className="w-full h-full object-contain bg-black cursor-pointer"
              />

              {/* Resume Toast */}
              {resumedAt !== null && !isEnded && (
                <div
                  onClick={(e) => e.stopPropagation()}
                  className="absolute top-3 left-3 z-20 flex items-center gap-2 px-3 py-1.5 rounded-full bg-black/80 border border-white/15 text-xs text-white backdrop-blur-md"
                >
                  <span>Davom ettirildi: {formatPlaybackTime(resumedAt)}</span>
                  <button
                    type="button"
                    onClick={() => {
                      clearPlaybackProgress(playbackKey);
                      setResumedAt(null);
                      seekTo(0);
                    }}
                    className="text-[#E50914] font-bold hover:underline cursor-pointer"
                  >
                    Boshidan
                  </button>
                  <button
                    type="button"
                    onClick={() => setResumedAt(null)}
                    aria-label="Xabarni yopish"
                    className="text-white/60 hover:text-white cursor-pointer"
                  >
                    <span className="material-symbols-outlined text-[14px]">close</span>
                  </button>
                </div>
              )}

              {/* Double-tap seek flash */}
              {seekFlash && (
                <div
                  className={`absolute top-1/2 -translate-y-1/2 z-20 pointer-events-none flex flex-col items-center gap-0.5 px-4 py-3 rounded-full bg-black/70 text-white ${
                    seekFlash === "left" ? "left-8" : "right-8"
                  }`}
                >
                  <span className="material-symbols-outlined text-[28px] text-[#E50914]">
                    {seekFlash === "left" ? "replay_10" : "forward_10"}
                  </span>
                  <span className="text-[11px] font-bold font-mono">
                    {seekFlash === "left" ? "-10s" : "+10s"}
                  </span>
                </div>
              )}

              {/* Buffering / Paused center indicator */}
              {buffering && !isEnded && (
                <div className="absolute inset-0 z-10 flex items-center justify-center pointer-events-none">
                  <div className="w-12 h-12 rounded-full border-4 border-white/20 border-t-[#E50914] animate-spin" />
                </div>
              )}

              {!isPlaying && !buffering && !isEnded && (
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    togglePlay();
                  }}
                  aria-label="Ijro etish"
                  className="absolute z-10 w-16 h-16 sm:w-20 sm:h-20 rounded-full bg-[#E50914]/90 hover:bg-[#E50914] text-white flex items-center justify-center shadow-2xl shadow-[#E50914]/40 transition-transform hover:scale-105 cursor-pointer"
                >
                  <span
                    className="material-symbols-outlined text-[38px] sm:text-[46px]"
                    style={{ fontVariationSettings: "'FILL' 1" }}
                  >
                    play_arrow
                  </span>
                </button>
              )}

              {/* End-of-episode overlay */}
              {isEnded && onNextEpisode && (
                <div
                  onClick={(e) => e.stopPropagation()}
                  className="absolute inset-0 z-30 bg-black/75 backdrop-blur-sm flex flex-col items-center justify-center gap-3 p-4 text-center"
                >
                  <p className="text-sm text-white/80">Qism yakunlandi</p>
                  <button
                    type="button"
                    onClick={onNextEpisode}
                    className="inline-flex items-center gap-2 px-6 py-3 rounded-xl bg-[#E50914] hover:bg-[#B80710] text-white text-sm font-bold shadow-lg shadow-[#E50914]/30 cursor-pointer"
                  >
                    <span className="material-symbols-outlined text-[20px]">skip_next</span>
                    <span>{nextEpisodeLabel || "Keyingi qism"}</span>
                  </button>
                </div>
              )}

              <VideoPlayerControls
                visible={controlsVisible || !isPlaying}
                isPlaying={isPlaying}
                isMuted={isMuted}
                volume={volume}
                currentTime={currentTime}
                duration={duration}
                bufferedEnd={bufferedEnd}
                playbackRate={playbackRate}
                isFullscreen={isFullscreen}
                pipSupported={pipSupported}
                nextEpisodeLabel={nextEpisodeLabel}
                onTogglePlay={togglePlay}
                onSeekTo={seekTo}
                onSeekBy={seekBy}
                onToggleMute={toggleMute}
                onVolumeChange={handleVolumeChange}
                onRateChange={handleRateChange}
                onTogglePiP={togglePiP}
                onToggleFullscreen={toggleFullscreen}
                onNextEpisode={onNextEpisode}
                onInteract={revealControls}
              />
            </>
          )}
        </div>
      </div>
    </div>,
    document.body
  );
}
