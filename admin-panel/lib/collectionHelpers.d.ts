export type CollectionMode =
  | "theme"
  | "franchise"
  | "chronology"
  | "actor"
  | "director"
  | "composer"
  | "writer"
  | "studio";
export function slugifyCollectionName(name: string): string;
export function reorderItemsByDrag<T>(items: T[], fromIndex: number, toIndex: number): T[];
export function resolveCollectionMode(
  categoryType: string | null | undefined,
  isFranchise: boolean | null | undefined
): CollectionMode;
export function modeToBackendFields(mode: CollectionMode): {
  category_type: CollectionMode;
  is_franchise: boolean;
};
export function sortCollectionItemsByYear<
  T extends {
    movie?: { release_year?: number | null } | null;
    series?: { release_year?: number | null } | null;
  }
>(items: T[]): T[];
export function filterCollectionItemsByQuery<
  T extends {
    movie?: { title?: string | null; code?: string | null } | null;
    series?: { title?: string | null } | null;
    timeline_event_desc?: string | null;
  }
>(items: T[], query: string): T[];
export function toggleCollectionId(ids: number[], targetId: number): number[];
export function filterCollectionsByQuery<
  T extends { name?: string | null; slug?: string | null }
>(collections: T[], query: string): T[];
