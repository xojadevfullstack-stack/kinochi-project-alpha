import { Suspense } from "react";
import { redirect } from "next/navigation";
import { fetchApi } from "@/lib/api";
import { Metadata } from "next";
import CatalogGrid from "@/components/catalog/CatalogGrid";
import { CatalogItem } from "@/lib/api/catalog";
import BackButton from "@/components/BackButton";
import HeroCarousel from "@/components/home/HeroCarousel";
import Top10PodiumSection from "@/components/home/Top10PodiumSection";
import SectionCarouselRow from "@/components/catalog/SectionCarouselRow";
import LiveSearch from "@/components/LiveSearch";
import UnifiedFilterBar from "@/components/catalog/UnifiedFilterBar";
import { DEFAULT_GENRES, DEFAULT_YEARS, DEFAULT_MEDIA_TYPES } from "@/lib/filterConstants";
import {
  buildCatalogListQuery,
  getDedicatedTypeRedirectPath,
  sortCombinedCatalogItems,
} from "@/lib/catalogIsolationHelpers.mjs";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Multfilmlar - MediaPlus",
  description: "Bolalar va butun oila uchun sevimli multfilmlar hamda animatsion filmlar.",
};

export default async function CartoonsListPage({
  searchParams
}: {
  searchParams: { genre?: string; year?: string; search?: string; sort?: string; type?: string }
}) {
  const typeRedirect = getDedicatedTypeRedirectPath("/cartoons", searchParams.type, searchParams);
  if (typeRedirect) {
    redirect(typeRedirect);
  }

  let cartoons: CatalogItem[] = [];
  let total = 0;
  let categories: any[] = [];
  let heroItems: any[] = [];
  let top10Items: any[] = [];
  const pageSize = 36;

  try {
    const common = {
      limit: pageSize,
      categoryId: 22,
      genre: searchParams.genre,
      year: searchParams.year,
      search: searchParams.search,
      sort: searchParams.sort,
    };

    const [moviesData, seriesData, categoriesData, heroData, top10Data] = await Promise.all([
      fetchApi(buildCatalogListQuery("/movies", common)).catch((e) => {
        console.error("fetch cartoons failed:", e);
        return { items: [], total: 0 };
      }),
      fetchApi(buildCatalogListQuery("/series", common)).catch(() => ({ items: [], total: 0 })),
      fetchApi("/categories").catch(() => []),
      fetchApi("/featured/hero/cartoon").catch(() => ({ items: [] })),
      fetchApi("/featured/top10/cartoon").catch(() => ({ items: [] })),
    ]);

    const mItems = (moviesData?.items || []).map((m: any) => ({ ...m, is_series: false }));
    const sItems = (seriesData?.items || []).map((s: any) => ({ ...s, is_series: true }));

    cartoons = sortCombinedCatalogItems([...mItems, ...sItems], searchParams.sort);
    total = (moviesData?.total || 0) + (seriesData?.total || 0);
    categories = Array.isArray(categoriesData) ? categoriesData : (categoriesData?.items || []);
    heroItems = Array.isArray(heroData?.items) ? heroData.items : [];
    top10Items = Array.isArray(top10Data?.items) ? top10Data.items : [];
  } catch (err) {
    console.error("Failed to load cartoons:", err);
  }

  const selectedYear = searchParams.year;
  const selectedGenre = searchParams.genre;
  const activeGenreName = DEFAULT_GENRES.find((g) => g.id === selectedGenre)?.name;

  return (
    <div className="min-h-screen pt-24 sm:pt-28 pb-28 xl:pb-16 px-4 md:px-8 bg-background-obsidian text-text-primary">
      <div className="max-w-container-max mx-auto space-y-6">
        
        {/* Header Bar */}
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 pb-2 border-b border-white/10">
          <div className="flex items-center gap-3">
            <BackButton fallbackUrl="/catalog" />
            <div>
              <h1 className="text-2xl sm:text-3xl font-black text-text-primary font-headline-md tracking-tight flex items-center gap-2">
                <span className="material-symbols-outlined text-emerald-400 text-3xl">cruelty_free</span>
                <span>Multfilmlar</span>
              </h1>
              <p className="text-xs text-text-secondary mt-0.5">
                Bolalar va butun oila a&apos;zolari uchun quvnoq animatsion filmlar va multseriallar.
              </p>
            </div>
          </div>

          <div className="w-full md:w-80">
            <LiveSearch placeholder="Multfilmlardan qidirish..." className="w-full" />
          </div>
        </div>

        {/* Filter Bar */}
        <section className="relative z-20 space-y-3">
          <Suspense fallback={<div className="h-14 w-full bg-white/5 animate-pulse rounded-2xl" />}>
            <UnifiedFilterBar
              categories={categories}
              genres={DEFAULT_GENRES}
              years={DEFAULT_YEARS}
              types={DEFAULT_MEDIA_TYPES}
              selectedGenre={selectedGenre}
              selectedYear={selectedYear}
              selectedSort={searchParams.sort}
              baseUrl="/cartoons"
              totalItems={total}
            />
          </Suspense>
        </section>

        {heroItems.length > 0 && !searchParams.search && (
          <div className="-mx-4 md:-mx-8">
            <HeroCarousel items={heroItems} />
          </div>
        )}

        {top10Items.length > 0 && !searchParams.search && !selectedGenre && !selectedYear && (
          <div className="-mx-4 md:-mx-8">
            <Top10PodiumSection
              items={top10Items}
              title="TOP 10 MULTFILMLAR"
              subtitle="Eng sara va ommabop multfilmlar reytingi."
              hideTabs={true}
            />
          </div>
        )}

        {!searchParams.search && !selectedGenre && !selectedYear && cartoons.length > 0 && (
          <div className="space-y-8">
            <SectionCarouselRow
              title="So'nggi qo'shilganlar"
              items={[...cartoons].sort((a: any, b: any) => (b.release_year || 0) - (a.release_year || 0)).slice(0, 12)}
            />
            <SectionCarouselRow
              title="Yuqori reyting"
              items={[...cartoons].sort((a: any, b: any) => Number(b.imdb_rating || b.tmdb_rating || 0) - Number(a.imdb_rating || a.tmdb_rating || 0)).slice(0, 12)}
            />
          </div>
        )}

        {/* Results Header & Grid */}
        <div className="relative z-10 pt-2">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-base sm:text-lg font-bold text-text-primary font-headline-md flex items-center gap-2">
              <span className="w-1 h-5 bg-primary rounded-full block" />
              <span>
                {activeGenreName
                  ? `${activeGenreName} janridagi multfilmlar`
                  : selectedYear
                  ? `${selectedYear} yili multfilmlari`
                  : searchParams.search
                  ? `"${searchParams.search}" bo'yicha qidiruv`
                  : "Barcha multfilmlar"}
              </span>
            </h2>
            <span className="text-xs text-text-secondary">
              Topilgan multfilmlar: <strong className="text-white font-semibold">{total}</strong> ta
            </span>
          </div>

          <CatalogGrid
            key={`cartoons-${selectedGenre || 'all'}-${selectedYear || 'all'}-${searchParams.search || ''}-${searchParams.sort || 'all'}`}
            initialItems={cartoons}
            total={total}
            type="all"
            categoryId="22"
            genre={selectedGenre}
            year={selectedYear}
            search={searchParams.search}
            sort={searchParams.sort}
            pageSize={pageSize}
            emptyMessage="Ushbu mezon bo'yicha hozircha multfilmlar topilmadi."
          />
        </div>

      </div>
    </div>
  );
}
