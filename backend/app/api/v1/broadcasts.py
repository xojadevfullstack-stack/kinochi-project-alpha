"""API v1 — Broadcasts endpoints."""
from datetime import datetime
import html
import logging
import os

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_admin_or_bot, get_broadcast_service, get_current_admin, get_db_session
from app.api.v1.posters import build_telegram_poster_url, is_allowed_poster_upload
from app.application.broadcasts.sender import build_reply_markup, send_broadcast_to_chat
from app.application.broadcasts.service import BroadcastService
from app.core.broadcast_image_ai import (
    build_broadcast_image_prompt,
    enhance_broadcast_text,
    generate_broadcast_image_bytes,
)
from app.core.config import settings
from app.domain.broadcasts.entities import BroadcastStatus
from app.infrastructure.db.models.broadcast import BroadcastMediaModel
from app.infrastructure.db.models.smm import SmmSettingsModel
from app.infrastructure.telegram.telegram_client import telegram_client

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/broadcasts", tags=["broadcasts"])
_SAFE_SCHEMES = ("https://", "http://", "tg://")
_MAX_BROADCAST_IMAGE_BYTES = 10 * 1024 * 1024


class BroadcastButton(BaseModel):
    text: str = Field(..., min_length=1, max_length=64)
    url: str = Field(..., min_length=1, max_length=1024)
    row: int = Field(default=0, ge=0, le=10)

    @field_validator("url")
    @classmethod
    def check_url_scheme(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned.lower().startswith(_SAFE_SCHEMES):
            raise ValueError("Button URL faqat https://, http:// yoki tg:// bilan boshlanishi shart")
        return cleaned


class BroadcastCreate(BaseModel):
    message_text: str
    media_type: str = "text"
    media_url: str | None = None
    button_text: str | None = None
    button_url: str | None = None
    buttons: list[BroadcastButton] | None = Field(default=None, max_length=12)
    target_channel_id: str | None = Field(default=None, max_length=128)
    send_to_users: bool = True


class BroadcastTestRequest(BaseModel):
    test_telegram_id: int


class BroadcastChannelPostRequest(BaseModel):
    channel_id: str | None = Field(default=None, max_length=128)


class BroadcastGenerateImageRequest(BaseModel):
    message_text: str = Field(default="", max_length=4096)
    custom_prompt: str | None = Field(default=None, max_length=512)


class BroadcastEnhanceTextRequest(BaseModel):
    message_text: str = Field(..., min_length=1, max_length=4096)
    mode: str = Field(default="enhance")
    style: str = Field(default="formal")
    max_length: int = Field(default=1024, ge=200, le=4096)


class BroadcastTopicMediaRegisterRequest(BaseModel):
    file_id: str = Field(..., min_length=10, max_length=255)
    label: str | None = Field(default=None, max_length=255)
    message_id: int | None = None
    topic_id: int | None = None


class BroadcastUpdate(BaseModel):
    message_text: str | None = None
    media_type: str | None = None
    media_url: str | None = None
    button_text: str | None = None
    button_url: str | None = None
    buttons: list[BroadcastButton] | None = Field(default=None, max_length=12)
    target_channel_id: str | None = Field(default=None, max_length=128)
    send_to_users: bool | None = None


class BroadcastResponse(BaseModel):
    id: int
    message_text: str
    status: BroadcastStatus
    media_type: str = "text"
    media_url: str | None = None
    button_text: str | None = None
    button_url: str | None = None
    buttons: list[dict] | None = None
    target_channel_id: str | None = None
    channel_message_id: int | None = None
    channel_post_status: str | None = None
    channel_post_error: str | None = None
    send_to_users: bool = True
    total_recipients: int
    sent_count: int
    failed_count: int
    created_at: datetime | None = None
    updated_at: datetime | None = None

    model_config = {"from_attributes": True}


class PaginatedBroadcastsResponse(BaseModel):
    items: list[BroadcastResponse]
    total: int


async def _resolve_default_channel_id(db: AsyncSession) -> str | None:
    cfg = (await db.execute(select(SmmSettingsModel).where(SmmSettingsModel.id == 1))).scalar_one_or_none()
    val = (cfg.telegram_channel_id if cfg else None) or os.getenv("SMM_TELEGRAM_CHANNEL_ID", "")
    cleaned = str(val or "").strip()
    return cleaned or None


@router.get("/default-channel")
async def get_default_broadcast_channel(
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """Return the configured default public Telegram channel for broadcasts (Admin only)."""
    return {"channel_id": await _resolve_default_channel_id(db)}


def _serialize_broadcast_media(row: BroadcastMediaModel) -> dict:
    return {
        "id": row.id,
        "file_id": row.file_id,
        "url": build_telegram_poster_url(row.file_id),
        "source": row.source,
        "label": row.label,
        "prompt": row.prompt,
        "message_id": row.message_id,
        "topic_id": row.topic_id,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


async def _store_broadcast_photo_and_mirror(
    db: AsyncSession,
    photo_bytes: bytes,
    filename: str = "broadcast.jpg",
    source: str = "upload",
    label: str | None = None,
    prompt: str | None = None,
) -> dict:
    """Upload broadcast image to STORAGE_CHANNEL_ID, mirror to topic 10002, and persist metadata."""
    safe_label = html.escape((label or filename or "Broadcast rasm").strip()[:120])
    tag = "AI rasm" if source == "ai" else "Yuklangan rasm"
    caption = f"📢 <b>{safe_label}</b> ({tag})"

    storage_res = await telegram_client.send_photo_with_result(
        chat_id=settings.STORAGE_CHANNEL_ID,
        photo_bytes=photo_bytes,
        filename=filename,
        caption=caption,
        parse_mode="HTML",
    )
    if not storage_res.success or not storage_res.file_id:
        raise HTTPException(
            status_code=502,
            detail=f"Telegram Storage ga rasm yuklanmadi: {storage_res.error}",
        )

    topic_chat_id = settings.AUTO_TOPIC_CHAT_ID
    topic_id = getattr(settings, "BROADCASTS_TOPIC_ID", None)
    topic_message_id = None
    if topic_chat_id and topic_id:
        topic_caption = f"{caption}\n<code>{storage_res.file_id}</code>"
        try:
            topic_res = await telegram_client.send_photo_with_result(
                chat_id=topic_chat_id,
                photo_bytes=photo_bytes,
                filename=filename,
                caption=topic_caption,
                parse_mode="HTML",
                message_thread_id=int(topic_id),
            )
            if topic_res.success:
                topic_message_id = getattr(topic_res, "message_id", None)
            else:
                logger.warning("Broadcast topic %s mirror failed: %s", topic_id, topic_res.error)
        except Exception as exc:
            logger.warning("Broadcast topic %s mirror exception: %s", topic_id, exc)

    record = BroadcastMediaModel(
        file_id=storage_res.file_id,
        source=source,
        label=(label or filename)[:255] if (label or filename) else None,
        prompt=(prompt[:1024] if prompt else None),
        message_id=topic_message_id or getattr(storage_res, "message_id", None),
        topic_id=int(topic_id) if topic_id else None,
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)
    payload = _serialize_broadcast_media(record)
    payload["topic_message_id"] = topic_message_id
    return payload


@router.post("/upload-media")
async def upload_broadcast_media(
    file: UploadFile = File(...),
    label: str | None = Form(default=None),
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """Upload a broadcast image to Telegram Storage + mirror to broadcasts topic 10002."""
    if not is_allowed_poster_upload(file.filename, file.content_type):
        raise HTTPException(status_code=400, detail="Faqat rasm fayllari (JPG/PNG/WebP/AVIF) qabul qilinadi")
    data = await file.read()
    if not data or len(data) > _MAX_BROADCAST_IMAGE_BYTES:
        raise HTTPException(status_code=400, detail="Rasm bo'sh yoki 10 MB dan katta")
    return await _store_broadcast_photo_and_mirror(
        db=db,
        photo_bytes=data,
        filename=file.filename or "broadcast.jpg",
        source="upload",
        label=label or file.filename,
    )


@router.post("/enhance-text")
async def enhance_broadcast_caption(
    data: BroadcastEnhanceTextRequest,
    admin: dict = Depends(get_current_admin),
):
    """AI enhance, emojify, fix grammar, or restyle broadcast message text (Admin only)."""
    enhanced, err = await enhance_broadcast_text(
        message_text=data.message_text,
        mode=data.mode,
        style=data.style,
        max_length=data.max_length,
    )
    if not enhanced:
        status_code = 503 if err and "GEMINI_API_KEY" in err else 502
        raise HTTPException(status_code=status_code, detail=err or "Matnni yaxshilab bo'lmadi")
    return {"enhanced_text": enhanced, "mode": data.mode, "style": data.style}


@router.post("/generate-image")
async def generate_broadcast_image(
    data: BroadcastGenerateImageRequest,
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """Generate a 16:9 text-free AI banner matching the post, upload to Storage + topic 10002."""
    prompt = await build_broadcast_image_prompt(
        message_text=data.message_text,
        custom_prompt=data.custom_prompt,
    )
    jpg_bytes, err = await generate_broadcast_image_bytes(prompt=prompt)
    if not jpg_bytes:
        code = 429 if err and ("429" in err or "limit" in err.lower() or "quota" in err.lower()) else 502
        raise HTTPException(status_code=code, detail=err or "AI rasm yaratib bo'lmadi")
    label = (data.custom_prompt or data.message_text or "AI banner").strip()[:80]
    return await _store_broadcast_photo_and_mirror(
        db=db,
        photo_bytes=jpg_bytes,
        filename="ai_broadcast.jpg",
        source="ai",
        label=label,
        prompt=prompt,
    )


@router.get("/topic-media")
async def list_broadcast_topic_media(
    limit: int = Query(30, ge=1, le=100),
    db: AsyncSession = Depends(get_db_session),
    admin: dict = Depends(get_current_admin),
):
    """List recent uploaded, AI-generated, and topic-10002 broadcast images."""
    rows = (
        await db.execute(
            select(BroadcastMediaModel)
            .order_by(BroadcastMediaModel.id.desc())
            .limit(limit)
        )
    ).scalars().all()
    return {
        "topic_id": getattr(settings, "BROADCASTS_TOPIC_ID", 10002),
        "items": [_serialize_broadcast_media(r) for r in rows],
    }


@router.post("/topic-media")
async def register_broadcast_topic_media(
    data: BroadcastTopicMediaRegisterRequest,
    db: AsyncSession = Depends(get_db_session),
    actor: dict = Depends(get_admin_or_bot),
):
    """Save a photo file_id posted to Telegram broadcasts topic 10002 (Bot or Admin)."""
    existing = (
        await db.execute(select(BroadcastMediaModel).where(BroadcastMediaModel.file_id == data.file_id))
    ).scalar_one_or_none()
    if existing:
        return _serialize_broadcast_media(existing)
    row = BroadcastMediaModel(
        file_id=data.file_id.strip(),
        source="topic",
        label=(data.label or "Topic rasm").strip()[:255],
        message_id=data.message_id,
        topic_id=data.topic_id or getattr(settings, "BROADCASTS_TOPIC_ID", 10002),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return _serialize_broadcast_media(row)


@router.post("", response_model=BroadcastResponse, status_code=status.HTTP_201_CREATED)
async def create_broadcast(
    data: BroadcastCreate,
    service: BroadcastService = Depends(get_broadcast_service),
    admin: dict = Depends(get_current_admin),
):
    """Create a new broadcast in DRAFT status (Admin only)."""
    if not data.send_to_users and not (data.target_channel_id or "").strip():
        raise HTTPException(
            status_code=400,
            detail="Kamida bitta maqsad tanlanishi kerak: bot foydalanuvchilari yoki kanal",
        )
    buttons_payload = [b.model_dump() for b in data.buttons] if data.buttons else None
    return await service.create_broadcast(
        message_text=data.message_text,
        media_type=data.media_type,
        media_url=data.media_url,
        button_text=data.button_text,
        button_url=data.button_url,
        buttons=buttons_payload,
        target_channel_id=data.target_channel_id,
        send_to_users=data.send_to_users,
    )


@router.get("", response_model=PaginatedBroadcastsResponse)
async def list_broadcasts(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    service: BroadcastService = Depends(get_broadcast_service),
    admin: dict = Depends(get_current_admin),
):
    """List broadcasts (Admin only)."""
    broadcasts, total = await service.list_broadcasts(skip=skip, limit=limit)
    return {"items": broadcasts, "total": total}


@router.get("/public", response_model=PaginatedBroadcastsResponse)
async def list_public_broadcasts(
    skip: int = Query(0, ge=0),
    limit: int = Query(10, ge=1, le=50),
    service: BroadcastService = Depends(get_broadcast_service),
):
    """List public announcements/broadcasts for website notifications without admin auth."""
    broadcasts, total = await service.list_broadcasts(skip=skip, limit=limit)
    public_items = [b for b in broadcasts if b.status != BroadcastStatus.DRAFT]
    return {"items": public_items, "total": len(public_items)}


@router.get("/{broadcast_id}", response_model=BroadcastResponse)
async def get_broadcast(
    broadcast_id: int,
    service: BroadcastService = Depends(get_broadcast_service),
    admin: dict = Depends(get_current_admin),
):
    """Get single broadcast status (Admin only)."""
    broadcast = await service.get_broadcast(broadcast_id)
    if not broadcast:
        raise HTTPException(status_code=404, detail="Broadcast not found")
    return broadcast


@router.put("/{broadcast_id}", response_model=BroadcastResponse)
async def update_broadcast(
    broadcast_id: int,
    data: BroadcastUpdate,
    service: BroadcastService = Depends(get_broadcast_service),
    admin: dict = Depends(get_current_admin),
):
    """Update a draft broadcast (Admin only)."""
    updates = data.model_dump(exclude_unset=True)
    if "buttons" in updates and updates["buttons"] is not None:
        updates["buttons"] = [b.model_dump() if hasattr(b, "model_dump") else b for b in data.buttons or []]
    if "target_channel_id" in updates:
        updates["target_channel_id"] = (updates["target_channel_id"] or "").strip() or None
    broadcast = await service.update_broadcast(broadcast_id, **updates)
    if not broadcast:
        raise HTTPException(
            status_code=400,
            detail="Broadcast not found or cannot be edited (only draft can be edited)",
        )
    return broadcast


@router.delete("/{broadcast_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_broadcast(
    broadcast_id: int,
    service: BroadcastService = Depends(get_broadcast_service),
    admin: dict = Depends(get_current_admin),
):
    """Delete a broadcast (Admin only)."""
    success = await service.delete_broadcast(broadcast_id)
    if not success:
        raise HTTPException(status_code=404, detail="Broadcast not found")


@router.post("/{broadcast_id}/send", status_code=status.HTTP_202_ACCEPTED)
async def start_broadcast(
    broadcast_id: int,
    background_tasks: BackgroundTasks,
    service: BroadcastService = Depends(get_broadcast_service),
    admin: dict = Depends(get_current_admin),
):
    """Start sending broadcast in background (Admin only)."""
    broadcast = await service.start_broadcast(broadcast_id, background_tasks)
    if not broadcast:
        raise HTTPException(status_code=400, detail="Broadcast not found or already sent/sending")
    return {"status": "accepted", "message": "Broadcast sending started in background"}


@router.post("/{broadcast_id}/test", status_code=status.HTTP_200_OK)
async def test_broadcast(
    broadcast_id: int,
    data: BroadcastTestRequest,
    service: BroadcastService = Depends(get_broadcast_service),
    admin: dict = Depends(get_current_admin),
):
    """Test send broadcast to a specific telegram ID (Admin only)."""
    broadcast = await service.get_broadcast(broadcast_id)
    if not broadcast:
        raise HTTPException(status_code=404, detail="Broadcast not found")
    reply_markup = build_reply_markup(
        buttons=broadcast.buttons,
        button_text=broadcast.button_text,
        button_url=broadcast.button_url,
    )
    res = await send_broadcast_to_chat(
        chat_id=data.test_telegram_id,
        message_text=broadcast.message_text,
        media_type=broadcast.media_type,
        media_url=broadcast.media_url,
        reply_markup=reply_markup,
    )
    if not res.success:
        raise HTTPException(status_code=500, detail=f"Failed to send test message via Telegram API: {res.error}")
    return {"status": "success", "message": "Test message sent"}


@router.post("/{broadcast_id}/post-channel", status_code=status.HTTP_200_OK)
async def post_broadcast_to_channel(
    broadcast_id: int,
    data: BroadcastChannelPostRequest | None = None,
    db: AsyncSession = Depends(get_db_session),
    service: BroadcastService = Depends(get_broadcast_service),
    admin: dict = Depends(get_current_admin),
):
    """Post a broadcast immediately to a Telegram channel (Admin only)."""
    broadcast = await service.get_broadcast(broadcast_id)
    if not broadcast:
        raise HTTPException(status_code=404, detail="Broadcast not found")
    channel_id = (
        (data.channel_id if data else None)
        or broadcast.target_channel_id
        or await _resolve_default_channel_id(db)
    )
    if not channel_id or not channel_id.strip():
        raise HTTPException(status_code=400, detail="Kanal ID yoki @username kiritilmagan")
    channel_id = channel_id.strip()
    reply_markup = build_reply_markup(
        buttons=broadcast.buttons,
        button_text=broadcast.button_text,
        button_url=broadcast.button_url,
    )
    res = await send_broadcast_to_chat(
        chat_id=channel_id,
        message_text=broadcast.message_text,
        media_type=broadcast.media_type,
        media_url=broadcast.media_url,
        reply_markup=reply_markup,
    )
    if not res.success:
        await service.broadcast_repo.update_channel_result(broadcast_id, status="failed", error=res.error)
        raise HTTPException(status_code=502, detail=f"Kanalga yuborishda xato: {res.error}")
    await service.broadcast_repo.update_channel_result(
        broadcast_id,
        status="sent",
        message_id=getattr(res, "message_id", None),
        error=None,
    )
    return {
        "status": "sent",
        "channel_id": channel_id,
        "message_id": getattr(res, "message_id", None),
    }
