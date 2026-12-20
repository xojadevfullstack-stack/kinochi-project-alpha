"""API v1 — SMM Video Autopilot endpoints (Dual-Mode Settings & Clip Jobs)."""
import asyncio
import hmac
import logging
import os
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin, get_db_session
from app.core.config import settings
from app.infrastructure.db.models.ingest_item import IngestItemModel
from app.infrastructure.db.models.smm import SmmClipJobModel, SmmSettingsModel

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/smm", tags=["smm"])


class SmmSettingsUpdate(BaseModel):
    mode: Literal["SEMI_AUTO", "FULL_AUTO"] | None = None
    clip_duration_sec: int | None = Field(default=None, ge=15, le=90)
    daily_limit: int | None = Field(default=None, ge=1, le=50)
    schedule_hours: list[str] | None = None
    enabled_platforms: list[str] | None = None
    auto_pick_from_catalog: bool | None = None
    copyright_shield: bool | None = None
    bot_username: str | None = None
    telegram_channel_id: str | None = None
    admin_telegram_id: str | None = None


class SmmClipJobCreate(BaseModel):
    media_type: Literal["movie", "series", "episode"] = "movie"
    media_id: int | None = None
    movie_code: str
    title: str
    clip_mode: Literal["scene", "facts", "tavsiya", "bilasizmi", "yangiliklar", "kadr_ortida"] = "scene"
    hook_text: str | None = None
    start_sec: float = 0.0
    duration_sec: float | None = None
    clip_path: str | None = None
    caption: str | None = None
    generate: bool = False


class SmmApproveRequest(BaseModel):
    publish_now: bool = False
    scheduled_at: datetime | None = None
    caption: str | None = None
    telegram_user_id: int | None = None


class SmmBotRejectRequest(BaseModel):
    telegram_user_id: int | None = None


class SmmBotRecutRequest(BaseModel):
    start_sec: float | None = Field(default=None, ge=0.0)
    duration_sec: float | None = Field(default=None, ge=10.0, le=90.0)
    telegram_user_id: int | None = None


class SmmRecutRequest(BaseModel):
    start_sec: float | None = Field(default=None, ge=0.0)
    duration_sec: float | None = Field(default=None, ge=10.0, le=90.0)


async def _get_or_create_settings(db: AsyncSession) -> SmmSettingsModel:
    row = (await db.execute(select(SmmSettingsModel).where(SmmSettingsModel.id == 1))).scalar_one_or_none()
    if row is None:
        row = SmmSettingsModel(id=1)
        db.add(row)
        await db.flush()
    return row


async def _get_job_or_404(db: AsyncSession, job_id: int) -> SmmClipJobModel:
    job = (await db.execute(select(SmmClipJobModel).where(SmmClipJobModel.id == job_id))).scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="SMM clip job topilmadi")
    return job


@router.get("/settings")
async def get_smm_settings(db: AsyncSession = Depends(get_db_session), _admin: dict = Depends(get_current_admin)):
    return await _get_or_create_settings(db)


@router.get("/stats")
async def get_smm_social_stats(
    days: int = Query(0, ge=0, le=365),
    db: AsyncSession = Depends(get_db_session),
    _admin: dict = Depends(get_current_admin),
):
    """Return cached/persisted SMM clip social statistics across connected platforms."""
    from app.core.smm_stats import summarize_smm_social_stats

    return await summarize_smm_social_stats(db, days=days)


@router.get("/tokens-status")
async def get_smm_tokens_status_endpoint(
    force: bool = Query(False),
    _admin: dict = Depends(get_current_admin),
):
    """Inspect non-secret token health and expiration timestamps for SMM integrations."""
    from app.core.smm_tokens import get_all_smm_tokens_status

    return await get_all_smm_tokens_status(force=force)


class MakeStatsIngestRequest(BaseModel):
    platform: Literal["facebook", "instagram"]
    items: list[dict[str, Any]] = Field(default_factory=list)


