
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Unicode,
    SmallInteger,
    Integer,
    ForeignKey,
    CheckConstraint,
    Index,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.db.types import UtcDateTime


class BrightnessCommand(Base):
    __tablename__ = "BrightnessCommands"
    __table_args__ = (
        CheckConstraint("brightness_pct BETWEEN 0 AND 100", name="CK_Commands_brightness"),
        CheckConstraint("source IN (N'schedule', N'wave', N'manual')", name="CK_Commands_source"),
        CheckConstraint("status IN (N'pending', N'sent', N'confirmed', N'failed')", name="CK_Commands_status"),
        CheckConstraint("source <> N'manual' OR user_id IS NOT NULL", name="CK_Commands_manual_user"),
        Index("IX_Commands_lum_time", "luminaire_id", "created_at"),
        Index("IX_Commands_status", "status"),
        Index("IX_Commands_user", "user_id"),
        CheckConstraint("priority BETWEEN 0 AND 10", name="CK_Commands_priority"),
        {"schema": "dbo"},
    )

    command_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    luminaire_id: Mapped[int] = mapped_column(
        ForeignKey("dbo.Luminaires.luminaire_id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("dbo.Users.user_id", ondelete="SET NULL"), nullable=True
    )
    brightness_pct: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    source: Mapped[str] = mapped_column(Unicode(10), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(Unicode(10), default="pending", nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=func.sysutcdatetime(), nullable=False)
    executed_at: Mapped[Optional[datetime]] = mapped_column(UtcDateTime, nullable=True)

    luminaire: Mapped["Luminaire"] = relationship(back_populates="commands", lazy="selectin")
    user: Mapped[Optional["User"]] = relationship(back_populates="brightness_commands", lazy="selectin")

    def __repr__(self) -> str:
        return f"<BrightnessCommand(id={self.command_id}, luminaire_id={self.luminaire_id}, brightness={self.brightness_pct}%, source='{self.source}', status='{self.status}')>"