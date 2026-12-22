"""API v1 — Telegram Donor Channels CRUD, Probe & Scan endpoints."""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin, get_db_session
from app.core.cache import get_cache
from app.infrastructure.db.models.donor_channel import DonorChannelModel

router = APIRouter(prefix="/donor-channels", tags=["donor-channels"])

MediaHintType = Literal["auto", "movie", "series", "anime", "cartoon", "dorama"]


def normalize_channel_ref(raw: str) -> str:
    """Normalize @username, t.me/..., t.me/+invite, or numeric ID to canonical form."""
    val = (raw or "").strip()
    if not val:
        raise ValueError("Kanal manzili bo'sh bo'lmasligi kerak")

    invite_match = re.match(r"^(?:https?://)?(?:www\.)?(?:t\.me|telegram\.me)/(\+[A-Za-z0-9_-]+|joinchat/[A-Za-z0-9_-]+)/?$", val, re.I)
    if invite_match:
        return f"https://t.me/{invite_match.group(1)}"

    pub_match = re.match(r"^(?:https?://)?(?:www\.)?(?:t\.me|telegram\.me)/(?:s/)?([A-Za-z][A-Za-z0-9_]{3,})(?:/.*)?$", val, re.I)
    if pub_match:
        return pub_match.group(1)

    if val.startswith("@"):
        clean = val.lstrip("@").strip()
        if not re.match(r"^[A-Za-z][A-Za-z0-9_]{3,}$", clean):
            raise ValueError("Noto'g'ri @username formati")
        return clean

    if re.match(r"^-100\d{5,}$", val):
        return val
    if re.match(r"^\d{6,}$", val):
        return f"-100{val}"

    if re.match(r"^[A-Za-z][A-Za-z0-9_]{3,}$", val):
        return val

    raise ValueError("Noto'g'ri Telegram kanal havolasi yoki ID formati")


