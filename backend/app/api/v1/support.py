"""API v1 — Creator Support & Donation Goal endpoints."""
import os
import re
import httpx
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin, get_db_session
from app.core.cache import delete_cache_pattern, get_cache, set_cache
from app.infrastructure.db.models.support import SupportSettingsModel

router = APIRouter(prefix="/support", tags=["support"])

_CACHE_KEY = "cache:support:public"
_SAFE_SCHEMES = ("https://", "http://", "tg://")
_TAPS_PUBLIC_URL = "https://taps.so/mediaplusofficialbot"
_TAPS_GOAL_RE = re.compile(
    r'"targetAmount"\s*:\s*(\d+)[\s\S]{0,200}?"currentBalance"\s*:\s*(\d+)'
)


def parse_taps_goal_from_html(html: str | None) -> tuple[int, int] | None:
    if not html:
        return None
    normalized = html.replace('\\"', '"')
    match = _TAPS_GOAL_RE.search(normalized)
    if not match:
        return None
    goal_amount = max(0, int(match.group(1)))
    current_amount = max(0, int(match.group(2)))
    return current_amount, goal_amount


async def fetch_live_taps_goal(url: str | None) -> tuple[int, int] | None:
    if os.getenv("PYTEST_CURRENT_TEST"):
        return None
    cleaned = (url or "").strip()
    if not cleaned.lower().startswith("https://taps.so/"):
        return None
    try:
        async with httpx.AsyncClient(timeout=3.0, follow_redirects=True) as client:
            resp = await client.get(cleaned, headers={"User-Agent": "Mozilla/5.0"})
        if resp.status_code != 200:
            return None
        return parse_taps_goal_from_html(resp.text)
    except Exception:
        return None


def _clean_optional_text(val: str | None) -> str | None:
    if val is None:
        return None
    cleaned = val.strip()
    return cleaned or None


def _validate_safe_url(val: str | None) -> str | None:
    cleaned = _clean_optional_text(val)
    if cleaned is None:
        return None
    if not cleaned.lower().startswith(_SAFE_SCHEMES):
        raise ValueError("URL faqat https://, http:// yoki tg:// bilan boshlanishi shart")
    return cleaned


class SupportSettingsUpdate(BaseModel):
    is_enabled: bool | None = None
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, min_length=1, max_length=3000)
    goal_amount: int | None = Field(default=None, ge=0)
    current_amount: int | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=1, max_length=24)
    donors_count: int | None = Field(default=None, ge=0)
    card_number: str | None = Field(default=None, max_length=64)
    card_holder: str | None = Field(default=None, max_length=128)
    bank_name: str | None = Field(default=None, max_length=64)
    telegram_stars_url: str | None = Field(default=None, max_length=512)
    payme_url: str | None = Field(default=None, max_length=512)
    click_url: str | None = Field(default=None, max_length=512)
    taps_donate_url: str | None = Field(default=None, max_length=512)
    taps_widget_url: str | None = Field(default=None, max_length=512)

    @field_validator("telegram_stars_url", "payme_url", "click_url", "taps_donate_url", "taps_widget_url")
    @classmethod
    def check_urls(cls, value: str | None) -> str | None:
        return _validate_safe_url(value)


def _serialize_support(
    row: SupportSettingsModel, live_taps: tuple[int, int] | None = None
) -> dict:
    goal = max(0, int(row.goal_amount or 0))
    current = max(0, int(row.current_amount or 0))
    donors = max(0, int(row.donors_count or 0))
    taps_url = row.taps_donate_url or _TAPS_PUBLIC_URL
    if live_taps is not None:
        taps_current, taps_goal = live_taps
        current += max(0, taps_current)
        if taps_goal > 0:
            goal = taps_goal
        if donors == 0 and current > 0:
            donors = 1
    progress_pct = round(min(100.0, (current / goal) * 100.0), 1) if goal > 0 else 0.0
    return {
        "is_enabled": bool(row.is_enabled),
        "title": row.title,
        "description": row.description,
        "goal_amount": goal,
        "current_amount": current,
        "currency": row.currency,
        "donors_count": donors,
        "progress_pct": progress_pct,
        "card_number": row.card_number,
        "card_holder": row.card_holder,
        "bank_name": row.bank_name,
        "telegram_stars_url": row.telegram_stars_url,
        "payme_url": row.payme_url,
        "click_url": row.click_url,
        "taps_donate_url": taps_url,
        "taps_widget_url": row.taps_widget_url,
        "taps_synced": live_taps is not None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


async def _get_or_create_support(db: AsyncSession) -> SupportSettingsModel:
    row = (await db.execute(select(SupportSettingsModel).where(SupportSettingsModel.id == 1))).scalar_one_or_none()
    if row is None:
        row = SupportSettingsModel(id=1)
        db.add(row)
        await db.commit()
        await db.refresh(row)
    return row


@router.get("")
async def get_support_settings(db: AsyncSession = Depends(get_db_session)):
    """Public creator support goal, progress, card details, and payment links."""
    cached = await get_cache(_CACHE_KEY)
    if cached is not None and not os.getenv("PYTEST_CURRENT_TEST"):
        return cached
    row = await _get_or_create_support(db)
    taps_url = row.taps_donate_url or _TAPS_PUBLIC_URL
    live_taps = await fetch_live_taps_goal(taps_url)
    payload = _serialize_support(row, live_taps=live_taps)
    await set_cache(_CACHE_KEY, payload, ttl_seconds=30)
    return payload


@router.put("")
async def update_support_settings(
    payload: SupportSettingsUpdate,
    db: AsyncSession = Depends(get_db_session),
    _admin: dict = Depends(get_current_admin),
):
    """Admin-only update for creator support goal, card details, and payment links."""
    row = await _get_or_create_support(db)
    updates = payload.model_dump(exclude_unset=True)
    for field in (
        "card_number",
        "card_holder",
        "bank_name",
        "telegram_stars_url",
        "payme_url",
        "click_url",
        "taps_donate_url",
        "taps_widget_url",
    ):
        if field in updates:
            updates[field] = _clean_optional_text(updates[field])
    for key, value in updates.items():
        setattr(row, key, value)
    await db.commit()
    await db.refresh(row)
    await delete_cache_pattern("cache:support:*")
    return _serialize_support(row)
