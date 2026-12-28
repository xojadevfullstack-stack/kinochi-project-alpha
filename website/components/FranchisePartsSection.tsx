"use client";

import React from "react";
import MovieCard from "@/components/catalog/MovieCard";
import HomeCarouselRow from "@/components/home/HomeCarouselRow";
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
    tmdb_rating?: number | null;
    genres?: string | null;
  } | null;
  series?: {
    id: number;
    title: string;
    poster_url?: string | null;
    release_year?: number | null;
    imdb_rating?: number | null;
    tmdb_rating?: number | null;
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
}: {
  context: FranchiseContext | null;
  currentMovieCode: string;
}) {
  if (!context || !context.is_franchise || !context.timeline_items || context.timeline_items.length <= 1) {
    return null;
  }

  return (
    <HomeCarouselRow
      title="Franshiza qismlari"
      rightHref={`/collections/${context.collection_slug}`}
      rightLabel="Barchasi"
      titleClassName="font-headline-md text-lg sm:text-xl md:text-2xl text-text-primary flex items-center gap-2 font-bold whitespace-nowrap"
      sectionClassName="max-w-container-max mx-auto px-gutter my-8 sm:my-10 relative z-20"
    >
      {context.timeline_items.map((item) => {
        const movie = item.movie;
        const series = item.series;
        if (!movie && !series) return null;
        const catalogItem: CatalogItem = movie
          ? {
              id: movie.id,
              code: movie.code,
              title: movie.title,
              poster_url: movie.poster_url,
              release_year: movie.release_year,
              imdb_rating: movie.imdb_rating,
              tmdb_rating: movie.tmdb_rating,
              genres: movie.genres,
              is_series: false,
            }
          : {
              id: series!.id,
              title: series!.title,
              poster_url: series!.poster_url,
              release_year: series!.release_year,
              imdb_rating: series!.imdb_rating,
              tmdb_rating: series!.tmdb_rating,
              genres: "Serial",
              is_series: true,
            };

        return (
          <div
            key={item.id}
            className="w-[calc((100%-12px)/2.5)] sm:w-[170px] md:w-[200px] shrink-0 snap-start"
          >
            <MovieCard item={catalogItem} />
          </div>
        );
      })}
    </HomeCarouselRow>
  );
}