@router.post("/stats/sync")
async def sync_smm_social_stats_endpoint(
    force: bool = Query(False),
    include_make: bool = Query(False),
    db: AsyncSession = Depends(get_db_session),
    _admin: dict = Depends(get_current_admin),
):
    """Sync live SMM clip statistics from Zernio, Telegram, optional YouTube, and Make Router."""
    from app.core.smm_stats import sync_smm_social_stats

    return await sync_smm_social_stats(db, force=force, include_make=include_make)


@router.post("/stats/make-ingest")
async def ingest_make_social_stats(
    payload: MakeStatsIngestRequest,
    x_bot_secret: str | None = Header(default=None, alias="X-Bot-Secret"),
    db: AsyncSession = Depends(get_db_session),
):
    """Receive Facebook/Instagram post metrics pushed directly from a Make HTTP module."""
    _verify_bot_secret(x_bot_secret)
    from app.core.smm_stats import apply_make_stats_ingest

    return await apply_make_stats_ingest(db, payload.platform, payload.items)


@router.put("/settings")
async def update_smm_settings(
    payload: SmmSettingsUpdate,
    db: AsyncSession = Depends(get_db_session),
    _admin: dict = Depends(get_current_admin),
):
    row = await _get_or_create_settings(db)
    for field, val in payload.model_dump(exclude_unset=True).items():
        setattr(row, field, val)
    await db.flush()
    await db.refresh(row)
    return row


@router.get("/jobs")
async def list_smm_jobs(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db_session),
    _admin: dict = Depends(get_current_admin),
):
    stmt = select(SmmClipJobModel).order_by(SmmClipJobModel.id.desc()).limit(limit)
    if status_filter and status_filter != "all":
        stmt = stmt.where(SmmClipJobModel.status == status_filter)
    return (await db.execute(stmt)).scalars().all()


def _ensure_repo_root_on_path() -> None:
    repo_root = str(Path(__file__).resolve().parents[4])
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)


def _get_worker_state_safe() -> dict:
    try:
        _ensure_repo_root_on_path()
        from scraper.smm_worker import get_smm_worker_state
        return get_smm_worker_state()
    except Exception as exc:
        return {
            "enabled": os.getenv("SMM_AUTOPILOT_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"},
            "running": False,
            "has_smm_session": bool(os.getenv("SMM_TELEGRAM_STRING_SESSION", "").strip()),
            "last_error": f"{type(exc).__name__}: {exc}",
        }


def _get_catalog_worker_state_safe() -> dict:
    try:
        _ensure_repo_root_on_path()
        from scraper.catalog_worker import get_catalog_worker_state
        return get_catalog_worker_state()
    except Exception as exc:
        return {
            "enabled": os.getenv("RENDER_CATALOG_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"},
            "running": False,
            "last_error": f"{type(exc).__name__}: {exc}",
        }


async def _bg_publish_job(job_id: int) -> None:
    """Run immediate non-blocking clip restore + multi-platform publish after HTTP response."""
    if os.getenv("APP_ENV") == "testing":
        return
    try:
        _ensure_repo_root_on_path()
        from app.core.quota_budget import get_render_media_lock
        from app.infrastructure.db.session import async_session_factory
        from scraper.smm_worker import process_publish_job

        async with get_render_media_lock():
            async with async_session_factory() as db:
                cfg = await _get_or_create_settings(db)
                job = (await db.execute(select(SmmClipJobModel).where(SmmClipJobModel.id == job_id))).scalar_one_or_none()
                if not job:
                    return
                target = (job.clip_path or f"uploads/smm/clip_{job.id}.mp4").strip()
                if not os.path.exists(target) and getattr(job, "clip_storage_message_id", None):
                    await _restore_clip_from_telegram(target, int(job.clip_storage_message_id))
                base_url = os.getenv("PUBLIC_API_BASE_URL", "https://kinochi-project-alpha.onrender.com").strip()
                await process_publish_job(db, job, cfg, base_public_url=base_url)
                await db.commit()
    except Exception as exc:
        logger.warning("Background immediate publish failed for job #%s: %s", job_id, exc)


