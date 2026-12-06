"""Read-only catalog & SMM health diagnostic utility for Kinochi."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import re
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.api.v1.posters import should_localize_poster  # noqa: E402
from app.infrastructure.db.models.movie import MovieModel  # noqa: E402
from app.infrastructure.db.models.series import EpisodeModel, SeasonModel, SeriesModel  # noqa: E402
from app.infrastructure.db.models.smm import SmmClipJobModel  # noqa: E402

_CYRILLIC_WORD_RE = re.compile(r"[А-Яа-яЁё]{4,}")


def _to_utc_naive(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


async def collect_catalog_and_smm_health(
    session: AsyncSession,
    *,
    now: datetime | None = None,
    stale_generating_minutes: int = 15,
) -> dict[str, Any]:
    """Scan PostgreSQL/SQLite read-only for catalog defects and stalled SMM jobs."""
    ref_now = _to_utc_naive(now or datetime.now(timezone.utc))
    cutoff_gen = ref_now - timedelta(minutes=stale_generating_minutes)
    cutoff_sched = ref_now - timedelta(hours=24)

    series_rows = (
        await session.execute(select(SeriesModel.id, SeriesModel.title, SeriesModel.description, SeriesModel.poster_url, SeriesModel.tmdb_id, SeriesModel.publish_status))
    ).all()
    series_map = {r.id: r for r in series_rows}

    season_rows = (
        await session.execute(select(SeasonModel.id, SeasonModel.series_id, SeasonModel.season_number))
    ).all()
    ep_rows = (
        await session.execute(select(EpisodeModel.season_id, EpisodeModel.episode_number))
    ).all()
    eps_by_season: dict[int, set[int]] = {}
    for s_id, ep_num in ep_rows:
        eps_by_season.setdefault(s_id, set()).add(int(ep_num))

    missing_ep1_seasons: list[dict[str, Any]] = []
    seasons_with_gaps: list[dict[str, Any]] = []
    for sea in season_rows:
        s_row = series_map.get(sea.series_id)
        if not s_row or s_row.publish_status != "published":
            continue
        ep_set = eps_by_season.get(sea.id, set())
        if not ep_set:
            continue
        if sea.season_number == 1 and 1 not in ep_set:
            missing_ep1_seasons.append({
                "series_id": sea.series_id,
                "season_id": sea.id,
                "title": s_row.title,
                "min_ep": min(ep_set),
                "max_ep": max(ep_set),
                "count": len(ep_set),
            })
        start_ep = 1 if sea.season_number == 1 else min(ep_set)
        expected = set(range(start_ep, max(ep_set) + 1))
        missing = sorted(expected - ep_set)
        if missing:
            seasons_with_gaps.append({
                "series_id": sea.series_id,
                "season_id": sea.id,
                "season_number": sea.season_number,
                "title": s_row.title,
                "missing_episodes": missing,
            })

    cyrillic_series = [
        {"id": r.id, "title": r.title}
        for r in series_rows
        if r.publish_status == "published" and r.description and _CYRILLIC_WORD_RE.search(r.description)
    ]
    unlocalized_series_posters = [
        {"id": r.id, "title": r.title, "poster_url": r.poster_url}
        for r in series_rows
        if r.publish_status == "published" and should_localize_poster(r.tmdb_id, r.poster_url)
    ]

    movie_rows = (
        await session.execute(select(MovieModel.id, MovieModel.title, MovieModel.description, MovieModel.poster_url, MovieModel.tmdb_id, MovieModel.publish_status))
    ).all()
    cyrillic_movies = [
        {"id": r.id, "title": r.title}
        for r in movie_rows
        if r.publish_status == "published" and r.description and _CYRILLIC_WORD_RE.search(r.description)
    ]
    unlocalized_movies_posters = [
        {"id": r.id, "title": r.title, "poster_url": r.poster_url}
        for r in movie_rows
        if r.publish_status == "published" and should_localize_poster(r.tmdb_id, r.poster_url)
    ]

    smm_rows = (
        await session.execute(select(SmmClipJobModel))
    ).scalars().all()
    stuck_smm_generating: list[dict[str, Any]] = []
    overdue_smm_scheduled: list[dict[str, Any]] = []
    partial_failed_smm: list[dict[str, Any]] = []

    for job in smm_rows:
        upd = _to_utc_naive(job.updated_at)
        sched = _to_utc_naive(job.scheduled_at)
        if job.status == "generating" and upd and upd <= cutoff_gen:
            stuck_smm_generating.append({"id": job.id, "title": job.title, "stage": job.progress_stage})
        elif job.status == "scheduled" and sched and sched <= cutoff_sched:
            overdue_smm_scheduled.append({"id": job.id, "title": job.title, "scheduled_at": str(job.scheduled_at)})
        elif job.status == "completed" and isinstance(job.platforms_status, dict):
            failed_p = [
                p for p, info in job.platforms_status.items()
                if isinstance(info, dict) and info.get("status") in ("failed", "error")
            ]
            if failed_p:
                partial_failed_smm.append({"id": job.id, "title": job.title, "failed_platforms": failed_p})

    return {
        "missing_ep1_seasons": missing_ep1_seasons,
        "seasons_with_gaps": seasons_with_gaps,
        "cyrillic_series": cyrillic_series,
        "cyrillic_movies": cyrillic_movies,
        "unlocalized_series_posters": unlocalized_series_posters,
        "unlocalized_movies_posters": unlocalized_movies_posters,
        "stuck_smm_generating": stuck_smm_generating,
        "overdue_smm_scheduled": overdue_smm_scheduled,
        "partial_failed_smm": partial_failed_smm,
    }


def format_health_report_uz(report: dict[str, Any]) -> str:
    """Render concise Uzbek health summary from audit report."""
    lines = [
        "Kinochi Katalog & SMM Sog'liq Auditi (Read-Only):",
        f"- 1-qismsiz seriallar: {len(report['missing_ep1_seasons'])}",
        f"- Qism uzilishi bor mavsumlar: {len(report['seasons_with_gaps'])}",
        f"- Kirillcha tavsiflar (serial/film): {len(report['cyrillic_series'])}/{len(report['cyrillic_movies'])}",
        f"- Lokalizatsiya qilinmagan posterlar (serial/film): {len(report['unlocalized_series_posters'])}/{len(report['unlocalized_movies_posters'])}",
        f"- Qotib qolgan SMM generating/scheduled: {len(report['stuck_smm_generating'])}/{len(report['overdue_smm_scheduled'])}",
        f"- Qisman muvaffaqiyatsiz SMM postlar: {len(report['partial_failed_smm'])}",
    ]
    if report["missing_ep1_seasons"]:
        sample = ", ".join(f"#{r['series_id']} {r['title']}" for r in report["missing_ep1_seasons"][:5])
        lines.append(f"  Misal (1-qismsiz): {sample}")
    if report["stuck_smm_generating"]:
        sample_s = ", ".join(f"#{r['id']} {r['title']}" for r in report["stuck_smm_generating"][:5])
        lines.append(f"  Qotgan SMM: {sample_s}")
    return "\n".join(lines)


async def _main() -> None:
    import json
    from app.infrastructure.db.session import async_session_factory

    async with async_session_factory() as session:
        report = await collect_catalog_and_smm_health(session)
    if "--json" in sys.argv[1:]:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_health_report_uz(report))


if __name__ == "__main__":
    asyncio.run(_main())
