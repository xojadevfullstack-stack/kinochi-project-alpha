"""
Shared API dependencies — auth, pagination, DB session injection.

Presentation Layer: dependency functions injected into FastAPI route
handlers via Depends().
"""
from typing import AsyncGenerator
import hmac

from fastapi import Depends, Header, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text

from app.core.config import settings

import app.infrastructure.db.session as db_session_module
from app.infrastructure.db.repositories.movie_repo import MovieRepositoryImpl
from app.infrastructure.db.repositories.category_repo import CategoryRepositoryImpl
from app.infrastructure.db.repositories.user_repo import UserRepositoryImpl
from app.infrastructure.db.repositories.channel_repo import MandatoryChannelRepositoryImpl
from app.infrastructure.db.repositories.broadcast_repo import BroadcastRepositoryImpl
from app.application.movies.service import MovieService
from app.application.categories.service import CategoryService
from app.application.users.service import UserService
from app.application.channels.service import ChannelService
from app.application.broadcasts.service import BroadcastService
from app.infrastructure.db.models.admin_user import AdminUserModel
from app.infrastructure.db.models.user import UserModel
from app.infrastructure.security.jwt_handler import decode_token
from app.infrastructure.db.repositories.series_repository import SeriesRepository
from app.application.series.series_service import SeriesService
from app.infrastructure.telegram.telegram_client import telegram_client

_user_adult_col_ensured = False


