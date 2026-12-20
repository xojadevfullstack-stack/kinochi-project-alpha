"use client";

import React, { useEffect, useRef, useState } from "react";

interface DraggableModalProps {
  isOpen: boolean;
  onClose: () => void;
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  children: React.ReactNode;
  footer?: React.ReactNode;
  maxWidthClass?: string;
  preventClose?: boolean;
  headerExtra?: React.ReactNode;
}

/**
 * Unified responsive modal:
 * - Desktop (md+): centered pop-up draggable by its header bar.
 * - Mobile (<md): ergonomic bottom-sheet with swipe-down handle to dismiss.
 */
export default function DraggableModal({
  isOpen,
  onClose,
  title,
  subtitle,
  children,
  footer,
  maxWidthClass = "max-w-lg",
  preventClose = false,
  headerExtra,
}: DraggableModalProps) {
  const [offset, setOffset] = useState({ x: 0, y: 0 });
  const [sheetPullY, setSheetPullY] = useState(0);
  const dragRef = useRef<{
    active: boolean;
    startX: number;
    startY: number;
    origX: number;
    origY: number;
  }>({ active: false, startX: 0, startY: 0, origX: 0, origY: 0 });
  const touchStartYRef = useRef<number | null>(null);

  useEffect(() => {
    if (!isOpen) {
      setOffset({ x: 0, y: 0 });
      setSheetPullY(0);
      return;
    }

    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !preventClose) {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);

    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [isOpen, onClose, preventClose]);

  useEffect(() => {
    const handlePointerMove = (e: PointerEvent) => {
      if (!dragRef.current.active) return;
      const dx = e.clientX - dragRef.current.startX;
      const dy = e.clientY - dragRef.current.startY;
      const maxX = Math.max(120, Math.floor(window.innerWidth * 0.35));
      const maxY = Math.max(80, Math.floor(window.innerHeight * 0.35));
      setOffset({
        x: Math.max(-maxX, Math.min(maxX, dragRef.current.origX + dx)),
        y: Math.max(-maxY, Math.min(maxY, dragRef.current.origY + dy)),
      });
    };

    const handlePointerUp = () => {
      dragRef.current.active = false;
    };

    window.addEventListener("pointermove", handlePointerMove);
    window.addEventListener("pointerup", handlePointerUp);
    return () => {
      window.removeEventListener("pointermove", handlePointerMove);
      window.removeEventListener("pointerup", handlePointerUp);
    };
  }, []);

  if (!isOpen) return null;

  const startDesktopDrag = (e: React.PointerEvent<HTMLDivElement>) => {
    if (window.innerWidth < 768) return;
    if ((e.target as HTMLElement).closest("button, a, input, select, textarea")) return;
    dragRef.current = {
      active: true,
      startX: e.clientX,
      startY: e.clientY,
      origX: offset.x,
      origY: offset.y,
    };
  };

  const handleTouchStart = (e: React.TouchEvent<HTMLDivElement>) => {
    if (preventClose) return;
    touchStartYRef.current = e.touches[0]?.clientY ?? null;
  };

  const handleTouchMove = (e: React.TouchEvent<HTMLDivElement>) => {
    if (preventClose || touchStartYRef.current === null) return;
    const delta = (e.touches[0]?.clientY ?? 0) - touchStartYRef.current;
    if (delta > 0) {
      setSheetPullY(Math.min(delta, 220));
    }
  };

  const handleTouchEnd = () => {
    if (!preventClose && sheetPullY >= 80) {
      setSheetPullY(0);
      touchStartYRef.current = null;
      onClose();
      return;
    }
    setSheetPullY(0);
    touchStartYRef.current = null;
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-end md:items-center justify-center p-0 md:p-4 animate-in fade-in duration-150"
      onClick={() => {
        if (!preventClose) onClose();
      }}
      role="dialog"
      aria-modal="true"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        style={{
          transform: `translate3d(${offset.x}px, ${offset.y + sheetPullY}px, 0)`,
        }}
        className={`bg-surface-container-low border border-white/10 shadow-2xl w-full ${maxWidthClass} rounded-t-3xl md:rounded-2xl overflow-hidden flex flex-col max-h-[92dvh] md:max-h-[90vh] transition-transform duration-75`}
      >
        {/* Mobile swipe-down pill handle */}
        <div
          onTouchStart={handleTouchStart}
          onTouchMove={handleTouchMove}
          onTouchEnd={handleTouchEnd}
          className="md:hidden pt-2.5 pb-1 flex justify-center shrink-0 touch-none cursor-grab"
        >
          <span className="w-11 h-1.5 rounded-full bg-white/25" />
        </div>

        {/* Draggable header */}
        <div
          onPointerDown={startDesktopDrag}
          onTouchStart={handleTouchStart}
          onTouchMove={handleTouchMove}
          onTouchEnd={handleTouchEnd}
          className="px-4 sm:px-6 py-3.5 sm:py-4 border-b border-white/10 flex items-start justify-between gap-3 shrink-0 md:cursor-grab md:active:cursor-grabbing select-none bg-surface-container-lowest/40"
        >
          <div className="min-w-0 flex-1">
            <div className="text-base sm:text-lg font-bold text-text-primary flex items-center gap-2 truncate">
              {title}
            </div>
            {subtitle && (
              <p className="text-xs text-text-secondary mt-0.5 line-clamp-2">{subtitle}</p>
            )}
          </div>
          <div className="flex items-center gap-2 shrink-0">
            {headerExtra}
            <button
              type="button"
              onClick={() => {
                if (!preventClose) onClose();
              }}
              disabled={preventClose}
              className="p-1.5 rounded-xl bg-white/5 hover:bg-white/15 text-text-secondary hover:text-white transition-colors disabled:opacity-30 min-h-[36px] min-w-[36px] flex items-center justify-center"
              aria-label="Yopish"
            >
              <span className="material-symbols-outlined text-xl">close</span>
            </button>
          </div>
        </div>

        {/* Scrollable body */}
        <div className="p-4 sm:p-6 overflow-y-auto custom-scrollbar flex-1 min-h-0">
          {children}
        </div>

        {/* Optional sticky footer */}
        {footer && (
          <div className="px-4 sm:px-6 py-3.5 border-t border-white/10 bg-surface-container-lowest/60 shrink-0">
            {footer}
          </div>
        )}
      </div>
    </div>
  );
}
