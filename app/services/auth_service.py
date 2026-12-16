from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.security import (
    verify_password,
    get_password_hash,
    create_access_token,
    create_refresh_token,
    decode_token,
    password_problem,
    token_revoked,
)
import secrets
from app.models.user import User
from app.schemas.user import UserCreate, UserRead, Token, TokenPayload
from app.core.config import get_settings


settings = get_settings()

_LOCKOUT_THRESHOLD = settings.lockout_threshold
_LOCKOUT_DURATION_MINUTES = settings.lockout_duration_minutes


class AccountNotActivated(ValueError):
    """Пароль правильний, але email ще не підтверджено (обліковий запис не активовано)."""


def unusable_password_hash() -> str:
    return "!" + secrets.token_hex(24)


class AuthService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def register(self, user_data: UserCreate, email_verified: bool = True) -> UserRead:
        result = await self.db.execute(select(User).where(User.login == user_data.login))
        if result.scalar_one_or_none():
            raise ValueError("Користувач з таким логіном вже існує")
        if user_data.email:
            result = await self.db.execute(select(User.user_id).where(User.email == user_data.email))
            if result.first():
                raise ValueError("Користувач з таким email вже існує")
        if user_data.password:
            problem = password_problem(user_data.password, user_data.login)
            if problem:
                raise ValueError(problem)
        elif email_verified:
            raise ValueError("Вкажіть пароль або надішліть користувачу лист активації")

        from app.models.user import Role

        if user_data.role_id is None:
            result = await self.db.execute(select(Role).where(Role.role_name == "Адміністратор"))
            role = result.scalar_one_or_none()
            if not role:
                raise ValueError("Роль 'Адміністратор' не знайдена")
            user_data.role_id = role.role_id
        else:
            result = await self.db.execute(select(Role).where(Role.role_id == user_data.role_id))
            role = result.scalar_one_or_none()
            if not role:
                raise ValueError("Роль не знайдена")

        hashed_password = get_password_hash(user_data.password) if user_data.password else unusable_password_hash()
        user = User(
            login=user_data.login,
            password_hash=hashed_password,
            full_name=user_data.full_name,
            email=user_data.email,
            role_id=user_data.role_id,
            is_active=user_data.is_active,
            email_verified_at=datetime.utcnow() if email_verified else None,
        )
        self.db.add(user)
        await self.db.commit()
        await self.db.refresh(user)

        result = await self.db.execute(
            select(User).options(selectinload(User.role)).where(User.user_id == user.user_id)
        )
        user_with_role = result.scalar_one()
        return UserRead.model_validate(user_with_role)

    async def authenticate(self, login: str, password: str) -> Optional[User]:
        cond = func.lower(User.email) == login.strip().lower() if "@" in login else User.login == login.strip()
        result = await self.db.execute(
            select(User).options(selectinload(User.role)).where(cond)
        )
        user = result.scalars().first()

        if not user:
            return None
        if not user.is_active:
            return None

        if user.lockout_until is not None and user.lockout_until > datetime.utcnow():
            minutes = max(1, int((user.lockout_until - datetime.utcnow()).total_seconds() // 60) + 1)
            raise ValueError(
                f"Обліковий запис тимчасово заблоковано після {_LOCKOUT_THRESHOLD} невдалих спроб входу. "
                f"Спробуйте через {minutes} хв або зверніться до адміністратора."
            )

        if not verify_password(password, user.password_hash):
            user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
            if user.failed_login_attempts >= _LOCKOUT_THRESHOLD:
                user.lockout_until = datetime.utcnow() + timedelta(
                    minutes=_LOCKOUT_DURATION_MINUTES
                )
            await self.db.commit()
            return None

        if user.email_verified_at is None:
            user.failed_login_attempts = 0
            await self.db.commit()
            raise AccountNotActivated(
                "Обліковий запис ще не активовано. Перейдіть за посиланням з листа активації "
                "або надішліть лист повторно."
            )

        user.failed_login_attempts = 0
        user.lockout_until = None
        await self.db.commit()
        result = await self.db.execute(
            select(User).options(selectinload(User.role)).where(User.user_id == user.user_id)
        )
        return result.scalar_one_or_none()

    async def login(self, login: str, password: str) -> Token:
        user = await self.authenticate(login, password)
        if not user:
            raise ValueError("Невірний логін або пароль")

        token_data = {
            "sub": str(user.user_id),
            "login": user.login,
            "role_id": user.role_id,
            "role_name": user.role.role_name if user.role else "Unknown",
        }

        access_token = create_access_token(token_data)
        refresh_token = create_refresh_token(token_data)

        return Token(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=settings.access_token_expire_minutes * 60,
        )

    async def refresh_tokens(self, refresh_token: str) -> Token:
        payload = decode_token(refresh_token)

        if payload.type != "refresh":
            raise ValueError("Невалідний тип токена")

        result = await self.db.execute(
            select(User).options(selectinload(User.role)).where(User.user_id == int(payload.sub))
        )
        user = result.scalar_one_or_none()

        if not user or not user.is_active:
            raise ValueError("Користувач не знайдений або неактивний")
        if token_revoked(payload, user):
            raise ValueError("Сесію завершено після зміни пароля. Увійдіть знову.")

        token_data = {
            "sub": str(user.user_id),
            "login": user.login,
            "role_id": user.role_id,
            "role_name": user.role.role_name if user.role else "Unknown",
        }

        new_access_token = create_access_token(token_data)
        new_refresh_token = create_refresh_token(token_data)

        return Token(
            access_token=new_access_token,
            refresh_token=new_refresh_token,
            expires_in=settings.access_token_expire_minutes * 60,
        )

    async def issue_tokens_for(self, user_id: int) -> Token:
        result = await self.db.execute(
            select(User).options(selectinload(User.role)).where(User.user_id == user_id)
        )
        user = result.scalar_one()
        token_data = {
            "sub": str(user.user_id),
            "login": user.login,
            "role_id": user.role_id,
            "role_name": user.role.role_name if user.role else "Unknown",
        }
        return Token(
            access_token=create_access_token(token_data),
            refresh_token=create_refresh_token(token_data),
            expires_in=settings.access_token_expire_minutes * 60,
        )

    async def get_user_by_id(self, user_id: int) -> Optional[UserRead]:
        result = await self.db.execute(
            select(User).options(selectinload(User.role)).where(User.user_id == user_id)
        )
        user = result.scalar_one_or_none()
        if user:
            return UserRead.model_validate(user)
        return None

    async def change_password(self, user_id: int, old_password: str, new_password: str) -> bool:
        result = await self.db.execute(select(User).where(User.user_id == user_id))
        user = result.scalar_one_or_none()

        if not user:
            return False

        if not verify_password(old_password, user.password_hash):
            raise ValueError("Поточний пароль невірний")
        problem = password_problem(new_password, user.login)
        if problem:
            raise ValueError(problem)
        if verify_password(new_password, user.password_hash):
            raise ValueError("Новий пароль має відрізнятися від поточного")

        user.password_hash = get_password_hash(new_password)
        user.password_changed_at = datetime.utcnow()
        await self.db.commit()
        return True