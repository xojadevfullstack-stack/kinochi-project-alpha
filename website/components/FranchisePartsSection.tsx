"use client";

import React from "react";
import Link from "next/link";
import MovieCard from "@/components/catalog/MovieCard";
import { CatalogItem } from "@/lib/api/catalog";

interface FranchiseItem {
  id: number;
  chronological_order: number;
  release_order: number;
  timeline_event_desc?: string | null;
  movie?: {
    id: number;
    title: string;
    code: string;
    poster_url?: string | null;
    release_year?: number | null;
    imdb_rating?: number | null;
    genres?: string | null;
  } | null;
  series?: {
    id: number;
    title: string;
    poster_url?: string | null;
    release_year?: number | null;
    imdb_rating?: number | null;
  } | null;
}

interface FranchiseContext {
  collection_id: number;
  collection_name: string;
  collection_slug: string;
  is_franchise: boolean;
  current_chronological_order: number;
  current_release_order: number;
  timeline_event_desc?: string | null;
  total_parts: number;
  prev_item?: FranchiseItem | null;
  next_item?: FranchiseItem | null;
  timeline_items: FranchiseItem[];
}

export default function FranchisePartsSection({
  context,
  currentMovieCode,
}: {
  context: FranchiseContext | null;
  currentMovieCode: string;
}) {
  if (!context || !context.timeline_items || context.timeline_items.length <= 1) {
    return null;
  }

  return (
    <section className="max-w-container-max mx-auto px-gutter my-8 relative z-20">
      <div className="flex items-center justify-between gap-3 mb-4">
        <div className="flex items-center gap-2 min-w-0">
          <span className="w-1 h-5 rounded-full bg-[#E50914] shrink-0" />
          <h2 className="text-lg sm:text-xl font-black text-slate-900 dark:text-white tracking-tight truncate">
            Franshizaning boshqa qismlari
          </h2>
          <span className="text-xs font-semibold text-slate-500 dark:text-white/50 shrink-0">
            ({context.timeline_items.length})
          </span>
        </div>
        <Link
          href={`/collections/${context.collection_slug}`}
          className="text-xs font-semibold text-slate-600 dark:text-white/60 hover:text-[#E50914] transition-colors shrink-0"
        >
          {context.collection_name} →
        </Link>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-3 sm:gap-4">
        {context.timeline_items.map((item) => {
          const movie = item.movie;
          const series = item.series;
          if (!movie && !series) return null;
          const isCurrent = Boolean(
            movie?.code && movie.code.toUpperCase() === currentMovieCode.toUpperCase()
          );
          const catalogItem: CatalogItem = movie
            ? {
                id: movie.id,
                code: movie.code,
                title: movie.title,
                poster_url: movie.poster_url,
                release_year: movie.release_year,
                imdb_rating: movie.imdb_rating,
                genres: movie.genres,
                is_series: false,
              }
            : {
                id: series!.id,
                title: series!.title,
                poster_url: series!.poster_url,
                release_year: series!.release_year,
                imdb_rating: series!.imdb_rating,
                genres: "Serial",
                is_series: true,
              };

          return (
            <div
              key={item.id}
              className={`rounded-2xl transition-all ${
                isCurrent ? "ring-2 ring-[#E50914] ring-offset-2 ring-offset-transparent" : ""
              }`}
            >
              <MovieCard item={catalogItem} />
            </div>
          );
        })}
      </div>
    </section>
  );
}
