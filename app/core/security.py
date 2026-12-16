from datetime import datetime, timedelta, timezone
from typing import Optional, Annotated
from uuid import uuid4

from fastapi import Depends, HTTPException, status, Request
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from jose import JWTError, jwt
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.session import get_db
from app.models.user import User, Role
from app.schemas.user import TokenPayload


settings = get_settings()

import bcrypt as _bcrypt


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return _bcrypt.checkpw(
            (plain_password or "").encode("utf-8")[:72],
            hashed_password.encode("utf-8"),
        )
    except Exception:
        return False


def get_password_hash(password: str) -> str:
    return _bcrypt.hashpw(
        (password or "").encode("utf-8")[:72], _bcrypt.gensalt()
    ).decode("utf-8")


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")
oauth2_scheme_optional = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(minutes=settings.access_token_expire_minutes))
    to_encode.update({"exp": expire, "iat": datetime.now(timezone.utc), "type": "access", "jti": str(uuid4())})
    return jwt.encode(to_encode, settings.secret_key, algorithm=settings.algorithm)


def create_refresh_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(days=settings.refresh_token_expire_days))
    to_encode.update({"exp": expire, "iat": datetime.now(timezone.utc), "type": "refresh", "jti": str(uuid4())})
    return jwt.encode(to_encode, settings.secret_key, algorithm=settings.algorithm)


def decode_token(token: str) -> TokenPayload:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
        return TokenPayload(**payload)
    except JWTError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Невалідний або протермінований токен",
            headers={"WWW-Authenticate": "Bearer"},
        ) from e


def token_revoked(payload: TokenPayload, user: User) -> bool:
    if user.password_changed_at is None:
        return False
    if payload.iat is None:
        return True
    changed = int(user.password_changed_at.replace(tzinfo=timezone.utc).timestamp())
    return payload.iat < changed


def password_problem(password: str, login: str | None = None) -> str | None:
    if len(password or "") < 8:
        return "Пароль має містити щонайменше 8 символів"
    if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        return "Пароль має містити літери та цифри"
    if login and password.lower() == login.lower():
        return "Пароль не може збігатися з логіном"
    return None


async def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Не вдалося перевірити облікові дані",
        headers={"WWW-Authenticate": "Bearer"},
    )

    payload = decode_token(token)

    if payload.type != "access":
        raise credentials_exception

    result = await db.execute(select(User).where(User.user_id == int(payload.sub)))
    user = result.scalar_one_or_none()

    if user is None or not user.is_active or token_revoked(payload, user):
        raise credentials_exception

    return user


async def get_current_active_user(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    if not current_user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Користувач неактивний")
    return current_user


class RoleChecker:
    def __init__(self, *allowed_roles: str):
        self.allowed_roles = set(allowed_roles)

    def __call__(self, current_user: Annotated[User, Depends(get_current_active_user)]) -> User:
        if current_user.role is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Роль не завантажена")

        if current_user.role.role_name not in self.allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Недостатньо прав. Потрібні ролі: {', '.join(self.allowed_roles)}",
            )
        return current_user


require_admin = RoleChecker("Адміністратор")
require_dispatcher = RoleChecker("Адміністратор", "Диспетчер")
require_engineer = RoleChecker("Адміністратор", "Диспетчер", "Інженер")
require_analyst = RoleChecker("Адміністратор", "Диспетчер", "Аналітик")
require_any_auth = RoleChecker("Адміністратор", "Диспетчер", "Інженер", "Аналітик")