from datetime import datetime
from typing import Optional, List

from sqlalchemy import (
    CheckConstraint,
    Unicode,
    UnicodeText,
    Boolean,
    ForeignKey,
    UniqueConstraint,
    Index,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.db.types import UtcDateTime


class Role(Base):
    __tablename__ = "Roles"
    __table_args__ = (
        UniqueConstraint("role_name", name="UQ_Roles_role_name"),
        {"schema": "dbo"},
    )

    role_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    role_name: Mapped[str] = mapped_column(Unicode(50), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(UnicodeText, nullable=True)

    users: Mapped[List["User"]] = relationship(back_populates="role", lazy="select")

    def __repr__(self) -> str:
        return f"<Role(role_id={self.role_id}, role_name='{self.role_name}')>"


class User(Base):
    __tablename__ = "Users"
    __table_args__ = (
        UniqueConstraint("login", name="UQ_Users_login"),
        Index("IX_Users_role_id", "role_id"),
        CheckConstraint("failed_login_attempts >= 0", name="CK_Users_failed_attempts"),
        CheckConstraint("email IS NULL OR email LIKE N'%_@_%._%'", name="CK_Users_email_format"),
        {"schema": "dbo"},
    )

    user_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    role_id: Mapped[int] = mapped_column(
        ForeignKey("dbo.Roles.role_id", ondelete="NO ACTION"), nullable=False
    )
    login: Mapped[str] = mapped_column(Unicode(50), nullable=False)
    password_hash: Mapped[str] = mapped_column(Unicode(255), nullable=False)
    full_name: Mapped[str] = mapped_column(Unicode(150), nullable=False)
    email: Mapped[Optional[str]] = mapped_column(Unicode(150), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    failed_login_attempts: Mapped[int] = mapped_column(default=0, nullable=False)
    lockout_until: Mapped[Optional[datetime]] = mapped_column(UtcDateTime, nullable=True)
    email_verified_at: Mapped[Optional[datetime]] = mapped_column(UtcDateTime, nullable=True)
    password_changed_at: Mapped[Optional[datetime]] = mapped_column(UtcDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime, default=func.sysutcdatetime(), nullable=False
    )

    role: Mapped["Role"] = relationship(back_populates="users", lazy="selectin")
    created_work_orders: Mapped[List["WorkOrder"]] = relationship(
        back_populates="creator", foreign_keys="WorkOrder.created_by", lazy="select"
    )
    assigned_work_orders: Mapped[List["WorkOrder"]] = relationship(
        back_populates="assignee", foreign_keys="WorkOrder.assigned_to", lazy="select"
    )
    notifications: Mapped[List["Notification"]] = relationship(back_populates="user", lazy="select")
    audit_logs: Mapped[List["AuditLog"]] = relationship(back_populates="user", lazy="select")
    reports: Mapped[List["Report"]] = relationship(back_populates="user", lazy="select")
    channels: Mapped[List["UserChannel"]] = relationship(back_populates="user", lazy="select")
    created_scenarios: Mapped[List["DimmingScenario"]] = relationship(
        back_populates="creator", foreign_keys="DimmingScenario.created_by", lazy="select"
    )
    updated_thresholds: Mapped[List["Threshold"]] = relationship(
        back_populates="updater", foreign_keys="Threshold.updated_by", lazy="select"
    )
    brightness_commands: Mapped[List["BrightnessCommand"]] = relationship(
        back_populates="user", lazy="select"
    )
    tokens: Mapped[List["UserToken"]] = relationship(
        back_populates="user", lazy="select", cascade="all, delete-orphan", passive_deletes=True
    )

    @property
    def is_email_verified(self) -> bool:
        return self.email_verified_at is not None

    def __repr__(self) -> str:
        return f"<User(user_id={self.user_id}, login='{self.login}', role_id={self.role_id})>"


class UserToken(Base):
    __tablename__ = "UserTokens"
    __table_args__ = (
        UniqueConstraint("token_hash", name="UQ_UserTokens_token_hash"),
        Index("IX_UserTokens_user_purpose", "user_id", "purpose"),
        CheckConstraint("expires_at > created_at", name="CK_UserTokens_expiry"),
        {"schema": "dbo"},
    )

    token_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("dbo.Users.user_id", ondelete="CASCADE"), nullable=False)
    purpose: Mapped[str] = mapped_column(Unicode(20), nullable=False)
    token_hash: Mapped[str] = mapped_column(Unicode(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=datetime.utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)
    used_at: Mapped[Optional[datetime]] = mapped_column(UtcDateTime, nullable=True)

    user: Mapped["User"] = relationship(back_populates="tokens", lazy="select")
