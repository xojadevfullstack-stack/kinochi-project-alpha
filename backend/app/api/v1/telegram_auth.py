"""API v1 — Telegram Auth endpoints (Widget & WebApp)."""
import hmac
import hashlib
import os
import time
import logging
from urllib.parse import parse_qsl
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.api.deps import get_db_session
from app.api.v1.users import verify_bot_secret
from app.infrastructure.db.models.user import UserModel
from app.infrastructure.security.jwt_handler import create_access_token
from app.core.bot_failover import (
    get_all_bot_tokens,
    is_backup_bot_configured,
    resolve_active_bot,
)
from app.core.config import settings
from app.api.limiter import limiter

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["telegram-auth"])

# ── Schemas ──────────────────────────────────────────────────────
class TelegramWidgetAuthRequest(BaseModel):
    id: int
    first_name: str | None = None
    last_name: str | None = None
    username: str | None = None
    photo_url: str | None = None
    auth_date: int
    hash: str

class TelegramWebAppAuthRequest(BaseModel):
    initData: str

class BotLoginRequest(BaseModel):
    telegram_id: int
    first_name: str | None = None
    last_name: str | None = None
    username: str | None = None


class DevLoginRequest(BaseModel):
    telegram_id: int = 123456789
    first_name: str = "Kinochi Foydalanuvchi"
    username: str | None = "kinochi_user"


# ── Helpers ──────────────────────────────────────────────────────
def _set_user_cookie(response: Response, access_token: str) -> None:
    # Set httpOnly cookie for the user JWT
    secure = settings.APP_ENV != "development"
    samesite = "none" if secure else "lax"
    response.set_cookie(
        key="user_access_token",
        value=access_token,
        httponly=True,
        secure=secure,
        samesite=samesite,
        path="/",
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )

async def _upsert_telegram_user(
    session: AsyncSession, 
    telegram_id: int, 
    first_name: str | None, 
    last_name: str | None, 
    username: str | None
) -> UserModel:
    """Finds or creates a user based on telegram_id."""
    result = await session.execute(select(UserModel).where(UserModel.telegram_id == telegram_id))
    user = result.scalar_one_or_none()

    if user:
        # Update details if needed
        if first_name:
            user.first_name = first_name
        if last_name:
            user.last_name = last_name
        if username and not (username == "kinochi_user" and user.username):
            user.username = username
    else:
        user = UserModel(
            telegram_id=telegram_id,
            first_name=first_name,
            last_name=last_name,
            username=username
        )
        session.add(user)

    await session.commit()
    await session.refresh(user)
    return user


# ── Endpoints ────────────────────────────────────────────────────
def _resolve_social_links(bot_username: str) -> dict[str, str]:
    """Resolve official MediaPlus bot, channel, and social URLs from env with verified defaults."""
    return {
        "telegram_bot": f"https://t.me/{bot_username}",
        "telegram_channel": (
            os.getenv("TELEGRAM_CHANNEL_URL") or os.getenv("REDIRECT_CHANNEL_URL") or "https://t.me/MediaPlusOfficial"
        ).strip(),
        "instagram": (os.getenv("INSTAGRAM_URL") or "https://www.instagram.com/mediaplusofficialbot/").strip(),
        "youtube": (
            os.getenv("YOUTUBE_CHANNEL_URL") or os.getenv("YOUTUBE_URL") or "https://www.youtube.com/@MediaPlusOfficialbot"
        ).strip(),
        "facebook": (os.getenv("FACEBOOK_URL") or "https://www.facebook.com/profile.php?id=1321205927744639").strip(),
        "tiktok": (os.getenv("TIKTOK_URL") or "https://www.tiktok.com/@mediaplusofficialbot").strip(),
    }


@router.get("/public-config")
async def get_public_config():
    """Public non-secret bot and feature config consumed by the web frontend."""
    bot_username, _ = await resolve_active_bot()
    website_url = (getattr(settings, "WEBSITE_URL", "") or "https://kinochi-project-alpha.vercel.app").strip().rstrip("/")
    stream_enabled = bool(str(getattr(settings, "STREAM_SERVICE_URL", "") or "").strip())
    return {
        "bot_username": bot_username,
        "backup_bot_configured": is_backup_bot_configured(),
        "website_url": website_url,
        "stream_enabled": stream_enabled,
        "social_links": _resolve_social_links(bot_username),
    }


@router.post("/telegram-login")
@limiter.limit("30/minute")
async def telegram_login_widget(
    data: TelegramWidgetAuthRequest,
    response: Response,
    request: Request,
    session: AsyncSession = Depends(get_db_session)
):
    """
    Authenticate using Telegram Login Widget.
    Secret key = SHA256(bot_token).
    Uses hmac.compare_digest for constant-time comparison.
    """
    # 1. Replay protection (86400 seconds = 24 hours)
    current_time = int(time.time())
    if current_time - data.auth_date > 86400:
        raise HTTPException(status_code=401, detail="Auth date is expired.")

    # 2. Build data_check_string
    data_dict = data.model_dump(exclude={"hash"}, exclude_none=True)
    # Sort alphabetically by key
    sorted_items = sorted(data_dict.items(), key=lambda x: x[0])
    data_check_string = "\n".join([f"{k}={v}" for k, v in sorted_items])

    # 3. Compute & verify hash against configured primary/backup bot tokens
    bot_tokens = get_all_bot_tokens()
    if not bot_tokens:
        raise HTTPException(status_code=500, detail="BOT_TOKEN not configured.")

    hash_valid = any(
        hmac.compare_digest(
            hmac.new(
                hashlib.sha256(tok.encode("utf-8")).digest(),
                data_check_string.encode("utf-8"),
                hashlib.sha256,
            ).hexdigest(),
            data.hash,
        )
        for tok in bot_tokens
    )

    # 4. Compare hash securely
    if not hash_valid:
        raise HTTPException(status_code=401, detail="Invalid hash.")

    # 5. Upsert user
    user = await _upsert_telegram_user(
        session=session,
        telegram_id=data.id,
        first_name=data.first_name,
        last_name=data.last_name,
        username=data.username
    )

    if user.is_banned:
        raise HTTPException(status_code=403, detail="User is banned.")

    # 6. Issue JWT
    access_token = create_access_token(
        subject=str(user.id), 
        extra={"telegram_id": user.telegram_id, "role": "user"}
    )
    _set_user_cookie(response, access_token)

    return {"message": "Login successful", "access_token": access_token}


