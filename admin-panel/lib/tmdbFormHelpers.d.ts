export function normalizeTmdbId(
  value: number | string | null | undefined
): number | null;

export interface DuplicateLookupResponse {
  exact?: Array<{
    type: string;
    id: number;
    title: string;
    code?: string;
    year?: number | null;
    release_year?: number | null;
    tmdb_id?: number | null;
  }>;
  similar?: Array<{
    type: string;
    id: number;
    title: string;
    code?: string;
    year?: number | null;
    release_year?: number | null;
    tmdb_id?: number | null;
  }>;
}

export function filterDuplicateResults(
  dupRes: DuplicateLookupResponse | null | undefined,
  editingId: number | null | undefined,
  contentType: "movie" | "series"
): DuplicateLookupResponse | null;

export function mergeTmdbDetails<T extends Record<string, any>>(
  prev: T,
  incoming: Record<string, any>,
  options?: { fillEmptyOnly?: boolean }
): T;

export function parseOptionalInt(value: string | number | null | undefined): number | null;
export function parseOptionalFloat(value: string | number | null | undefined): number | null;

export function validateMovieFormClient(form: {
  title?: string;
  description?: string;
  poster_url?: string;
  genres?: string;
  category_ids?: number[];
  release_year?: number | string | null;
}): { valid: boolean; errors: Record<string, string>; firstError: string | null };