async def _ensure_user_adult_column_once(session: AsyncSession) -> None:
    global _user_adult_col_ensured
    if _user_adult_col_ensured:
        return
    try:
        bind = session.get_bind()
        if bind and bind.dialect.name == "postgresql":
            await session.execute(
                text("ALTER TABLE users ADD COLUMN IF NOT EXISTS show_adult_content BOOLEAN NOT NULL DEFAULT FALSE")
            )
            await session.execute(
                text("ALTER TABLE movies ADD COLUMN IF NOT EXISTS search_count INTEGER NOT NULL DEFAULT 0")
            )
            await session.execute(
                text("ALTER TABLE series ADD COLUMN IF NOT EXISTS search_count INTEGER NOT NULL DEFAULT 0")
            )
            await session.execute(
                text("ALTER TABLE smm_clip_jobs ADD COLUMN IF NOT EXISTS clip_mode VARCHAR(20) NOT NULL DEFAULT 'scene'")
            )
            await session.execute(
                text("ALTER TABLE smm_clip_jobs ADD COLUMN IF NOT EXISTS hook_text TEXT")
            )
            await session.execute(
                text("ALTER TABLE smm_clip_jobs ADD COLUMN IF NOT EXISTS clip_number INTEGER")
            )
            await session.commit()
    except Exception:
        await session.rollback()
    finally:
        _user_adult_col_ensured = True


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Dependency to provide a DB session."""
    async with db_session_module.async_session_factory() as session:
        await _ensure_user_adult_column_once(session)
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


def get_movie_service(session: AsyncSession = Depends(get_db_session)) -> MovieService:
    """Dependency to provide MovieService."""
    repo = MovieRepositoryImpl(session)
    return MovieService(repo)


def get_category_service(session: AsyncSession = Depends(get_db_session)) -> CategoryService:
    """Dependency to provide CategoryService."""
    repo = CategoryRepositoryImpl(session)
    return CategoryService(repo)


def get_user_service(session: AsyncSession = Depends(get_db_session)) -> UserService:
    repo = UserRepositoryImpl(session)
    return UserService(repo)


def get_channel_service(session: AsyncSession = Depends(get_db_session)) -> ChannelService:
    repo = MandatoryChannelRepositoryImpl(session)
    return ChannelService(repo)


def get_broadcast_service(session: AsyncSession = Depends(get_db_session)) -> BroadcastService:
    b_repo = BroadcastRepositoryImpl(session)
    u_repo = UserRepositoryImpl(session)
    return BroadcastService(b_repo, u_repo)

def get_series_service(session: AsyncSession = Depends(get_db_session)) -> SeriesService:
    repo = SeriesRepository(session)
    return SeriesService(repo, telegram_client)



async def get_current_admin(request: Request, session: AsyncSession = Depends(get_db_session)):
    """
    Dependency: validate access_token from httpOnly cookie OR Authorization header.
    Cookie — Vercel proxy orqali kelgan so'rovlar uchun.
    Authorization header — to'g'ridan-to'g'ri Render'ga kelgan so'rovlar uchun (masalan, katta fayl yuklash).
    Returns admin dict. Raises 401 if token missing/invalid.
    """
    # 1. Avval Cookie'dan tekshiramiz
    access_token = request.cookies.get("access_token")

    # 2. Cookie yo'q bo'lsa, Authorization header'dan tekshiramiz
    if not access_token:
        auth_header = request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            access_token = auth_header[7:]  # "Bearer " dan keyingi qism

    if not access_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autentifikatsiya talab qilinadi",
        )

    payload = decode_token(access_token)
    if not payload or payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token yaroqsiz yoki muddati tugagan",
        )

    token_role = payload.get("role")
    if token_role not in ("admin", "superadmin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Faqat administratorlar uchun",
        )

    admin_id = payload.get("sub")
    if not admin_id or not str(admin_id).isdigit():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Noto'g'ri token subyekti",
        )

    result = await session.execute(
        select(AdminUserModel).where(AdminUserModel.id == int(admin_id))
    )
    admin = result.scalar_one_or_none()
    if not admin or not admin.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Admin topilmadi yoki nofaol",
        )

    return {"admin_id": admin.id, "email": admin.email, "role": admin.role}

async def get_current_user(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    """
    Dependency: validate access_token for regular users (from Telegram Auth).
    Returns user dict. Raises 401 if token missing/invalid or role is not user.
    """
    access_token = request.cookies.get("user_access_token")

    if not access_token:
        auth_header = request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            access_token = auth_header[7:]

    if not access_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autentifikatsiya talab qilinadi",
        )

    payload = decode_token(access_token)
    if not payload or payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token yaroqsiz yoki muddati tugagan",
        )

    if payload.get("role") != "user":
         raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Faqat foydalanuvchilar uchun",
        )

    user_id = int(payload.get("sub"))
    stmt = select(UserModel).where(UserModel.id == user_id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Foydalanuvchi topilmadi",
        )
    if user.is_banned:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Hisobingiz ma'muriyat tomonidan bloklangan",
        )

    return {
        "user_id": user.id,
        "telegram_id": user.telegram_id,
        "is_banned": user.is_banned,
        "username": user.username,
        "first_name": user.first_name,
        "last_name": user.last_name,
    }

async def get_current_user_optional(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> dict | None:
    """
    Dependency: optional user authentication.
    Returns user dict if valid token is present, else None.
    """
    try:
        return await get_current_user(request, session=session)
    except HTTPException:
        return None

async def get_admin_or_bot(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
    x_bot_secret: str | None = Header(None, alias="X-Bot-Secret")
):
    """
    Dependency: Allow either bot (via X-Bot-Secret) or admin (via token).
    """
    if x_bot_secret and settings.BOT_API_SECRET and hmac.compare_digest(x_bot_secret.encode(), settings.BOT_API_SECRET.encode()):
        return {"role": "bot"}
        
    return await get_current_admin(request, session)



async def resolve_publish_status(
    request: Request,
    publish_status: str | None = Query("published", description="Nashr holati ('published', 'pending', 'hidden', 'all')"),
    session: AsyncSession = Depends(get_db_session),
) -> str | None:
    """
    Dependency: resolve publish_status query parameter.
    - Default/published: public access (no admin check).
    - Other values ('all', 'pending', 'hidden', unknown): requires admin auth via get_current_admin.
    - If unauthenticated or token expired/invalid: passes through 401 Unauthorized.
    - If authenticated but not admin: raises 403 Forbidden.
    - Returns None if publish_status == 'all', otherwise the effective publish_status string.
    """
    effective_status = publish_status or "published"
    if effective_status != "published":
        try:
            await get_current_admin(request, session)
        except HTTPException as e:
            if e.status_code == status.HTTP_403_FORBIDDEN:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Nashr qilinmagan kontentni ko'rish uchun faqat adminlarga ruxsat berilgan",
                    headers=e.headers,
                )
            raise e
    return None if effective_status == "all" else effective_status


def verify_telegram_user_ownership(
    target_telegram_id: int,
    current_user: dict | None = None,
    x_bot_secret: str | None = None,
) -> None:
    """
    Ensure the request to modify/view user subscription is authorized:
    1. Valid X-Bot-Secret (bot requests), OR
    2. Valid JWT where current_user["telegram_id"] matches target_telegram_id.
    Otherwise raise 403 Forbidden.
    """
    if x_bot_secret and settings.BOT_API_SECRET and hmac.compare_digest(x_bot_secret.encode(), settings.BOT_API_SECRET.encode()):
        return

    if current_user and current_user.get("telegram_id") == target_telegram_id:
        return

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Ruxsat berilmagan: obuna amali faqat o'z hisobingizdan yoki bot orqali bajarilishi mumkin.",
    )