@router.post("/telegram-webapp")
@limiter.limit("30/minute")
async def telegram_webapp_initdata(
    data: TelegramWebAppAuthRequest,
    response: Response,
    request: Request,
    session: AsyncSession = Depends(get_db_session)
):
    """
    Authenticate using Telegram WebApp initData.
    Secret key = HMAC_SHA256(key="WebAppData", data=bot_token).
    Uses hmac.compare_digest for constant-time comparison.
    """
    init_data = data.initData
    
    # 1. Parse query string
    parsed_data = dict(parse_qsl(init_data, keep_blank_values=True))
    
    if "hash" not in parsed_data:
        raise HTTPException(status_code=401, detail="Hash missing from initData.")
        
    received_hash = parsed_data.pop("hash")
    
    # 2. Check auth_date (Replay protection)
    auth_date_str = parsed_data.get("auth_date")
    if not auth_date_str or not auth_date_str.isdigit():
        raise HTTPException(status_code=401, detail="Invalid auth_date.")
        
    current_time = int(time.time())
    if current_time - int(auth_date_str) > 86400:
        raise HTTPException(status_code=401, detail="Auth date is expired.")

    # 3. Build data_check_string
    sorted_items = sorted(parsed_data.items(), key=lambda x: x[0])
    data_check_string = "\n".join([f"{k}={v}" for k, v in sorted_items])

    # 4. Compute & verify hash against configured primary/backup bot tokens
    bot_tokens = get_all_bot_tokens()
    if not bot_tokens:
        raise HTTPException(status_code=500, detail="BOT_TOKEN not configured.")

    hash_valid = any(
        hmac.compare_digest(
            hmac.new(
                hmac.new(b"WebAppData", tok.encode("utf-8"), hashlib.sha256).digest(),
                data_check_string.encode("utf-8"),
                hashlib.sha256,
            ).hexdigest(),
            received_hash,
        )
        for tok in bot_tokens
    )

    # 5. Compare hash securely
    if not hash_valid:
        raise HTTPException(status_code=401, detail="Invalid hash.")

    # 6. Extract user info and Upsert
    import json
    user_str = parsed_data.get("user")
    if not user_str:
        raise HTTPException(status_code=401, detail="User data missing from initData.")
        
    try:
        user_info = json.loads(user_str)
    except json.JSONDecodeError:
        raise HTTPException(status_code=401, detail="Invalid user JSON.")
        
    telegram_id = user_info.get("id")
    if not telegram_id:
        raise HTTPException(status_code=401, detail="User ID missing.")
        
    user = await _upsert_telegram_user(
        session=session,
        telegram_id=telegram_id,
        first_name=user_info.get("first_name"),
        last_name=user_info.get("last_name"),
        username=user_info.get("username")
    )
    
    if user.is_banned:
        raise HTTPException(status_code=403, detail="User is banned.")

    # 7. Issue JWT
    access_token = create_access_token(
        subject=str(user.id), 
        extra={"telegram_id": user.telegram_id, "role": "user"}
    )
    _set_user_cookie(response, access_token)

    return {"message": "Login successful", "access_token": access_token}


@router.post("/dev-login")
async def dev_login(
    data: DevLoginRequest,
    response: Response,
    session: AsyncSession = Depends(get_db_session)
):
    """
    Direct login endpoint for instant verification, testing, and bot one-click links.
    Generates a valid JWT token without relying on Telegram's third-party widget popup.
    Disabled in production.
    """
    if settings.is_production or not settings.ENABLE_DEV_LOGIN:
        raise HTTPException(
            status_code=403,
            detail="Dev login is disabled. It is only permitted in development when ENABLE_DEV_LOGIN=true."
        )

    user = await _upsert_telegram_user(
        session=session,
        telegram_id=data.telegram_id,
        first_name=data.first_name,
        last_name=None,
        username=data.username
    )

    if user.is_banned:
        raise HTTPException(status_code=403, detail="User is banned.")

    access_token = create_access_token(
        subject=str(user.id),
        extra={"telegram_id": user.telegram_id, "role": "user"}
    )
    _set_user_cookie(response, access_token)

    return {"message": "Login successful", "access_token": access_token}



@router.post("/bot-login")
async def bot_login(
    data: BotLoginRequest,
    response: Response,
    session: AsyncSession = Depends(get_db_session),
    _bot: None = Depends(verify_bot_secret),
):
    """
    Secure 1-click login endpoint used exclusively by our verified Telegram bot.
    Authenticates via X-Bot-Secret header.
    Works seamlessly in development and production.
    """
    user = await _upsert_telegram_user(
        session=session,
        telegram_id=data.telegram_id,
        first_name=data.first_name,
        last_name=data.last_name,
        username=data.username,
    )

    if user.is_banned:
        raise HTTPException(status_code=403, detail="User is banned.")

    access_token = create_access_token(
        subject=str(user.id),
        extra={"telegram_id": user.telegram_id, "role": "user"}
    )
    _set_user_cookie(response, access_token)

    return {"message": "Login successful", "access_token": access_token}
