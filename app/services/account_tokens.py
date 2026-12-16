from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.models.user import User, UserToken

settings = get_settings()

PURPOSE_ACTIVATE = "activate"
PURPOSE_RESET = "reset"


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def ttl_for(purpose: str) -> timedelta:
    if purpose == PURPOSE_ACTIVATE:
        return timedelta(hours=settings.activation_token_hours)
    return timedelta(minutes=settings.password_reset_token_minutes)


async def issue_token(db: AsyncSession, user: User, purpose: str) -> str:
    now = datetime.utcnow()
    await db.execute(
        update(UserToken)
        .where(UserToken.user_id == user.user_id, UserToken.purpose == purpose, UserToken.used_at.is_(None))
        .values(used_at=now)
    )
    token = secrets.token_urlsafe(32)
    db.add(UserToken(
        user_id=user.user_id,
        purpose=purpose,
        token_hash=hash_token(token),
        created_at=now,
        expires_at=now + ttl_for(purpose),
    ))
    await db.flush()
    return token


async def last_issued_at(db: AsyncSession, user_id: int, purpose: str) -> Optional[datetime]:
    return (await db.execute(
        select(UserToken.created_at)
        .where(UserToken.user_id == user_id, UserToken.purpose == purpose)
        .order_by(UserToken.created_at.desc())
        .limit(1)
    )).scalar_one_or_none()


async def find_valid(db: AsyncSession, token: str, purpose: str) -> Optional[UserToken]:
    if not token or len(token) > 200:
        return None
    row = (await db.execute(
        select(UserToken)
        .options(selectinload(UserToken.user).selectinload(User.role))
        .where(UserToken.token_hash == hash_token(token), UserToken.purpose == purpose)
    )).scalar_one_or_none()
    if row is None or row.used_at is not None or row.expires_at < datetime.utcnow():
        return None
    return row


def activation_url(token: str) -> str:
    return settings.app_public_url.rstrip("/") + "/#/activate/" + token


def reset_url(token: str) -> str:
    return settings.app_public_url.rstrip("/") + "/#/reset/" + token
