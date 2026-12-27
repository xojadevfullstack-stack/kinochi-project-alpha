"use client";

import { useEffect, useState } from "react";
import { fetchApi } from "@/lib/api";

interface EpisodeGroup {
  id: string;
  name: string;
  episode_count: number;
  group_count: number;
  type: number;
}

export default function TmdbEpisodeGroupsBar({ seriesId }: { seriesId: number }) {
  const [groups, setGroups] = useState<EpisodeGroup[]>([]);

  useEffect(() => {
    let alive = true;
    fetchApi(`/content-lookup/episode-groups/${seriesId}`)
      .then((res) => {
        if (alive && Array.isArray(res)) setGroups(res);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [seriesId]);

  if (groups.length === 0) return null;

  return (
    <div className="max-w-container-max mx-auto px-gutter mt-4 mb-2 relative z-20">
      <div className="flex flex-wrap items-center gap-2 p-3 rounded-2xl bg-white/[0.04] border border-white/10">
        <span className="text-[11px] font-bold uppercase tracking-wider text-white/60 mr-1">
          Hikoya boblari (TMDb):
        </span>
        {groups.map((g) => (
          <span
            key={g.id}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xl bg-white/[0.06] border border-white/10 text-xs font-semibold text-white"
          >
            <span>{g.name}</span>
            <span className="text-[10px] text-white/50">
              ({g.group_count} bo&apos;lim • {g.episode_count} qism)
            </span>
          </span>
        ))}
      </div>
    </div>
  );
}
