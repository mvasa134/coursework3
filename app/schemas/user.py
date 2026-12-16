from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field, EmailStr, ConfigDict


class RoleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    role_id: int
    role_name: str
    description: Optional[str] = None


class UserBase(BaseModel):
    login: str = Field(min_length=3, max_length=50)
    full_name: str = Field(min_length=2, max_length=150)
    email: Optional[EmailStr] = None
    role_id: Optional[int] = None
    is_active: bool = True


class UserCreate(UserBase):
    password: Optional[str] = Field(default=None, min_length=8, max_length=100)
    role_id: Optional[int] = None


class UserUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    email: Optional[EmailStr] = None
    role_id: Optional[int] = None
    is_active: Optional[bool] = None
    password: Optional[str] = Field(default=None, min_length=8, max_length=100, description="Скидання пароля")
    unlock: Optional[bool] = Field(default=None, description="Зняти блокування після невдалих входів")
    email_verified: Optional[bool] = Field(default=None, description="Підтвердити email вручну (без листа)")


class PasswordChange(BaseModel):
    old_password: str = Field(min_length=1, max_length=100)
    new_password: str = Field(min_length=8, max_length=100)


class RefreshRequest(BaseModel):
    refresh_token: str


class UserRead(UserBase):
    model_config = ConfigDict(from_attributes=True)
    user_id: int
    created_at: datetime
    failed_login_attempts: int = 0
    lockout_until: Optional[datetime] = None
    email_verified_at: Optional[datetime] = None
    role: Optional[RoleRead] = None


class UserCreated(UserRead):
    activation_required: bool = False
    mail_sent: bool = False
    activation_link: Optional[str] = None


class SetupStatus(BaseModel):
    needs_first_admin: bool
    email_enabled: bool
    activation_required: bool


class ForgotPasswordRequest(BaseModel):
    login_or_email: str = Field(min_length=3, max_length=150)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    new_password: str = Field(min_length=8, max_length=100)


class ActivateRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: Optional[str] = Field(default=None, min_length=8, max_length=100)


class ResendActivationRequest(BaseModel):
    login_or_email: str = Field(min_length=3, max_length=150)


class TokenInfo(BaseModel):
    login: str
    full_name: str
    needs_password: bool = False
    expires_at: datetime


class AccountMailResult(BaseModel):
    message: str
    mail_sent: bool = False
    link: Optional[str] = None


class Token(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class TokenPayload(BaseModel):
    sub: str
    login: str
    role_id: int
    role_name: str
    exp: int
    iat: Optional[int] = None
    type: str


class UserLogin(BaseModel):
    login: str = Field(min_length=3, max_length=150)
    password: str = Field(min_length=8, max_length=100)