import { fetchApi, getPublicConfig } from "@/lib/api";
import Link from "next/link";
import RecommendationsSection from "@/components/recommendations/RecommendationsSection";
import ContinueWatchingSection from "@/components/home/ContinueWatchingSection";
import Top10PodiumSection from "@/components/home/Top10PodiumSection";
import HomeCollectionsRow from "@/components/home/HomeCollectionsRow";
import MediaMarqueeSection from "@/components/home/MediaMarqueeSection";
import MovieCard from "@/components/catalog/MovieCard";
import { isAdultContent } from "@/lib/adult";
import OnboardingSpotlight from "@/components/OnboardingSpotlight";
import HeroCarousel from "@/components/home/HeroCarousel";
import AnticipatedPremieresSection from "@/components/home/AnticipatedPremieresSection";
import NewYearShowcase from "@/components/NewYearShowcase";
import HomeCarouselRow from "@/components/home/HomeCarouselRow";
import { dedupeCatalogItems, resolveDynamicPageHref, sortCombinedCatalogItems } from "@/lib/catalogIsolationHelpers.mjs";

export const dynamic = "force-dynamic";

function toSlimCardItem(item: any) {
  return {
    id: item.id,
    title: item.title,
    poster_url: item.poster_url ?? null,
    code: item.code,
    short_code: item.short_code,
    is_series: !!item.is_series,
    imdb_rating: item.imdb_rating ?? null,
    tmdb_rating: item.tmdb_rating ?? null,
    release_year: item.release_year ?? null,
    genres: item.genres ?? null,
    is_18_plus: !!item.is_18_plus,
    trailer_url: item.trailer_url ?? null,
    categories: item.categories,
    pages: item.pages,
    page_title: item.page_title,
    page_slug: item.page_slug,
  };
}

function toTop10Item(item: any) {
  return {
    id: item.id,
    title: item.title,
    poster_url: item.poster_url ?? null,
    code: item.code,
    is_series: !!item.is_series,
    imdb_rating: item.imdb_rating ?? null,
    tmdb_rating: item.tmdb_rating ?? null,
    views_count: item.views_count ?? null,
    is_18_plus: !!item.is_18_plus,
    genres: item.genres ?? null,
    page_slug: item.page_slug,
    categories: item.categories,
    pages: item.pages,
  };
}

function toMarqueeItem(item: any) {
  return {
    id: item.id,
    title: item.title,
    poster_url: item.poster_url ?? null,
    code: item.code,
    is_series: !!item.is_series,
    is_18_plus: !!item.is_18_plus,
  };
}

type Movie = {
  id: number;
  title: string;
  original_title: string | null;
  description: string | null;
  imdb_rating: number | null;
  tmdb_rating: number | null;
  genres: string | null;
  release_year: number | null;
  poster_url: string | null;
  code: string;
  is_18_plus?: boolean;
  categories?: any[];
  created_at?: string;
  page_title?: string;
  page_slug?: string;
};

type Series = {
  id: number;
  title: string;
  description: string | null;
  poster_url: string | null;
  imdb_rating: number | null;
  release_year: number | null;
  is_18_plus?: boolean;
  categories?: any[];
  created_at?: string;
  page_title?: string;
  page_slug?: string;
};

const SECTION_TITLE_MAP: Record<string, string> = {
  anime: "Animelar",
  multfilm: "Multfilmlar",
  dorama: "Doramalar",
  cartoon: "Multfilmlar",
};

function normalizeSectionTitle(raw: string): string {
  const key = (raw || "").trim().toLowerCase();
  return SECTION_TITLE_MAP[key] || raw;
}

