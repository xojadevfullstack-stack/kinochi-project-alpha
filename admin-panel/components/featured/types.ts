export type FeaturedSection = "hero" | "top10" | "premieres" | "popular_search";
export type FeaturedCategory = "all" | "movie" | "series" | "anime" | "dorama" | "cartoon";

export interface FeaturedMediaItem {
  id: number;
  title: string;
  description?: string | null;
  poster_url?: string | null;
  code?: string | null;
  short_code?: string | null;
  is_series: boolean;
  imdb_rating?: number | null;
  tmdb_rating?: number | null;
  release_year?: number | null;
  views_count?: number | null;
  genres?: string | null;
  is_18_plus?: boolean;
  categories?: { id: number; name: string; slug?: string | null }[];
  pages?: { id: number; title: string; slug: string }[];
  slot_position?: number;
  slot_source?: "manual" | "auto";
}

export type PinnedMap = Record<number, FeaturedMediaItem>;
export type SectionCategoryMap<T> = Record<FeaturedCategory, T>;

export interface PickerTarget {
  section: FeaturedSection;
  category: FeaturedCategory;
  position: number;
}

export interface DragPayload {
  origin: "picker" | "slot";
  section?: FeaturedSection;
  category?: FeaturedCategory;
  fromPos?: number;
  item: FeaturedMediaItem;
}
