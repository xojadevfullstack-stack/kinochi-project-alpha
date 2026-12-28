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
  title: "Animelar - MediaPlus",
  description: "Eng sara yapon animatsiyasi, anime seriallari va filmlari katalogi.",
};

export default async function AnimeListPage({
  searchParams
}: {
  searchParams: { genre?: string; year?: string; search?: string; sort?: string; type?: string }
}) {
  const typeRedirect = getDedicatedTypeRedirectPath("/anime", searchParams.type, searchParams);
  if (typeRedirect) {
    redirect(typeRedirect);
  }

  let animes: CatalogItem[] = [];
  let total = 0;
  let categories: any[] = [];
  let heroItems: any[] = [];
  let top10Items: any[] = [];
  const pageSize = 36;

  try {
    const common = {
      limit: pageSize,
      categoryId: 2,
      genre: searchParams.genre,
      year: searchParams.year,
      search: searchParams.search,
      sort: searchParams.sort,
    };

    const [seriesData, moviesData, categoriesData, heroData, top10Data] = await Promise.all([
      fetchApi(buildCatalogListQuery("/series", common)).catch(() => ({ items: [], total: 0 })),
      fetchApi(buildCatalogListQuery("/movies", common)).catch(() => ({ items: [], total: 0 })),
      fetchApi("/categories").catch(() => []),
      fetchApi("/featured/hero/anime").catch(() => ({ items: [] })),
      fetchApi("/featured/top10/anime").catch(() => ({ items: [] })),
    ]);

    const sItems = (seriesData?.items || []).map((s: any) => ({ ...s, is_series: true }));
    const mItems = (moviesData?.items || []).map((m: any) => ({ ...m, is_series: false }));

    animes = sortCombinedCatalogItems([...sItems, ...mItems], searchParams.sort);
    total = (seriesData?.total || 0) + (moviesData?.total || 0);
    categories = Array.isArray(categoriesData) ? categoriesData : (categoriesData?.items || []);
    heroItems = Array.isArray(heroData?.items) ? heroData.items : [];
    top10Items = Array.isArray(top10Data?.items) ? top10Data.items : [];
  } catch (err) {
    console.error("Failed to load anime:", err);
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
                <span className="material-symbols-outlined text-violet-400 text-3xl">auto_awesome</span>
                <span>Animelar</span>
              </h1>
              <p className="text-xs text-text-secondary mt-0.5">
                Mashhur yapon anime seriallari va to&apos;liq metrajli animatsion filmlari.
              </p>
            </div>
          </div>

          <div className="w-full md:w-80">
            <LiveSearch placeholder="Animelardan qidirish..." className="w-full" />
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
              baseUrl="/anime"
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
              title="TOP 10 ANIMELAR"
              subtitle="Eng sara va ommabop animelar reytingi."
              hideTabs={true}
            />
          </div>
        )}

        {!searchParams.search && !selectedGenre && !selectedYear && animes.length > 0 && (
          <div className="space-y-8">
            <SectionCarouselRow
              title="So'nggi qo'shilganlar"
              items={[...animes].sort((a: any, b: any) => (b.release_year || 0) - (a.release_year || 0)).slice(0, 12)}
            />
            <SectionCarouselRow
              title="Yuqori reyting"
              items={[...animes].sort((a: any, b: any) => Number(b.imdb_rating || b.tmdb_rating || 0) - Number(a.imdb_rating || a.tmdb_rating || 0)).slice(0, 12)}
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
                  ? `${activeGenreName} janridagi animelar`
                  : selectedYear
                  ? `${selectedYear} yili animelari`
                  : searchParams.search
                  ? `"${searchParams.search}" bo'yicha qidiruv`
                  : "Barcha animelar"}
              </span>
            </h2>
            <span className="text-xs text-text-secondary">
              Topilgan animelar: <strong className="text-white font-semibold">{total}</strong> ta
            </span>
          </div>

          <CatalogGrid
            key={`anime-${selectedGenre || 'all'}-${selectedYear || 'all'}-${searchParams.search || ''}-${searchParams.sort || 'all'}`}
            initialItems={animes}
            total={total}
            type="all"
            categoryId="2"
            genre={selectedGenre}
            year={selectedYear}
            search={searchParams.search}
            sort={searchParams.sort}
            pageSize={pageSize}
            emptyMessage="Ushbu mezon bo'yicha hozircha animelar topilmadi."
          />
        </div>

      </div>
    </div>
  );
}
