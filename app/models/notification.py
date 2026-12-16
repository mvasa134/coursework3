from datetime import datetime
from typing import Optional, List

from sqlalchemy import (
    Unicode,
    Boolean,
    ForeignKey,
    UniqueConstraint,
    CheckConstraint,
    Index,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.db.types import UtcDateTime


class NotificationChannel(Base):
    __tablename__ = "NotificationChannels"
    __table_args__ = (
        UniqueConstraint("channel_name", name="UQ_NotificationChannels_channel_name"),
        {"schema": "dbo"},
    )

    channel_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    channel_name: Mapped[str] = mapped_column(Unicode(30), nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    user_channels: Mapped[List["UserChannel"]] = relationship(
        back_populates="channel", lazy="select", cascade="all, delete-orphan", passive_deletes=True
    )
    notifications: Mapped[List["Notification"]] = relationship(back_populates="channel", lazy="select")

    def __repr__(self) -> str:
        return f"<NotificationChannel(channel_id={self.channel_id}, name='{self.channel_name}')>"


class UserChannel(Base):
    __tablename__ = "UserChannels"
    __table_args__ = (
        {"schema": "dbo"},
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("dbo.Users.user_id", ondelete="CASCADE"), primary_key=True, nullable=False
    )
    channel_id: Mapped[int] = mapped_column(
        ForeignKey("dbo.NotificationChannels.channel_id", ondelete="CASCADE"), primary_key=True, nullable=False
    )
    address: Mapped[str] = mapped_column(Unicode(1000), nullable=False)

    user: Mapped["User"] = relationship(back_populates="channels", lazy="selectin")
    channel: Mapped["NotificationChannel"] = relationship(back_populates="user_channels", lazy="selectin")

    def __repr__(self) -> str:
        return f"<UserChannel(user_id={self.user_id}, channel_id={self.channel_id})>"


class Notification(Base):
    __tablename__ = "Notifications"
    __table_args__ = (
        CheckConstraint("status IN (N'queued', N'sent', N'failed')", name="CK_Notifications_status"),
        Index("IX_Notifications_incident", "incident_id"),
        Index("IX_Notifications_user", "user_id", "created_at"),
        Index("IX_Notifications_channel", "channel_id"),
        {"schema": "dbo"},
    )

    notification_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    incident_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("dbo.Incidents.incident_id", ondelete="CASCADE"), nullable=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("dbo.Users.user_id", ondelete="CASCADE"), nullable=False
    )
    channel_id: Mapped[int] = mapped_column(
        ForeignKey("dbo.NotificationChannels.channel_id", ondelete="NO ACTION"), nullable=False
    )
    event_type: Mapped[Optional[str]] = mapped_column(Unicode(30), nullable=True)
    title: Mapped[Optional[str]] = mapped_column(Unicode(200), nullable=True)
    message: Mapped[str] = mapped_column(Unicode(1000), nullable=False)
    link: Mapped[Optional[str]] = mapped_column(Unicode(300), nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Unicode(300), nullable=True)
    status: Mapped[str] = mapped_column(Unicode(10), default="queued", nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=func.sysutcdatetime(), nullable=False)
    sent_at: Mapped[Optional[datetime]] = mapped_column(UtcDateTime, nullable=True)

    incident: Mapped["Incident"] = relationship(back_populates="notifications", lazy="selectin")
    user: Mapped["User"] = relationship(back_populates="notifications", lazy="selectin")
    channel: Mapped["NotificationChannel"] = relationship(back_populates="notifications", lazy="selectin")

    def __repr__(self) -> str:
        return f"<Notification(id={self.notification_id}, incident_id={self.incident_id}, user_id={self.user_id}, status='{self.status}')>"