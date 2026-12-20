export function filterNavSectionsForMode<
  TItem extends { href: string },
  TSection extends { title: string | null; items: TItem[] }
>(sections: TSection[], simpleMode: boolean): TSection[];

export function inferAutoTaxonomy(
  details: Record<string, any>,
  categories?: { id: number; name: string }[],
  pages?: { id: number; title: string; slug?: string }[],
  mediaKind?: "movie" | "tv"
): { category_ids: number[]; page_ids: number[]; reason: string };

export function resolveMovieNextStep(item: {
  has_video?: boolean | null;
  source_topic_id?: number | null;
  publish_status?: string | null;
}): { action: "upload_video" | "open_topic" | "ready"; label: string };

export function buildBatchEpisodeNumbers(
  startNum: number,
  endNum: number,
  existingNumbers?: number[]
): number[];
