import { fetchApi } from "@/lib/api";
import { Metadata } from "next";
import CollectionsClientView from "@/components/CollectionsClientView";

export const metadata: Metadata = {
  title: "To'plamlar & Film Olamlari - MediaPlus",
  description:
    "Marvel, DC, Garri Potter, O'rta Yer, Forsaj va boshqa kino to'plamlarini rasmiy voqealar xronologiyasi bo'yicha tartib bilan tomosha qiling.",
};

export const dynamic = "force-dynamic";

interface Collection {
  id: number;
  name: string;
  slug: string;
  description?: string | null;
  poster_url?: string | null;
  banner_url?: string | null;
  is_franchise: boolean;
  category_type?: string;
  is_active: boolean;
  sort_order: number;
  items_count: number;
  posters?: string[];
}

export default async function CollectionsPage({
  searchParams,
}: {
  searchParams?: { type?: string };
}) {
  let collections: Collection[] = [];
  try {
    const raw = await fetchApi("/collections");
    if (Array.isArray(raw)) {
      collections = raw.filter((c: Collection) => c.is_active && c.items_count > 0);
    } else {
      collections = [];
    }
  } catch (err) {
    collections = [];
  }

  const initialCategory = searchParams?.type || null;

  return (
    <div className="min-h-screen bg-transparent text-slate-900 dark:text-text-primary pt-20 sm:pt-24 md:pt-28 pb-16">
      {/* Compact Hero Header */}
      <div className="max-w-container-max mx-auto px-gutter mb-4 sm:mb-6">
        <div className="callout-card relative rounded-2xl bg-white dark:bg-[#0E0F13] dark:bg-gradient-to-r dark:from-[#E50914]/15 dark:via-[#0E0F13] dark:to-[#09090B] border border-slate-200 dark:border-white/10 px-4 py-3.5 sm:px-6 sm:py-5 overflow-hidden shadow-sm dark:shadow-xl">
          <div className="hidden dark:block absolute -top-10 -right-10 w-56 h-56 bg-primary-container/15 rounded-full blur-3xl pointer-events-none"></div>

          <div className="relative z-10 max-w-2xl">
            <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-red-50 dark:bg-[#E50914]/15 border border-red-200 dark:border-[#E50914]/35 text-[#D20A13] dark:text-[#ff4d57] font-extrabold text-[10px] sm:text-[11px] uppercase tracking-wider mb-1.5 whitespace-nowrap">
              <span className="material-symbols-outlined text-[13px] sm:text-[14px]">auto_awesome_motion</span>
              <span>To&apos;plamlar &amp; Franshizalar</span>
            </div>
            <h1 className="font-display-hero text-xl sm:text-3xl font-black tracking-tight text-slate-900 dark:text-white mb-1 leading-tight">
              Film Olamlari &amp; To&apos;plamlar
            </h1>
            <p className="text-slate-600 dark:text-slate-300 text-xs sm:text-sm leading-snug sm:leading-relaxed line-clamp-2 sm:line-clamp-none">
              Dunyoning eng mashhur koinotlari (Marvel, DC, Garri Potter, Forsaj) hamda maxsus
              mavzuli to'plamlarni tomosha qiling va yangi qismlariga obuna bo'ling!
            </p>
          </div>
        </div>
      </div>

      {/* Category Hub or Drill-Down View */}
      <div className="max-w-container-max mx-auto px-gutter">
        <CollectionsClientView
          initialCollections={collections}
          initialCategory={initialCategory}
        />
      </div>
    </div>
  );
}
