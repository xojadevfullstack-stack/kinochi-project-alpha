export function isAnimeItem(item: any): boolean;
export function isDoramaItem(item: any): boolean;
export function isCartoonItem(item: any): boolean;
export function isDedicatedPagedItem(item: any): boolean;
export function filterTop10Items<T = any>(
  items: T[],
  filterType?: "all" | "movie" | "series" | "anime" | "dorama" | "cartoon"
): T[];
export function getDedicatedTypeRedirectPath(
  baseUrl: string,
  selectedType?: string | null,
  searchParams?: Record<string, string | number | undefined | null>
): string | null;
export function buildCatalogListQuery(
  endpoint: string,
  opts?: {
    skip?: number;
    limit?: number;
    pageId?: number | string | null;
    categoryId?: number | string | null;
    genre?: string | null;
    year?: string | number | null;
    search?: string | null;
    sort?: string | null;
    excludePaged?: boolean;
    excludeAnime?: boolean;
  }
): string;
export function formatReleaseDateUz(
  rawDate?: string | null,
  fallbackYear?: number | string | null
): string;
export function dedupeCatalogItems<T = any>(items: T[]): T[];
export function sortCombinedCatalogItems<T = any>(items: T[], sort?: string): T[];