class DonorChannelCreate(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    channel_ref: str = Field(..., min_length=3, max_length=255)
    media_type_hint: MediaHintType = "auto"
    min_year: int | None = Field(default=None, ge=1950, le=2035)
    is_active: bool = True
    auto_poll: bool = True


class DonorChannelUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    media_type_hint: MediaHintType | None = None
    min_year: int | None = Field(default=None, ge=1950, le=2035)
    is_active: bool | None = None
    auto_poll: bool | None = None
    reset_cursors: bool = False


class DonorChannelResponse(BaseModel):
    id: int
    title: str | None = None
    channel_ref: str
    telegram_chat_id: int | None = None
    media_type_hint: str
    min_year: int | None = None
    forwards_allowed: bool | None = None
    is_active: bool
    auto_poll: bool
    newest_message_id: int
    oldest_message_id: int
    total_forwarded: int
    last_status: str | None = None
    last_error: str | None = None
    last_probed_at: datetime | None = None
    last_scanned_at: datetime | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class DonorChannelListResponse(BaseModel):
    items: list[DonorChannelResponse]
    total: int


class DonorChannelProbeResponse(DonorChannelResponse):
    sample_videos: int = 0
    queued_for_worker: bool = False
    message: str | None = None


class DonorLiveActivityResponse(BaseModel):
    state: Literal["running", "idle"] = "idle"
    donor_id: int | None = None
    channel_ref: str | None = None
    channel_title: str | None = None
    title: str | None = None
    media_type: str | None = None
    stage: str | None = None
    progress_pct: int = 0
    elapsed_sec: int = 0
    last_summary: str | None = None
    updated_at: float | None = None


DONOR_ACTIVITY_CACHE_KEY = "donor:live_activity"


async def _read_live_activity_from_redis() -> dict[str, Any] | None:
    """Read live donor activity directly from Redis (bypassing stale local RAM), fallback to cache helper."""
    try:
        from app.core.cache import is_redis_available, job_manager

        if is_redis_available():
            raw = await job_manager._redis.get(DONOR_ACTIVITY_CACHE_KEY)
            if raw:
                data = json.loads(raw)
                if isinstance(data, dict):
                    return data
    except Exception:
        pass
    cached = await get_cache(DONOR_ACTIVITY_CACHE_KEY)
    return cached if isinstance(cached, dict) else None


def _clean_channel_label(title: Any, channel_ref: Any) -> str | None:
    t = str(title or "").strip()
    ref = str(channel_ref or "").strip()
    if t and re.search(r"[A-Za-z0-9\u0400-\u04FF]", t):
        return t
    if ref:
        return ref if ref.startswith(("http", "@", "-")) else f"@{ref}"
    return None


def _format_live_activity(payload: dict[str, Any], now_ts: float) -> dict[str, Any]:
    upd = float(payload.get("updated_at") or 0)
    is_fresh = upd > 0 and (now_ts - upd) <= 150
    state = "running" if (payload.get("state") == "running" and is_fresh) else "idle"
    started = float(payload.get("started_at") or upd or now_ts)
    ch_label = _clean_channel_label(payload.get("channel_title"), payload.get("channel_ref"))
    summary = payload.get("last_summary")
    if isinstance(summary, str) and "(-)" in summary and ch_label:
        summary = summary.replace("(-)", f"({ch_label})")
    return {
        "state": state,
        "donor_id": payload.get("donor_id"),
        "channel_ref": payload.get("channel_ref"),
        "channel_title": ch_label,
        "title": payload.get("title") if state == "running" else None,
        "media_type": payload.get("media_type") if state == "running" else None,
        "stage": payload.get("stage") if state == "running" else "Keyingi avtomatik tik kutilmoqda",
        "progress_pct": int(payload.get("progress_pct") or 0) if state == "running" else 0,
        "elapsed_sec": max(0, int(now_ts - started)) if state == "running" else 0,
        "last_summary": summary,
        "updated_at": upd or None,
    }


async def get_donor_live_activity(db: AsyncSession) -> dict[str, Any]:
    """Return live donor worker status from Redis or Postgres donor_channels.live_activity with stale guard."""
    now_ts = time.time()
    candidates: list[dict[str, Any]] = []

    redis_payload = await _read_live_activity_from_redis()
    if isinstance(redis_payload, dict):
        candidates.append(redis_payload)

    db_rows = (
        await db.execute(
            select(DonorChannelModel)
            .where(DonorChannelModel.live_activity.isnot(None))
            .order_by(DonorChannelModel.updated_at.desc().nullslast())
            .limit(3)
        )
    ).scalars().all()
    for r in db_rows:
        try:
            parsed = json.loads(r.live_activity or "")
            if isinstance(parsed, dict):
                candidates.append(parsed)
        except Exception:
            continue

    if candidates:
        candidates.sort(key=lambda c: float(c.get("updated_at") or 0), reverse=True)
        for c in candidates:
            formatted = _format_live_activity(c, now_ts)
            if formatted["state"] == "running":
                return formatted
        return _format_live_activity(candidates[0], now_ts)

    latest = (
        await db.execute(select(DonorChannelModel).order_by(DonorChannelModel.last_scanned_at.desc().nullslast()).limit(1))
    ).scalar_one_or_none()
    summary = None
    if latest and latest.last_scanned_at:
        summary = f"Oxirgi skan: {latest.title or latest.channel_ref} (jami {latest.total_forwarded} ta)"
    return {
        "state": "idle",
        "donor_id": getattr(latest, "id", None),
        "channel_ref": getattr(latest, "channel_ref", None),
        "channel_title": getattr(latest, "title", None) or getattr(latest, "channel_ref", None),
        "title": None,
        "media_type": None,
        "stage": "Keyingi avtomatik tik kutilmoqda",
        "progress_pct": 0,
        "elapsed_sec": 0,
        "last_summary": summary,
        "updated_at": None,
    }


def _has_local_telethon_session() -> bool:
    role = os.getenv("SERVICE_ROLE", "").strip().lower()
    if role in {"api", "api_bot"}:
        return False
    sess = (os.getenv("CATALOG_TELEGRAM_STRING_SESSION") or os.getenv("TELEGRAM_STRING_SESSION") or "").strip()
    return bool(sess)


async def _probe_donor_channel_remote(channel_ref: str) -> dict:
    from scraper.telegram_channel_parser import probe_donor_channel

    return await probe_donor_channel(channel_ref)


async def _scan_donor_channel_remote(donor_id: int, limit: int, dry_run: bool) -> dict:
    from scraper.telegram_channel_parser import scan_donor_channel_by_id

    return await scan_donor_channel_by_id(donor_id, limit=limit, dry_run=dry_run)


@router.get("", response_model=DonorChannelListResponse)
async def list_donor_channels(
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    rows = (await db.execute(select(DonorChannelModel).order_by(DonorChannelModel.id.desc()))).scalars().all()
    return {"items": rows, "total": len(rows)}


@router.get("/activity", response_model=DonorLiveActivityResponse)
async def get_donor_activity(
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    return await get_donor_live_activity(db)


@router.post("", response_model=DonorChannelResponse, status_code=status.HTTP_201_CREATED)
async def create_donor_channel(
    payload: DonorChannelCreate,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    try:
        canonical_ref = normalize_channel_ref(payload.channel_ref)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    existing = (
        await db.execute(select(DonorChannelModel).where(DonorChannelModel.channel_ref == canonical_ref))
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="Bu donor kanal allaqachon qo'shilgan")

    row = DonorChannelModel(
        title=(payload.title or "").strip() or None,
        channel_ref=canonical_ref,
        media_type_hint=payload.media_type_hint,
        min_year=payload.min_year,
        is_active=payload.is_active,
        auto_poll=payload.auto_poll,
        last_status="pending_probe",
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


@router.put("/{donor_id}", response_model=DonorChannelResponse)
async def update_donor_channel(
    donor_id: int,
    payload: DonorChannelUpdate,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    row = await db.get(DonorChannelModel, donor_id)
    if not row:
        raise HTTPException(status_code=404, detail="Donor kanal topilmadi")

    data = payload.model_dump(exclude_unset=True)
    if data.pop("reset_cursors", False):
        row.newest_message_id = 0
        row.oldest_message_id = 0
    for k, v in data.items():
        setattr(row, k, v)
    await db.commit()
    await db.refresh(row)
    return row


@router.delete("/{donor_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_donor_channel(
    donor_id: int,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    row = await db.get(DonorChannelModel, donor_id)
    if not row:
        raise HTTPException(status_code=404, detail="Donor kanal topilmadi")
    await db.delete(row)
    await db.commit()


@router.post("/{donor_id}/probe", response_model=DonorChannelProbeResponse)
async def probe_donor_channel_endpoint(
    donor_id: int,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    row = await db.get(DonorChannelModel, donor_id)
    if not row:
        raise HTTPException(status_code=404, detail="Donor kanal topilmadi")

    if not _has_local_telethon_session():
        row.last_status = "probe_requested"
        row.last_error = None
        await db.commit()
        await db.refresh(row)
        resp = DonorChannelProbeResponse.model_validate(row)
        resp.queued_for_worker = True
        resp.message = "Tekshirish so'rovi Render B ishchisiga navbatga qo'yildi (1–3 daqiqada yangilanadi)."
        return resp

    try:
        info = await _probe_donor_channel_remote(row.channel_ref)
        row.telegram_chat_id = info.get("telegram_chat_id") or row.telegram_chat_id
        if info.get("title"):
            row.title = info["title"]
        if info.get("forwards_allowed") is not None:
            row.forwards_allowed = bool(info["forwards_allowed"])
        row.last_status = info.get("last_status") or ("ready" if row.forwards_allowed else "noforwards")
        row.last_error = info.get("error")
        row.last_probed_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(row)
        resp = DonorChannelProbeResponse.model_validate(row)
        resp.sample_videos = int(info.get("sample_videos") or 0)
        return resp
    except Exception as exc:
        row.last_status = "error"
        row.last_error = str(exc)[:500]
        row.last_probed_at = datetime.now(timezone.utc)
        await db.commit()
        raise HTTPException(status_code=400, detail=f"Kanalni tekshirishda xato: {exc}")


@router.post("/{donor_id}/scan")
async def scan_donor_channel_endpoint(
    donor_id: int,
    limit: int = Query(15, ge=1, le=50),
    dry_run: bool = Query(False),
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    row = await db.get(DonorChannelModel, donor_id)
    if not row:
        raise HTTPException(status_code=404, detail="Donor kanal topilmadi")
    if not _has_local_telethon_session():
        req_status = "dry_run_requested" if dry_run else "scan_requested"
        row.last_status = req_status
        row.last_error = None
        await db.commit()
        return {
            "forwards_allowed": row.forwards_allowed,
            "status": req_status,
            "queued_for_worker": True,
            "scanned": 0,
            "forwarded": 0,
            "skipped": 0,
            "errors": 0,
            "items": [],
            "message": "Skanerlash so'rovi Render B ishchisiga yuborildi (1–3 daqiqa ichida bajariladi).",
        }
    try:
        return await _scan_donor_channel_remote(donor_id, limit=limit, dry_run=dry_run)
    except Exception as exc:
        row.last_status = "error"
        row.last_error = str(exc)[:500]
        await db.commit()
        raise HTTPException(status_code=400, detail=f"Skanerlashda xato: {exc}")
