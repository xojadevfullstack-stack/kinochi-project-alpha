"use client";

import { useState } from "react";
import TelegramWatchButton from "@/components/TelegramWatchButton";
import { triggerTelegramHaptic } from "@/lib/telegram";
import { useAuth } from "@/lib/auth/AuthProvider";
import {
  getStreamableTranslations,
  saveContinueWatching,
} from "@/lib/streamHelpers.mjs";
import WebVideoPlayerModal, {
  StreamTranslationItem,
} from "@/components/media/WebVideoPlayerModal";

export type Episode = {
  id: number;
  season_id: number;
  episode_number: number;
  title: string | null;
  duration: number | null;
  code: string;
  display_code?: string | null;
  translations?: any[];
};

export type Season = {
  id: number;
  series_id: number;
  season_number: number;
  title: string | null;
  description: string | null;
  poster_url: string | null;
  episode_count: number | null;
  episodes: Episode[];
};

interface SeasonEpisodesSectionProps {
  seasons: Season[];
  series: any;
  botUsername?: string;
  streamEnabled?: boolean;
}

export default function SeasonEpisodesSection({
  seasons,
  series,
  botUsername,
  streamEnabled,
}: SeasonEpisodesSectionProps) {
  const { botUsername: liveBotUsername, streamEnabled: liveStreamEnabled } = useAuth();
  const targetBotUser = liveBotUsername || botUsername || process.env.NEXT_PUBLIC_BOT_USERNAME || "MediaPlusOfficialBot";
  const isStreamActive = streamEnabled ?? liveStreamEnabled;
  const sortedSeasons = [...(seasons || [])].sort(
    (a, b) => a.season_number - b.season_number
  );

  const [activeSeasonId, setActiveSeasonId] = useState<number>(
    sortedSeasons[0]?.id || 0
  );
  const [playerState, setPlayerState] = useState<{
    episodeId: number;
    title: string;
    translations: StreamTranslationItem[];
    telegramUrl: string;
  } | null>(null);

  const activeSeason =
    sortedSeasons.find((s) => s.id === activeSeasonId) || sortedSeasons[0];

  if (!sortedSeasons || sortedSeasons.length === 0) {
    return (
      <section className="max-w-container-max mx-auto px-gutter py-6 sm:py-8 border-t border-slate-200 dark:border-white/5">
        <h2 className="text-xl sm:text-2xl font-bold text-slate-900 dark:text-text-primary mb-4 flex items-center gap-2.5">
          <span className="w-1.5 h-6 bg-primary rounded-full block"></span>
          Fasllar va Qismlar
        </h2>
        <div className="bg-white dark:bg-white/[0.03] border border-slate-200 dark:border-white/5 rounded-2xl p-8 sm:p-12 text-center text-slate-500 dark:text-text-secondary flex flex-col items-center justify-center">
          <span className="material-symbols-outlined text-3xl mb-2 opacity-40">hourglass_empty</span>
          <p className="text-sm sm:text-base">Hozircha qismlar yuklanmagan.</p>
        </div>
      </section>
    );
  }

  const episodes = [...(activeSeason?.episodes || [])].sort(
    (a, b) => a.episode_number - b.episode_number
  );

  return (
    <section data-tour="series-episodes" className="max-w-container-max mx-auto px-gutter py-4 sm:py-6">
      <div className="bg-white dark:bg-[#0E1117]/90 rounded-3xl border border-slate-200 dark:border-white/10 p-4 sm:p-6 shadow-sm dark:shadow-xl">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4 pb-3 border-b border-slate-200 dark:border-white/10">
          <h2 className="text-base sm:text-xl font-bold text-slate-900 dark:text-white flex items-center gap-2">
            <span className="w-1.5 h-5 bg-[#E50914] rounded-full block"></span>
            <span>Fasllar va Qismlar</span>
          </h2>
          <span className="text-xs text-slate-500 dark:text-gray-400">
            {activeSeason?.title || `${activeSeason?.season_number}-Mavsum`} • Jami <strong className="text-slate-900 dark:text-white font-mono">{episodes.length}</strong> ta qism
          </span>
        </div>

        {/* Season Selector Tabs */}
        {sortedSeasons.length > 1 && (
          <div className="flex items-center gap-1.5 sm:gap-2 overflow-x-auto hide-scrollbar pb-3 mb-3">
            {sortedSeasons.map((season) => {
              const isActive = season.id === activeSeason?.id;
              return (
                <button
                  key={season.id}
                  onClick={() => setActiveSeasonId(season.id)}
                  className={`px-3.5 py-1.5 rounded-full text-xs font-semibold whitespace-nowrap transition-all duration-200 border cursor-pointer ${
                    isActive
                      ? "bg-[#D20A13] dark:bg-[#E50914] text-white border-[#D20A13] dark:border-[#E50914] shadow-md shadow-primary/25"
                      : "bg-slate-100 dark:bg-white/5 hover:bg-slate-200 dark:hover:bg-white/10 text-slate-700 dark:text-gray-300 hover:text-slate-900 dark:hover:text-white border-slate-200 dark:border-white/10"
                  }`}
                >
                  {season.season_number}-Mavsum ({season.episodes?.length || 0})
                </button>
              );
            })}
          </div>
        )}

        {/* Episodes Grid: Prototype 4-column mobile layout */}
        {episodes.length === 0 ? (
          <div className="bg-slate-50 dark:bg-white/[0.03] border border-slate-200 dark:border-white/5 rounded-xl p-6 text-center text-slate-500 dark:text-text-secondary text-xs sm:text-sm">
            Bu faslga hozircha qismlar kiritilmagan.
          </div>
        ) : (
          <div id="episodesGrid" className="grid grid-cols-4 sm:grid-cols-5 md:grid-cols-6 lg:grid-cols-8 gap-1.5 sm:gap-2.5">
            {episodes.map((episode) => {
              const episodeCode = episode.code || episode.display_code || String(episode.id);
              const episodeLink = `https://t.me/${targetBotUser}?start=ep_${episodeCode}`;
              const streamable = getStreamableTranslations(episode.translations, { allowVps: Boolean(isStreamActive) });
              const epTitle = `${series.title} (${episode.episode_number}-qism)`;
              const cardClasses =
                "episode-card group relative flex flex-col justify-between p-1.5 sm:p-2.5 rounded-xl bg-slate-100/90 hover:bg-[#D20A13] dark:bg-white/[0.04] dark:hover:bg-[#E50914] border border-slate-200 dark:border-white/10 hover:border-[#D20A13] dark:hover:border-[#E50914] hover:shadow-lg hover:shadow-primary/20 transition-all duration-200 cursor-pointer overflow-hidden text-left";
              const cardInner = (
                <>
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-xs sm:text-base font-bold text-slate-900 dark:text-white group-hover:text-white transition-colors font-mono">
                      {episode.episode_number}
                    </span>
                    <span className="material-symbols-outlined text-slate-400 dark:text-white/35 group-hover:text-white group-hover:scale-110 transition-all text-[15px] sm:text-lg">
                      play_circle
                    </span>
                  </div>
                  <div className="flex items-center justify-between text-[9px] sm:text-[11px] text-slate-600 dark:text-text-secondary group-hover:text-white/90 w-full">
                    <span className="truncate group-hover:text-white transition-colors">
                      {episode.title && episode.title !== `${episode.episode_number}-qism`
                        ? episode.title
                        : `${episode.episode_number}-qism`}
                    </span>
                    {episode.duration && (
                      <span className="hidden sm:inline text-[10px] text-slate-400 dark:text-white/40 group-hover:text-white/80 shrink-0 ml-1 font-mono">
                        {episode.duration}m
                      </span>
                    )}
                  </div>
                </>
              );

              if (streamable.length > 0) {
                return (
                  <button
                    key={episode.id}
                    type="button"
                    onClick={() => {
                      triggerTelegramHaptic("medium");
                      saveContinueWatching({
                        id: series.id || episode.id,
                        code: episodeCode,
                        title: epTitle,
                        poster_url: activeSeason?.poster_url || series.poster_url || null,
                        is_series: true,
                        release_year: series.release_year || null,
                        imdb_rating: series.imdb_rating || series.tmdb_rating || null,
                        genres: series.categories?.[0]?.name || "Serial",
                        type: "episode",
                      });
                      setPlayerState({
                        episodeId: episode.id,
                        title: epTitle,
                        translations: streamable,
                        telegramUrl: episodeLink,
                      });
                    }}
                    className={cardClasses}
                  >
                    {cardInner}
                  </button>
                );
              }

              return (
                <TelegramWatchButton
                  key={episode.id}
                  url={episodeLink}
                  mediaTitle={epTitle}
                  mediaCode={episodeCode}
                  mediaId={episode.id}
                  seriesId={series.id}
                  mediaType="episode"
                  posterUrl={activeSeason?.poster_url || series.poster_url || ""}
                  releaseYear={series.release_year}
                  imdbRating={series.imdb_rating || series.tmdb_rating}
                  genres={series.categories?.[0]?.name || "Serial"}
                  className={cardClasses}
                >
                  {cardInner}
                </TelegramWatchButton>
              );
            })}
          </div>
        )}
      </div>
      {(() => {
        const currentIdx = playerState
          ? episodes.findIndex((ep) => ep.id === playerState.episodeId)
          : -1;
        const nextStreamable =
          currentIdx >= 0 && isStreamActive
            ? episodes
                .slice(currentIdx + 1)
                .map((ep) => ({ ep, streamable: getStreamableTranslations(ep.translations, { allowVps: Boolean(isStreamActive) }) }))
                .find((item) => item.streamable.length > 0)
            : undefined;
        const handleNextEpisode = nextStreamable
          ? () => {
              const ep = nextStreamable.ep;
              const nextCode = ep.code || ep.display_code || String(ep.id);
              const nextTitle = `${series.title} (${ep.episode_number}-qism)`;
              const nextLink = `https://t.me/${targetBotUser}?start=ep_${nextCode}`;
              saveContinueWatching({
                id: series.id || ep.id,
                code: nextCode,
                title: nextTitle,
                poster_url: activeSeason?.poster_url || series.poster_url || null,
                is_series: true,
                release_year: series.release_year || null,
                imdb_rating: series.imdb_rating || series.tmdb_rating || null,
                genres: series.categories?.[0]?.name || "Serial",
                type: "episode",
              });
              setPlayerState({
                episodeId: ep.id,
                title: nextTitle,
                translations: nextStreamable.streamable,
                telegramUrl: nextLink,
              });
            }
          : undefined;
        return (
          <WebVideoPlayerModal
            isOpen={Boolean(playerState)}
            onClose={() => setPlayerState(null)}
            mediaType="episode"
            title={playerState?.title || ""}
            posterUrl={activeSeason?.poster_url || series.poster_url || ""}
            translations={playerState?.translations || []}
            telegramUrl={playerState?.telegramUrl || `https://t.me/${targetBotUser}`}
            nextEpisodeLabel={
              nextStreamable ? `${nextStreamable.ep.episode_number}-qism` : undefined
            }
            onNextEpisode={handleNextEpisode}
          />
        );
      })()}
    </section>
  );
}
