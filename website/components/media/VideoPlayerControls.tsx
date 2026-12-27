"use client";

import React, { useState } from "react";
import { PLAYBACK_SPEEDS, formatPlaybackTime } from "@/lib/streamHelpers.mjs";

interface VideoPlayerControlsProps {
  visible: boolean;
  isPlaying: boolean;
  isMuted: boolean;
  volume: number;
  currentTime: number;
  duration: number;
  bufferedEnd: number;
  playbackRate: number;
  isFullscreen: boolean;
  pipSupported: boolean;
  nextEpisodeLabel?: string;
  onTogglePlay: () => void;
  onSeekTo: (time: number) => void;
  onSeekBy: (delta: number) => void;
  onToggleMute: () => void;
  onVolumeChange: (val: number) => void;
  onRateChange: (rate: number) => void;
  onTogglePiP: () => void;
  onToggleFullscreen: () => void;
  onNextEpisode?: () => void;
  onInteract: () => void;
}

export default function VideoPlayerControls({
  visible,
  isPlaying,
  isMuted,
  volume,
  currentTime,
  duration,
  bufferedEnd,
  playbackRate,
  isFullscreen,
  pipSupported,
  nextEpisodeLabel,
  onTogglePlay,
  onSeekTo,
  onSeekBy,
  onToggleMute,
  onVolumeChange,
  onRateChange,
  onTogglePiP,
  onToggleFullscreen,
  onNextEpisode,
  onInteract,
}: VideoPlayerControlsProps) {
  const [speedOpen, setSpeedOpen] = useState(false);

  const safeDuration = Number.isFinite(duration) && duration > 0 ? duration : 0;
  const playedPct = safeDuration > 0 ? Math.min(100, (currentTime / safeDuration) * 100) : 0;
  const bufferedPct = safeDuration > 0 ? Math.min(100, (bufferedEnd / safeDuration) * 100) : 0;
  const volumeIcon = isMuted || volume <= 0 ? "volume_off" : volume < 0.5 ? "volume_down" : "volume_up";

  return (
    <div
      onClick={(e) => {
        e.stopPropagation();
        onInteract();
      }}
      onPointerMove={onInteract}
      className={`absolute inset-x-0 bottom-0 z-20 bg-gradient-to-t from-black/95 via-black/70 to-transparent px-3 sm:px-5 pt-10 pb-2.5 sm:pb-3.5 transition-opacity duration-200 ${
        visible ? "opacity-100 pointer-events-auto" : "opacity-0 pointer-events-none"
      }`}
    >
      {/* Seek Bar */}
      <div className="relative flex items-center h-5 mb-1.5 group">
        <div className="w-full h-1 sm:h-1.5 rounded-full bg-white/25 overflow-hidden relative">
          <div
            className="absolute inset-y-0 left-0 bg-white/40 transition-all duration-150"
            style={{ width: `${bufferedPct}%` }}
          />
          <div
            className="absolute inset-y-0 left-0 bg-[#E50914]"
            style={{ width: `${playedPct}%` }}
          />
        </div>
        <div
          className="absolute w-3.5 h-3.5 rounded-full bg-[#E50914] border-2 border-white shadow-md pointer-events-none transition-transform group-hover:scale-125 -translate-x-1/2"
          style={{ left: `${playedPct}%` }}
        />
        <input
          type="range"
          min={0}
          max={safeDuration || 100}
          step={0.5}
          value={safeDuration > 0 ? Math.min(currentTime, safeDuration) : 0}
          onChange={(e) => onSeekTo(Number(e.target.value))}
          aria-label="Videoni surish"
          className="absolute inset-0 w-full h-full opacity-0 cursor-pointer"
        />
      </div>

      {/* Controls Row */}
      <div className="flex items-center justify-between gap-1.5 sm:gap-3 text-white">
        <div className="flex items-center gap-1 sm:gap-2 min-w-0">
          <button
            type="button"
            onClick={onTogglePlay}
            aria-label={isPlaying ? "Pauza" : "Ijro etish"}
            className="w-8 h-8 sm:w-9 sm:h-9 rounded-full hover:bg-[#E50914]/90 flex items-center justify-center transition-colors cursor-pointer shrink-0"
          >
            <span className="material-symbols-outlined text-[22px] sm:text-[26px]" style={{ fontVariationSettings: "'FILL' 1" }}>
              {isPlaying ? "pause" : "play_arrow"}
            </span>
          </button>

          <button
            type="button"
            onClick={() => onSeekBy(-10)}
            aria-label="10 soniya orqaga"
            className="w-8 h-8 rounded-full hover:bg-white/15 flex items-center justify-center transition-colors cursor-pointer shrink-0"
            title="10 soniya orqaga (←)"
          >
            <span className="material-symbols-outlined text-[20px]">replay_10</span>
          </button>

          <button
            type="button"
            onClick={() => onSeekBy(10)}
            aria-label="10 soniya oldinga"
            className="w-8 h-8 rounded-full hover:bg-white/15 flex items-center justify-center transition-colors cursor-pointer shrink-0"
            title="10 soniya oldinga (→)"
          >
            <span className="material-symbols-outlined text-[20px]">forward_10</span>
          </button>

          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={onToggleMute}
              aria-label={isMuted ? "Ovozni yoqish" : "Ovozni o'chirish"}
              className="w-8 h-8 rounded-full hover:bg-white/15 flex items-center justify-center transition-colors cursor-pointer shrink-0"
              title="Ovoz (M)"
            >
              <span className="material-symbols-outlined text-[20px]">{volumeIcon}</span>
            </button>
            <input
              type="range"
              min={0}
              max={1}
              step={0.05}
              value={isMuted ? 0 : volume}
              onChange={(e) => onVolumeChange(Number(e.target.value))}
              aria-label="Ovoz balandligi"
              className="hidden sm:block w-16 accent-[#E50914] cursor-pointer h-1"
            />
          </div>

          <span className="text-[11px] sm:text-xs font-mono text-white/90 whitespace-nowrap ml-1">
            {formatPlaybackTime(currentTime)}
            <span className="text-white/45"> / {formatPlaybackTime(safeDuration)}</span>
          </span>
        </div>

        <div className="flex items-center gap-1 sm:gap-1.5 shrink-0">
          {onNextEpisode && (
            <button
              type="button"
              onClick={onNextEpisode}
              className="inline-flex items-center gap-1 px-2 sm:px-2.5 h-8 rounded-full bg-[#E50914] hover:bg-[#B80710] text-white text-[11px] font-bold transition-colors cursor-pointer"
              title={nextEpisodeLabel || "Keyingi qism"}
            >
              <span className="hidden md:inline max-w-[100px] truncate">{nextEpisodeLabel || "Keyingi"}</span>
              <span className="material-symbols-outlined text-[18px]">skip_next</span>
            </button>
          )}

          {/* Playback Speed */}
          <div className="relative">
            <button
              type="button"
              onClick={() => setSpeedOpen((prev) => !prev)}
              aria-label="Ijro tezligi"
              className="px-2 h-8 rounded-full bg-white/10 hover:bg-[#E50914] text-white text-[11px] font-bold font-mono transition-colors cursor-pointer"
            >
              {playbackRate}x
            </button>
            {speedOpen && (
              <div className="absolute bottom-10 right-0 bg-[#14161C]/95 border border-white/15 rounded-xl py-1 shadow-2xl min-w-[74px] backdrop-blur-md">
                {PLAYBACK_SPEEDS.map((rate) => {
                  const active = rate === playbackRate;
                  return (
                    <button
                      key={rate}
                      type="button"
                      onClick={() => {
                        onRateChange(rate);
                        setSpeedOpen(false);
                      }}
                      className={`w-full px-3 py-1.5 text-xs font-mono text-left transition-colors cursor-pointer ${
                        active ? "bg-[#E50914] text-white font-bold" : "text-slate-200 hover:bg-white/10"
                      }`}
                    >
                      {rate}x
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          {pipSupported && (
            <button
              type="button"
              onClick={onTogglePiP}
              aria-label="Mini oyna (PiP)"
              className="hidden sm:flex w-8 h-8 rounded-full hover:bg-white/15 items-center justify-center transition-colors cursor-pointer"
              title="Picture-in-Picture"
            >
              <span className="material-symbols-outlined text-[19px]">picture_in_picture_alt</span>
            </button>
          )}

          <button
            type="button"
            onClick={onToggleFullscreen}
            aria-label={isFullscreen ? "Kichraytirish" : "To'liq ekran"}
            className="w-8 h-8 rounded-full hover:bg-white/15 flex items-center justify-center transition-colors cursor-pointer"
            title="To'liq ekran (F)"
          >
            <span className="material-symbols-outlined text-[20px]">
              {isFullscreen ? "fullscreen_exit" : "fullscreen"}
            </span>
          </button>
        </div>
      </div>
    </div>
  );
}
