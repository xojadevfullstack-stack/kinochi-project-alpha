import { fetchApi } from "@/lib/api";
import { notFound } from "next/navigation";
import Image from "next/image";
import { Metadata } from "next";
import CollectionTimelineView from "@/components/CollectionTimelineView";
import { BreadcrumbTitle } from "@/components/BreadcrumbContext";

type Props = {
  params: { slug: string };
};

export const revalidate = 60;

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  try {
    const col = await fetchApi(`/collections/${params.slug}`);
    return {
      title: `${col.name} - Voqealar Xronologiyasi | MediaPlus`,
      description:
        col.description ||
        `${col.name} film olami va uning barcha qismlari xronologik tartibda.`,
      openGraph: {
        title: `${col.name} - Voqealar Xronologiyasi`,
        description: col.description || `${col.name} kinoxronologiyasi.`,
        images: col.banner_url || col.poster_url ? [{ url: col.banner_url || col.poster_url }] : [],
      },
    };
  } catch (e) {
    return {
      title: "To'plam topilmadi - MediaPlus",
    };
  }
}

export default async function CollectionDetailPage({ params }: Props) {
  let collection;
  try {
    collection = await fetchApi(`/collections/${params.slug}`);
  } catch (err) {
    notFound();
  }

  const personRoleMap: Record<string, string> = {
    actor: "Aktyor",
    director: "Rejissyor",
    composer: "Bastakor",
    writer: "Ssenarist",
  };
  const roleLabel = personRoleMap[(collection.category_type || "").toLowerCase()] || null;
  const isPerson = Boolean(roleLabel);

  return (
    <div className="min-h-screen bg-transparent text-slate-900 dark:text-text-primary pt-3 sm:pt-4 pb-20">
      <BreadcrumbTitle path={`/collections/${params.slug}`} title={collection.name} />
      {/* Compact Hero Showcase Banner */}
      <div className="max-w-container-max mx-auto px-gutter mb-3 sm:mb-5">
        <div className="hero-stage preserve-white relative w-full rounded-2xl overflow-hidden border border-slate-900/15 dark:border-white/10 bg-[#0E0F13] shadow-lg">
          <div className="absolute inset-0 z-0 pointer-events-none">
            {collection.banner_url || collection.poster_url ? (
              <Image
                src={collection.banner_url || collection.poster_url}
                alt={collection.name}
                fill
                priority
                unoptimized
                className="object-cover opacity-55"
                style={{ objectPosition: "center 20%" }}
              />
            ) : null}
            <div className="absolute inset-0 bg-gradient-to-r from-[#0E0F13]/90 via-[#0E0F13]/70 to-[#0E0F13]/45" />
          </div>

          <div className="relative z-10 px-3.5 py-3 sm:px-6 sm:py-5 flex flex-row items-center gap-3.5 sm:gap-6">
            {/* Compact Poster or Person Portrait */}
            {collection.poster_url && (
              <div
                className={`${
                  isPerson
                    ? "w-16 h-16 sm:w-28 sm:h-28 md:w-32 md:h-32 rounded-full border-2 border-white/25"
                    : "w-20 sm:w-28 md:w-32 aspect-[2/3] rounded-xl border border-white/15"
                } bg-surface-container-high overflow-hidden shadow-xl relative shrink-0`}
              >
                <Image
                  src={collection.poster_url}
                  alt={collection.name}
                  fill
                  priority
                  sizes="(max-width: 768px) 80px, 128px"
                  unoptimized
                  className={isPerson ? "object-cover object-top" : "object-cover"}
                />
              </div>
            )}

            {/* Info Details */}
            <div className="flex-1 text-left min-w-0">
              <div className="flex flex-wrap items-center gap-1.5 sm:gap-2 mb-1 sm:mb-1.5">
                {roleLabel && (
                  <span className="inline-flex items-center text-[10px] sm:text-xs font-bold text-white bg-white/15 px-2 py-0.5 rounded-lg border border-white/20">
                    {roleLabel}
                  </span>
                )}
                <span className="inline-flex items-center gap-1 text-[10px] sm:text-xs font-bold text-white bg-[#E50914]/25 px-2 py-0.5 rounded-lg border border-[#E50914]/45">
                  <span className="w-1.5 h-1.5 rounded-full bg-[#E50914]" />
                  <span>{collection.items?.length || 0} {isPerson ? "ta media" : "ta qism"}</span>
                </span>
              </div>

              <h1 className="font-display-hero text-lg sm:text-2xl md:text-3xl font-black text-white tracking-tight leading-tight line-clamp-2 mb-0.5 sm:mb-1">
                {collection.name}
              </h1>

              <p className="text-slate-200 text-[11px] sm:text-sm max-w-3xl leading-snug line-clamp-2">
                {collection.description ||
                  "Ushbu koinotdagi barcha filmlar va ularning o'zaro bog'liqligi."}
              </p>
            </div>
          </div>
        </div>
      </div>

      {/* Main Timeline View with Dual Toggle */}
      <div className="max-w-container-max mx-auto px-gutter">
        <CollectionTimelineView
          collectionId={collection.id}
          initialItems={collection.items || []}
          collectionName={collection.name}
          collectionSlug={collection.slug}
          categoryType={collection.category_type}
        />
      </div>
    </div>
  );
}
