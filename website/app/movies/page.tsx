import { Suspense } from "react";
import { redirect } from "next/navigation";
import { fetchApi } from "@/lib/api";
import { Metadata } from "next";
import CatalogGrid from "@/components/catalog/CatalogGrid";
import { CatalogItem } from "@/lib/api/catalog";
import HeroCarousel from "@/components/home/HeroCarousel";
import Top10PodiumSection from "@/components/home/Top10PodiumSection";
import SectionCarouselRow from "@/components/catalog/SectionCarouselRow";
import LiveSearch from "@/components/LiveSearch";
import UnifiedFilterBar from "@/components/catalog/UnifiedFilterBar";
import { DEFAULT_GENRES, DEFAULT_YEARS, DEFAULT_MEDIA_TYPES } from "@/lib/filterConstants";
import {
  buildCatalogListQuery,
  getDedicatedTypeRedirectPath,
} from "@/lib/catalogIsolationHelpers.mjs";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Kinolar - MediaPlus",
  description: "Eng so'nggi va sara kinolarni tomosha qiling va saralang.",
};

type Category = {
  id: number;
  name: string;
};

export default async function MoviesListPage({
  searchParams
}: {
  searchParams: { category?: string; genre?: string; year?: string; search?: string; type?: string; page_id?: string; sort?: string }
}) {
  const typeRedirect = getDedicatedTypeRedirectPath("/movies", searchParams.type, searchParams);
  if (typeRedirect) {
    redirect(typeRedirect);
  }

  let movies: CatalogItem[] = [];
  let total = 0;
  let categories: Category[] = [];
  let heroItems: any[] = [];
  let top10Items: any[] = [];
  const pageSize = 36;
  
  try {
    const query = buildCatalogListQuery("/movies", {
      limit: pageSize,
      pageId: searchParams.page_id,
      categoryId: searchParams.category,
      genre: searchParams.genre,
      year: searchParams.year,
      search: searchParams.search,
      sort: searchParams.sort,
      excludePaged: true,
      excludeAnime: true,
    });

    const [moviesData, categoriesData, heroData, top10Data] = await Promise.all([
      fetchApi(query).catch((e) => {
        console.error("fetch movies failed:", e);
        return { items: [], total: 0 };
      }),
      fetchApi("/categories").catch((e) => {
        console.error("fetch categories failed:", e);
        return [];
      }),
      fetchApi("/featured/hero/movie").catch(() => ({ items: [] })),
      fetchApi("/featured/top10/movie").catch(() => ({ items: [] })),
    ]);
    movies = (moviesData?.items || []).map((m: any) => ({ ...m, is_series: false }));
    total = moviesData?.total ?? movies.length;
    categories = Array.isArray(categoriesData) ? categoriesData : (categoriesData?.items || []);
    heroItems = Array.isArray(heroData?.items) ? heroData.items : [];
    top10Items = Array.isArray(top10Data?.items) ? top10Data.items : [];
  } catch (error) {
    console.error("Failed to fetch movies or categories:", error);
  }

  const selectedYear = searchParams.year;
  const selectedCategory = searchParams.category;
  const selectedGenre = searchParams.genre;
  const selectedType = searchParams.type;

  const activeCategoryName = categories.find((c) => String(c.id) === String(selectedCategory))?.name;
  const activeTypeName = DEFAULT_MEDIA_TYPES.find((t) => t.id === selectedType)?.name;
  const activeGenreName = DEFAULT_GENRES.find((g) => g.id === selectedGenre)?.name;

  return (
    <div className="min-h-screen pt-24 sm:pt-28 pb-28 xl:pb-16 px-4 md:px-8 bg-background-obsidian text-text-primary">
      <div className="max-w-container-max mx-auto space-y-6">
        
        {/* Header Bar */}
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 pb-2 border-b border-white/10">
          <div>
            <h1 className="text-2xl sm:text-3xl font-black text-text-primary font-headline-md tracking-tight">
              Kinolar
            </h1>
            <p className="text-xs text-text-secondary mt-0.5">
              Bizning katta kinolar, seriallar va sara to&apos;plamlar kolleksiyamiz bilan tanishing.
            </p>
          </div>

          <div className="w-full md:w-80">
            <LiveSearch placeholder="Kinolardan qidirish..." className="w-full" />
          </div>
        </div>

        {/* Unified Compact Filtrlar Bar (Bo'limlar, Turi, Janrlar, Yillar) */}
        <section className="relative z-20 space-y-3">
          <Suspense fallback={<div className="h-14 w-full bg-white/5 animate-pulse rounded-2xl" />}>
            <UnifiedFilterBar
              genres={DEFAULT_GENRES}
              years={DEFAULT_YEARS}
              types={DEFAULT_MEDIA_TYPES}
              selectedGenre={selectedGenre}
              selectedYear={selectedYear}
              selectedType={selectedType}
              selectedSort={searchParams.sort}
              baseUrl="/movies"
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
              title="TOP 10 KINOLAR"
              subtitle="Eng sara va ommabop filmlar reytingi."
              hideTabs={true}
            />
          </div>
        )}

        {!searchParams.search && !selectedGenre && !selectedYear && movies.length > 0 && (
          <div className="space-y-8">
            <SectionCarouselRow
              title="So'nggi qo'shilganlar"
              items={[...movies].sort((a: any, b: any) => (b.release_year || 0) - (a.release_year || 0)).slice(0, 12)}
            />
            <SectionCarouselRow
              title="Yuqori reyting"
              items={[...movies].sort((a: any, b: any) => Number(b.imdb_rating || b.tmdb_rating || 0) - Number(a.imdb_rating || a.tmdb_rating || 0)).slice(0, 12)}
            />
          </div>
        )}

        {/* Results Header & Grid */}
        <div className="relative z-10 pt-2">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-base sm:text-lg font-bold text-text-primary font-headline-md flex items-center gap-2">
              <span className="w-1 h-5 bg-primary-container rounded-full block" />
              <span>
                {activeCategoryName
                  ? `${activeCategoryName} natijalari`
                  : activeTypeName
                  ? `${activeTypeName}`
                  : activeGenreName
                  ? `${activeGenreName} janridagi filmlar`
                  : selectedYear
                  ? `${selectedYear} yili filmlari`
                  : searchParams.search
                  ? `"${searchParams.search}" bo'yicha qidiruv`
                  : "Barcha kinolar"}
              </span>
            </h2>
            <span className="text-xs text-text-secondary">
              Topilgan kinolar: <strong className="text-white font-semibold">{total}</strong> ta
            </span>
          </div>

          <CatalogGrid 
            key={`movies-${selectedGenre || 'all'}-${selectedYear || 'all'}-${searchParams.search || ''}-${searchParams.sort || 'all'}`}
            initialItems={movies}
            total={total}
            type="movies"
            categoryId={selectedCategory}
            genre={selectedGenre}
            year={selectedYear}
            search={searchParams.search}
            sort={searchParams.sort}
            excludePaged={true}
            excludeAnime={true}
            pageSize={pageSize}
            emptyMessage="Ushbu mezon bo'yicha hozircha kinolar topilmadi."
          />
        </div>
        
      </div>
    </div>
  );
}