const MovieRow = ({
  title,
  items,
  isSeries = false,
  isDynamicPage = false,
  pageSlug = ""
}: {
  title: string;
  items: any[];
  isSeries?: boolean;
  isDynamicPage?: boolean;
  pageSlug?: string;
}) => {
  if (!items || items.length === 0) return null;

  const displayTitle = normalizeSectionTitle(title);
  const viewAllHref = isDynamicPage
    ? resolveDynamicPageHref(pageSlug, title)
    : (isSeries ? "/series" : "/movies");

  return (
    <HomeCarouselRow title={displayTitle} rightHref={viewAllHref}>
      {items.map((item, idx) => {
        const itemIsSeries = isDynamicPage ? !!item.is_series : isSeries;
        const normalizedItem = toSlimCardItem({
          ...item,
          is_series: itemIsSeries,
        });
        return (
          <div
            key={itemIsSeries ? `s-${item.id}` : `m-${item.code || item.id}`}
            className={`${idx >= 6 ? "hidden sm:block " : ""}w-[calc((100%-12px)/2.5)] sm:w-[170px] md:w-[200px] shrink-0 snap-start`}
          >
            <MovieCard item={normalizedItem} />
          </div>
        );
      })}
      <Link
        href={viewAllHref}
        className="w-[calc((100%-12px)/2.5)] sm:w-[170px] md:w-[200px] aspect-[2/3] shrink-0 snap-start rounded-2xl border-2 border-dashed border-slate-300 dark:border-primary/35 hover:border-primary bg-white/95 dark:bg-[#0E1117]/75 hover:bg-slate-50 dark:hover:bg-[#141824] p-2.5 sm:p-4 flex flex-col items-center justify-center text-center transition-all duration-300 group shadow-sm hover:shadow-lg"
      >
        <span className="material-symbols-outlined text-primary text-3xl sm:text-4xl mb-1.5 group-hover:scale-110 transition-transform">
          grid_view
        </span>
        <span className="text-xs sm:text-sm font-semibold text-slate-600 dark:text-gray-300 line-clamp-1 mb-2">
          {displayTitle}
        </span>
        <span className="inline-flex items-center gap-0.5 text-[11px] sm:text-xs font-bold text-primary group-hover:underline">
          <span className="sm:hidden">Barchasi</span>
          <span className="hidden sm:inline">Barchasini ko&apos;rish</span>
          <span className="material-symbols-outlined text-[14px]">chevron_right</span>
        </span>
      </Link>
    </HomeCarouselRow>
  );
};

