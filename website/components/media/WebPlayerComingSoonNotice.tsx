import React from "react";

export default function WebPlayerComingSoonNotice() {
  return (
    <div
      role="status"
      className="mt-2.5 sm:mt-3 inline-flex items-start sm:items-center gap-2 rounded-xl border border-white/15 bg-black/50 backdrop-blur-md px-3 py-2 text-[11px] sm:text-xs leading-snug text-slate-200 max-w-xl"
    >
      <span
        className="material-symbols-outlined shrink-0 text-[16px] text-[#E50914] mt-0.5 sm:mt-0"
        aria-hidden="true"
      >
        info
      </span>
      <span>
        Sayt playeri hozircha{" "}
        <strong className="font-semibold text-white">ishlab chiqilmoqda</strong>
        {" — tez kunda ishga tushadi. Hozircha Telegram bot orqali tomosha qilishingiz mumkin."}
      </span>
    </div>
  );
}