@router.get("/progress")
async def get_smm_progress(db: AsyncSession = Depends(get_db_session), _admin: dict = Depends(get_current_admin)):
    """Return live Cycle 1 (Autopilot ingest) and Cycle 2 (SMM clip) progress snapshot."""
    ingest_counts = dict(
        (
            await db.execute(
                select(IngestItemModel.status, func.count()).group_by(IngestItemModel.status)
            )
        ).all()
    )
    active_ingest = (
        await db.execute(
            select(IngestItemModel)
            .where(IngestItemModel.status == "in_progress")
            .order_by(IngestItemModel.updated_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    job_counts = dict(
        (
            await db.execute(
                select(SmmClipJobModel.status, func.count()).group_by(SmmClipJobModel.status)
            )
        ).all()
    )
    active_jobs = (
        await db.execute(
            select(SmmClipJobModel)
            .where(SmmClipJobModel.status.in_(("generating", "publishing")))
            .order_by(SmmClipJobModel.id.asc())
            .limit(10)
        )
    ).scalars().all()

    return {
        "cycle1": {
            "in_progress": int(ingest_counts.get("in_progress", 0) or 0),
            "queued": int(ingest_counts.get("queued", 0) or 0),
            "published": int(ingest_counts.get("published", 0) or 0),
            "needs_review": int(ingest_counts.get("needs_review", 0) or 0),
            "current_item": (
                {
                    "id": active_ingest.id,
                    "title": active_ingest.title,
                    "source": active_ingest.source,
                    "media_type": active_ingest.media_type,
                }
                if active_ingest
                else None
            ),
        },
        "cycle2": {
            "generating": int(job_counts.get("generating", 0) or 0),
            "waiting_approval": int(job_counts.get("waiting_approval", 0) or 0),
            "scheduled": int(job_counts.get("scheduled", 0) or 0),
            "publishing": int(job_counts.get("publishing", 0) or 0),
            "completed": int(job_counts.get("completed", 0) or 0),
            "failed": int(job_counts.get("failed", 0) or 0),
            "active_jobs": [
                {
                    "id": j.id,
                    "clip_number": getattr(j, "clip_number", None),
                    "media_type": j.media_type,
                    "movie_code": j.movie_code,
                    "title": j.title,
                    "status": j.status,
                    "progress_pct": int(getattr(j, "progress_pct", 0) or 0),
                    "progress_stage": getattr(j, "progress_stage", None) or "",
                }
                for j in active_jobs
            ],
        },
        "worker": _get_worker_state_safe(),
        "catalog_worker": _get_catalog_worker_state_safe(),
    }


@router.post("/enqueue-unposted")
async def enqueue_unposted_smm_jobs_endpoint(
    limit: int = Query(200, ge=1, le=500),
    include_series: bool = Query(True),
    resume_paused: bool = Query(True),
    db: AsyncSession = Depends(get_db_session),
    _admin: dict = Depends(get_current_admin),
):
    """Queue all published eligible movies/series missing SMM clip jobs and resume paused jobs."""
    _ensure_repo_root_on_path()
    from scraper.smm_worker import enqueue_unposted_catalog_jobs

    res = await enqueue_unposted_catalog_jobs(
        db, limit=limit, include_series=include_series, resume_paused=resume_paused
    )
    await db.commit()
    return res


@router.post("/jobs", status_code=status.HTTP_201_CREATED)
async def create_smm_job(
    payload: SmmClipJobCreate,
    db: AsyncSession = Depends(get_db_session),
    _admin: dict = Depends(get_current_admin),
):
    cfg = await _get_or_create_settings(db)
    if payload.generate:
        initial_status = "generating"
        stage = "Navbatda (klipp kutilmoqda)"
    else:
        initial_status = "scheduled" if cfg.mode == "FULL_AUTO" else "waiting_approval"
        stage = None
    platforms = {p: {"enabled": True, "status": "pending", "post_id": None, "error": None} for p in cfg.enabled_platforms}
    data = payload.model_dump(exclude={"generate"})
    if data.get("duration_sec") is None:
        data["duration_sec"] = float(cfg.clip_duration_sec or 28)
    job = SmmClipJobModel(
        **data,
        status=initial_status,
        progress_pct=0,
        progress_stage=stage,
        platforms_status=platforms,
    )
    db.add(job)
    await db.flush()
    await db.refresh(job)
    return job


async def _apply_approve(db: AsyncSession, job: SmmClipJobModel, req: SmmApproveRequest) -> SmmClipJobModel:
    if req.caption is not None:
        job.caption = req.caption
    if req.scheduled_at is not None:
        job.scheduled_at = req.scheduled_at
    job.status = "publishing" if req.publish_now else "scheduled"
    job.progress_pct = 100
    job.progress_stage = "Kanalga yuborilmoqda" if req.publish_now else "Nashr navbatida"
    await db.flush()
    await db.refresh(job)
    return job


async def _apply_reject(db: AsyncSession, job: SmmClipJobModel) -> SmmClipJobModel:
    job.status = "rejected"
    job.progress_stage = "Rad etilgan"
    await db.flush()
    await db.refresh(job)
    return job


def _verify_bot_secret(x_bot_secret: str | None = Header(default=None, alias="X-Bot-Secret")) -> None:
    if not x_bot_secret or not settings.BOT_API_SECRET or not hmac.compare_digest(
        x_bot_secret.encode(), settings.BOT_API_SECRET.encode()
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Noto'g'ri bot kaliti")


@router.post("/jobs/{job_id}/approve")
async def approve_smm_job(
    job_id: int,
    background_tasks: BackgroundTasks,
    payload: SmmApproveRequest | None = None,
    db: AsyncSession = Depends(get_db_session),
    _admin: dict = Depends(get_current_admin),
):
    req = payload or SmmApproveRequest()
    job = await _get_job_or_404(db, job_id)
    updated = await _apply_approve(db, job, req)
    if req.publish_now:
        await db.commit()
        background_tasks.add_task(_bg_publish_job, updated.id)
    return updated


async def _apply_recut(
    db: AsyncSession,
    job: SmmClipJobModel,
    start_sec: float | None = None,
    duration_sec: float | None = None,
) -> SmmClipJobModel:
    job.start_sec = float(start_sec) if start_sec is not None else 0.0
    if duration_sec is not None:
        job.duration_sec = float(duration_sec)
    job.clip_path = None
    job.clip_storage_message_id = None
    job.scheduled_at = None
    job.error_message = None
    job.status = "generating"
    job.progress_pct = 0
    job.progress_stage = "Qayta kesish kutilmoqda"
    await db.flush()
    await db.refresh(job)
    return job


@router.post("/jobs/{job_id}/recut")
async def recut_smm_job(
    job_id: int,
    payload: SmmRecutRequest | None = None,
    db: AsyncSession = Depends(get_db_session),
    _admin: dict = Depends(get_current_admin),
):
    req = payload or SmmRecutRequest()
    job = await _get_job_or_404(db, job_id)
    return await _apply_recut(db, job, start_sec=req.start_sec, duration_sec=req.duration_sec)


@router.post("/jobs/{job_id}/reject")
async def reject_smm_job(
    job_id: int,
    db: AsyncSession = Depends(get_db_session),
    _admin: dict = Depends(get_current_admin),
):
    job = await _get_job_or_404(db, job_id)
    return await _apply_reject(db, job)


async def _verify_bot_admin_user(db: AsyncSession, telegram_user_id: int | None) -> None:
    if telegram_user_id is None:
        return
    cfg = await _get_or_create_settings(db)
    raw = ",".join(
        p
        for p in (
            cfg.admin_telegram_id or "",
            os.getenv("SMM_ADMIN_TELEGRAM_ID", ""),
            os.getenv("ADMIN_IDS", ""),
        )
        if str(p).strip()
    )
    allowed = {int(x.strip()) for x in raw.split(",") if x.strip().lstrip("-").isdigit()}
    if int(telegram_user_id) not in allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Ruxsat yo'q: bu tugma faqat admin uchun")


@router.post("/bot/jobs/{job_id}/approve")
async def bot_approve_smm_job(
    job_id: int,
    background_tasks: BackgroundTasks,
    payload: SmmApproveRequest | None = None,
    db: AsyncSession = Depends(get_db_session),
    _: None = Depends(_verify_bot_secret),
):
    req = payload or SmmApproveRequest()
    await _verify_bot_admin_user(db, req.telegram_user_id)
    job = await _get_job_or_404(db, job_id)
    updated = await _apply_approve(db, job, req)
    if req.publish_now:
        await db.commit()
        background_tasks.add_task(_bg_publish_job, updated.id)
    return updated


@router.post("/bot/jobs/{job_id}/reject")
async def bot_reject_smm_job(
    job_id: int,
    payload: SmmBotRejectRequest | None = None,
    db: AsyncSession = Depends(get_db_session),
    _: None = Depends(_verify_bot_secret),
):
    req = payload or SmmBotRejectRequest()
    await _verify_bot_admin_user(db, req.telegram_user_id)
    job = await _get_job_or_404(db, job_id)
    return await _apply_reject(db, job)


@router.post("/bot/jobs/{job_id}/recut")
async def bot_recut_smm_job(
    job_id: int,
    payload: SmmBotRecutRequest | None = None,
    db: AsyncSession = Depends(get_db_session),
    _: None = Depends(_verify_bot_secret),
):
    req = payload or SmmBotRecutRequest()
    await _verify_bot_admin_user(db, req.telegram_user_id)
    job = await _get_job_or_404(db, job_id)
    return await _apply_recut(db, job, start_sec=req.start_sec, duration_sec=req.duration_sec)


_RESTORE_LOCKS: dict[str, asyncio.Lock] = {}


async def _restore_clip_via_bot_api(dest_path: str, storage_chat_id: int | str, storage_msg_id: int) -> bool:
    """Restore <=20MB rendered clip via BOT_TOKEN forwardMessage + getFile without needing a Telethon session."""
    bot_token = (getattr(settings, "BOT_TOKEN", "") or os.getenv("BOT_TOKEN", "")).strip()
    if not bot_token or not storage_chat_id or not storage_msg_id:
        return False
    import httpx

    api_base = f"https://api.telegram.org/bot{bot_token}"
    tmp_path = f"{dest_path}.tmp.{uuid.uuid4().hex}"
    forwarded_msg_id: int | None = None
    os.makedirs(os.path.dirname(os.path.abspath(dest_path)), exist_ok=True)
    try:
        async with httpx.AsyncClient(timeout=45.0) as client:
            fwd = await client.post(
                f"{api_base}/forwardMessage",
                json={"chat_id": storage_chat_id, "from_chat_id": storage_chat_id, "message_id": int(storage_msg_id), "disable_notification": True},
            )
            fwd_json = fwd.json() if fwd.status_code == 200 else {}
            if not fwd_json.get("ok"):
                return False
            res = fwd_json.get("result") or {}
            forwarded_msg_id = res.get("message_id")
            media_obj = res.get("video") or res.get("document") or res.get("animation") or {}
            file_id = (media_obj.get("file_id") or "").strip()
            if not file_id:
                return False
            gf = await client.get(f"{api_base}/getFile", params={"file_id": file_id})
            gf_json = gf.json() if gf.status_code == 200 else {}
            file_path = ((gf_json.get("result") or {}).get("file_path") or "").strip()
            if not gf_json.get("ok") or not file_path:
                return False
            dl = await client.get(f"https://api.telegram.org/file/bot{bot_token}/{file_path.lstrip('/')}")
            if dl.status_code != 200 or not dl.content:
                return False
            with open(tmp_path, "wb") as fh:
                fh.write(dl.content)
            if os.path.getsize(tmp_path) > 0:
                os.replace(tmp_path, dest_path)
            return os.path.exists(dest_path) and os.path.getsize(dest_path) > 0
    except Exception as exc:
        logger.warning("SMM clip Bot API restore #%s failed: %s", storage_msg_id, exc)
        return False
    finally:
        if forwarded_msg_id:
            try:
                async with httpx.AsyncClient(timeout=10.0) as c_del:
                    await c_del.post(f"{api_base}/deleteMessage", json={"chat_id": storage_chat_id, "message_id": int(forwarded_msg_id)})
            except Exception:
                pass
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


async def _restore_clip_from_telegram(dest_path: str, storage_msg_id: int) -> bool:
    """Lazily restore rendered clip from Telegram Storage Channel with per-file lock against concurrent races."""
    if os.path.exists(dest_path) and os.path.getsize(dest_path) > 0:
        return True
    sess = (os.getenv("SMM_TELEGRAM_STRING_SESSION") or os.getenv("TELEGRAM_STRING_SESSION") or "").strip()
    api_id = settings.TELEGRAM_API_ID
    api_hash = (settings.TELEGRAM_API_HASH or "").strip()
    raw_chat = str(settings.STORAGE_CHANNEL_ID or "").strip()
    if not raw_chat or not storage_msg_id:
        return False
    storage_chat_id: int | str = int(raw_chat) if raw_chat.lstrip("-").isdigit() else raw_chat
    abs_dest = os.path.abspath(dest_path)
    lock = _RESTORE_LOCKS.setdefault(abs_dest, asyncio.Lock())
    async with lock:
        if os.path.exists(dest_path) and os.path.getsize(dest_path) > 0:
            return True
        if sess and api_id and api_hash:
            tmp_path = f"{dest_path}.tmp.{uuid.uuid4().hex}"
            try:
                from telethon import TelegramClient
                from telethon.sessions import StringSession

                os.makedirs(os.path.dirname(abs_dest), exist_ok=True)
                client = TelegramClient(StringSession(sess), int(api_id), api_hash)
                await client.connect()
                try:
                    msg = await client.get_messages(storage_chat_id, ids=int(storage_msg_id))
                    if msg and getattr(msg, "media", None):
                        await client.download_media(msg, file=tmp_path)
                        if os.path.exists(tmp_path) and os.path.getsize(tmp_path) > 0:
                            os.replace(tmp_path, dest_path)
                        if os.path.exists(dest_path) and os.path.getsize(dest_path) > 0:
                            return True
                finally:
                    await client.disconnect()
            except Exception as exc:
                logger.warning("SMM clip restore from Telegram #%s failed: %s", storage_msg_id, exc)
            finally:
                if os.path.exists(tmp_path):
                    try:
                        os.remove(tmp_path)
                    except OSError:
                        pass
        return await _restore_clip_via_bot_api(dest_path, storage_chat_id, int(storage_msg_id))


@router.api_route("/jobs/{job_id}/video", methods=["GET", "HEAD"])
async def stream_smm_job_video(
    job_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
):
    """Serve rendered 9:16 SMM preview MP4 (supports HEAD & GET, coalescing Storage restore)."""
    job = await _get_job_or_404(db, job_id)
    target = (job.clip_path or f"uploads/smm/clip_{job.id}.mp4").strip()
    if not os.path.exists(target) and getattr(job, "clip_storage_message_id", None):
        await _restore_clip_from_telegram(target, int(job.clip_storage_message_id))
    if not os.path.exists(target):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Klipp video fayli topilmadi")
    if request.method == "HEAD":
        return Response(
            status_code=status.HTTP_200_OK,
            media_type="video/mp4",
            headers={"Content-Length": str(os.path.getsize(target)), "Accept-Ranges": "bytes"},
        )
    return FileResponse(target, media_type="video/mp4", filename=f"clip_{job.id}.mp4")


@router.post("/channel-digest/flush")
async def flush_channel_digest_now(
    force: bool = True,
    db: AsyncSession = Depends(get_db_session),
    _admin: dict = Depends(get_current_admin),
):
    """Manually flush pending daily/batch Telegram channel digest entries."""
    from app.core.channel_digest import flush_due_channel_digest

    sent = await flush_due_channel_digest(db, force=force)
    await db.commit()
    return {"sent_batches": sent}


@router.post("/channel-digest/backfill-meta")
async def backfill_digest_media_meta_now(
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db_session),
    _admin: dict = Depends(get_current_admin),
):
    """Populate missing file_size_bytes & quality from Storage channel via Bot API."""
    from app.core.channel_digest import backfill_translation_media_meta

    stats = await backfill_translation_media_meta(db, limit=limit)
    await db.commit()
    return stats
