"use client";

import React, { useRef, useState } from "react";
import { formatFileSize } from "@/lib/videoUploadHelpers.mjs";

interface FileDropzoneProps {
  file: File | null;
  onFileSelect: (file: File | null) => void;
  accept?: string;
  disabled?: boolean;
  label?: string;
  hint?: string;
}

export default function FileDropzone({
  file,
  onFileSelect,
  accept = "video/*,.mkv,.mov,.avi,.webm,.mp4,.m4v,.ts",
  disabled = false,
  label = "Video faylni shu yerga tashlang yoki tanlang",
  hint = "MP4, MKV, MOV, WEBM • Maksimal 2 GB",
}: FileDropzoneProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [isDragging, setIsDragging] = useState(false);

  const handleFiles = (files: FileList | null) => {
    if (disabled || !files || files.length === 0) return;
    onFileSelect(files[0]);
  };

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        if (!disabled) setIsDragging(true);
      }}
      onDragLeave={(e) => {
        e.preventDefault();
        setIsDragging(false);
      }}
      onDrop={(e) => {
        e.preventDefault();
        setIsDragging(false);
        handleFiles(e.dataTransfer?.files || null);
      }}
      onClick={() => {
        if (!disabled) inputRef.current?.click();
      }}
      role="button"
      tabIndex={disabled ? -1 : 0}
      onKeyDown={(e) => {
        if (!disabled && (e.key === "Enter" || e.key === " ")) {
          e.preventDefault();
          inputRef.current?.click();
        }
      }}
      className={`rounded-2xl border-2 border-dashed p-5 text-center transition-all cursor-pointer select-none ${
        disabled
          ? "opacity-50 cursor-not-allowed border-white/10 bg-surface-container"
          : isDragging
          ? "border-primary-container bg-primary-container/15 scale-[1.01]"
          : file
          ? "border-emerald-500/40 bg-emerald-500/5 hover:border-emerald-400/60"
          : "border-white/15 bg-surface-container hover:border-primary-container/60 hover:bg-white/[0.03]"
      }`}
    >
      <input
        ref={inputRef}
        type="file"
        accept={accept}
        disabled={disabled}
        onChange={(e) => handleFiles(e.target.files)}
        className="hidden"
      />

      {file ? (
        <div className="flex items-center justify-between gap-3 text-left">
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-10 h-10 rounded-xl bg-emerald-500/15 border border-emerald-500/30 text-emerald-400 flex items-center justify-center shrink-0">
              <span className="material-symbols-outlined text-xl">movie</span>
            </div>
            <div className="min-w-0">
              <p className="text-xs sm:text-sm font-semibold text-text-primary truncate">
                {file.name}
              </p>
              <p className="text-[11px] text-text-secondary font-mono">
                {formatFileSize(file.size)}
              </p>
            </div>
          </div>
          {!disabled && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                if (inputRef.current) inputRef.current.value = "";
                onFileSelect(null);
              }}
              className="px-2.5 py-1.5 rounded-lg bg-white/5 hover:bg-red-500/20 text-text-secondary hover:text-red-300 text-xs font-medium shrink-0 transition-colors"
            >
              O&apos;zgartirish
            </button>
          )}
        </div>
      ) : (
        <div className="flex flex-col items-center gap-2 py-2">
          <div className="w-12 h-12 rounded-2xl bg-primary-container/15 border border-primary-container/30 text-primary-container flex items-center justify-center">
            <span className="material-symbols-outlined text-2xl">cloud_upload</span>
          </div>
          <p className="text-xs sm:text-sm font-semibold text-text-primary">{label}</p>
          <p className="text-[11px] text-text-secondary">{hint}</p>
        </div>
      )}
    </div>
  );
}