export default async function Home() {
  const { bot_username: botUsername } = await getPublicConfig();
  let latestMovies: Movie[] = [];
  let latestSeries: Series[] = [];
  let globalMovies: Movie[] = [];
  let globalSeries: Series[] = [];
  let pagesData: any[] = [];
  let top10RawItems: any[] = [];
  let collectionsList: any[] = [];
  let featuredHeroSlides: any[] = [];
  let featuredPremieres: any[] = [];
  let anticipatedItems: any[] = [];
  let featuredTop10ByCategory: Record<string, any[]> | undefined = undefined;

  try {
    const [bundle, anticipatedRes] = await Promise.all([
      fetchApi("/pages/home-bundle"),
      fetchApi("/featured/anticipated?limit=12").catch(() => ({ items: [] })),
    ]);
    anticipatedItems = Array.isArray(anticipatedRes?.items) ? anticipatedRes.items : [];
    latestMovies = bundle?.movies || [];
    latestSeries = bundle?.series || [];
    globalMovies = bundle?.global_movies || [];
    globalSeries = bundle?.global_series || [];
    const rawCollections = bundle?.collections;
    collectionsList = Array.isArray(rawCollections) ? rawCollections : (rawCollections?.items || []);

    const dynamicBundles = Array.isArray(bundle?.dynamic_pages) ? bundle.dynamic_pages : [];
    const pageResults = dynamicBundles.map((entry: any) => {
      const page = entry?.page || {};
      const combined = [
        ...(entry?.movies || []).map((m: any) => ({
          ...m,
          is_series: false,
          page_title: page.title,
          page_slug: page.slug
        })),
        ...(entry?.series || []).map((s: any) => ({
          ...s,
          is_series: true,
          page_title: page.title,
          page_slug: page.slug
        }))
      ];
      const topPool = [
        ...(entry?.top_movies || []).map((m: any) => ({
          ...m,
          is_series: false,
          page_title: page.title,
          page_slug: page.slug
        })),
        ...(entry?.top_series || []).map((s: any) => ({
          ...s,
          is_series: true,
          page_title: page.title,
          page_slug: page.slug
        }))
      ];

      const sortedCombined = sortCombinedCatalogItems(combined);
      return {
        pageData: {
          ...page,
          items: sortedCombined.slice(0, 15)
        },
        topPool,
      };
    });

    pagesData = pageResults.map((r: any) => r.pageData);
    top10RawItems = [
      ...(bundle?.top10_global_movies || []).map((m: any) => ({ ...m, is_series: false })),
      ...(bundle?.top10_global_series || []).map((s: any) => ({ ...s, is_series: true })),
      ...(bundle?.top10_movies || []).map((m: any) => ({ ...m, is_series: false })),
      ...(bundle?.top10_series || []).map((s: any) => ({ ...s, is_series: true })),
      ...pageResults.flatMap((r: any) => r.topPool || []),
    ];
    if (Array.isArray(bundle?.featured?.hero?.all) && bundle.featured.hero.all.length > 0) {
      featuredHeroSlides = bundle.featured.hero.all;
    }
    if (Array.isArray(bundle?.featured?.premieres?.all) && bundle.featured.premieres.all.length > 0) {
      featuredPremieres = bundle.featured.premieres.all;
    }
    if (bundle?.featured?.top10 && typeof bundle.featured.top10 === "object") {
      const normalizedTop10: Record<string, any[]> = {};
      for (const [cat, list] of Object.entries(bundle.featured.top10)) {
        if (Array.isArray(list)) {
          normalizedTop10[cat] = list.map(toTop10Item);
        }
      }
      featuredTop10ByCategory = normalizedTop10;
    }
  } catch (error) {
    console.error("Error fetching data for home page:", error);
  }

  // Gather all recent items across global movies, global series, unpaged rows, and pages
  const rawRecentItems: any[] = [
    ...globalMovies.map((m) => ({ ...m, is_series: false })),
    ...globalSeries.map((s) => ({ ...s, is_series: true })),
    ...latestMovies.map((m) => ({ ...m, is_series: false })),
    ...latestSeries.map((s) => ({ ...s, is_series: true })),
    ...pagesData.flatMap((p) => p.items || [])
  ];

  // Deduplicate items across multiple categories/pages (e.g. Anime + Multfilm)
  const allRecentItems: any[] = dedupeCatalogItems(rawRecentItems);
  const sortedRecentItems = sortCombinedCatalogItems(allRecentItems);
  const top10Items: any[] = sortCombinedCatalogItems(dedupeCatalogItems(top10RawItems), "latest").map(toTop10Item);

  const heroSlides = featuredHeroSlides.length > 0
    ? featuredHeroSlides.slice(0, 10)
    : sortedRecentItems.slice(0, 10);

  // Yagona birlashtirilgan "Eng so'nggi premyeralar va yangiliklar" ro'yxati (Hero ostidagi ixcham slayder)
  const unifiedRecentItems = (
    featuredPremieres.length > 0
      ? dedupeCatalogItems([...featuredPremieres, ...sortedRecentItems])
      : sortedRecentItems.slice(1)
  )
    .slice(0, 24)
    .map(toSlimCardItem);
  const marqueeItems = sortedRecentItems.slice(0, 36).map(toMarqueeItem);

  return (
    <>
      {/* 0.5 NEW YEAR COUNTDOWN & FESTIVE SHOWCASE */}
      <NewYearShowcase />

      {/* 1. HERO CAROUSEL (#heroSlide) */}
      <HeroCarousel items={heroSlides} botUsername={botUsername} />

      {/* 1.5 TOP 10 EDITORIAL PODIUM */}
      <Top10PodiumSection items={top10Items} itemsByCategory={featuredTop10ByCategory} />

      {/* 1.75 ENG KUTILGAN PREMYERALAR (TMDb upcoming blockbusters) */}
      <AnticipatedPremieresSection items={anticipatedItems} />

      {/* ========================================================
          2. YAGONA BIRLASHTIRILGAN PREMYERALAR VA YANGILIKLAR SLIDERI
          (Hero banner ostida, ixcham va minimalist kartochkalar)
      ======================================================== */}
      {unifiedRecentItems.length > 0 && (
        <HomeCarouselRow
          title="Premyeralar va yangiliklar"
          rightHref="/catalog"
          rightLabel="Barchasi (Katalogda)"
          rightLabelMobile="Barchasi"
          rightIcon="arrow_forward"
          sectionClassName="max-w-container-max mx-auto px-gutter mb-12 sm:mb-16 mt-4"
          headerClassName="flex items-center justify-between mb-4 gap-2"
          titleClassName="font-headline-md text-base sm:text-xl md:text-2xl text-text-primary flex items-center gap-2 font-bold whitespace-nowrap"
          trackClassName="flex gap-2 sm:gap-4 overflow-x-auto snap-x hide-scrollbar pb-4 pt-1"
        >
          {unifiedRecentItems.map((item, idx) => (
            <div
              key={item.is_series ? `rec-s-${item.id}` : `rec-m-${item.code || item.id}`}
              className={`${idx >= 6 ? "hidden sm:block " : ""}w-[calc((100%-12px)/2.5)] sm:w-[170px] md:w-[200px] shrink-0 snap-start`}
            >
              <MovieCard item={item} />
            </div>
          ))}
          <Link
            href="/catalog"
            className="w-[calc((100%-12px)/2.5)] sm:w-[170px] md:w-[200px] aspect-[2/3] shrink-0 snap-start rounded-2xl border-2 border-dashed border-slate-300 dark:border-primary/35 hover:border-primary bg-white/95 dark:bg-[#0E1117]/75 hover:bg-slate-50 dark:hover:bg-[#141824] p-2.5 sm:p-4 flex flex-col items-center justify-center text-center transition-all duration-300 group shadow-sm hover:shadow-lg"
          >
            <span className="material-symbols-outlined text-primary text-3xl sm:text-4xl mb-1.5 group-hover:scale-110 transition-transform">
              movie_filter
            </span>
            <span className="text-xs sm:text-sm font-semibold text-slate-600 dark:text-gray-300 mb-2">
              Katalog
            </span>
            <span className="inline-flex items-center gap-0.5 text-[11px] sm:text-xs font-bold text-primary group-hover:underline">
              <span className="sm:hidden">Barchasi</span>
              <span className="hidden sm:inline">Barchasini ko&apos;rish</span>
              <span className="material-symbols-outlined text-[14px]">chevron_right</span>
            </span>
          </Link>
        </HomeCarouselRow>
      )}

      {/* Personalized Recommendations (Only visible if authenticated) */}
      <ContinueWatchingSection />

      {/* To'plamlar (3D Fan Stack Row) */}
      <HomeCollectionsRow collections={collectionsList} />

      <RecommendationsSection />

      {/* Horizontal Scrolling Rows for Bo'limlar */}
      <div className="space-y-margin-desktop py-4 relative z-20 bg-transparent">
        <MovieRow title="Kinolar" items={latestMovies} />
        <MovieRow title="Seriallar" items={latestSeries} isSeries={true} />

        {pagesData.map((page) => (
          <MovieRow
            key={page.id}
            title={page.title}
            items={page.items}
            isDynamicPage={true}
            pageSlug={page.slug}
          />
        ))}
      </div>

      {/* iTV Style 3-Row Bento Animated Marquee Section (Before Footer) */}
      <MediaMarqueeSection items={marqueeItems} />

      {/* Interactive First-Time Spotlight Onboarding */}
      <OnboardingSpotlight />
    </>
  );
}
